"""The simulated device under test.

Discrete-event, driven entirely by the injected clock. It never sleeps and never
asks what time it really is, which is what makes `--fast` the same experiment
observed sooner rather than a different one.

Seeding uses independent substreams per subsystem. That is not fussiness: with
one shared stream, tuning the thermal model reshuffles the loss sequence, and
every committed report's numbers move for reasons that have nothing to do with
what changed. Substreams mean a seed keeps meaning what it meant.

This is a model. Nothing it produces is a claim about hardware.
"""

from __future__ import annotations

import random
import zlib
from dataclasses import dataclass

from harness.capabilities import (
    AmbientControl,
    AttenuatorControl,
    ConfigStore,
    CurrentSense,
    DeviceInfo,
    PacketLink,
    RadioState,
    RadioStateControl,
    ResetEvent,
    ResetReason,
    RxFrame,
    SupplyControl,
    ThermalSense,
)
from harness.clock import Clock
from harness.sim.models import ChannelState, SimProfile
from harness.sim.profiles import firmware_sha

# Substream offsets. Arbitrary, fixed, and never reused -- changing one changes
# only that subsystem's stream.
_SUB_LINK = 0x1111_1111
_SUB_SUPPLY = 0x2222_2222
_SUB_WATCHDOG = 0x3333_3333
_SUB_CURRENT = 0x4444_4444
_SUB_CONFIG = 0x5555_5555


@dataclass(slots=True)
class _Pending:
    """A frame in flight, held back to model reordering."""

    frame: RxFrame
    release_at_index: int


class SimDevice(
    PacketLink,
    RadioStateControl,
    AttenuatorControl,
    CurrentSense,
    SupplyControl,
    ThermalSense,
    AmbientControl,
    ConfigStore,
):
    """A telemetry board that does not exist.

    Implements every capability, so any procedure can run against it. Real
    hardware will not -- see ``serial_device.py``, which advertises four and is
    refused by TP-003 at preflight rather than halfway through a sweep.
    """

    def __init__(self, profile: SimProfile, clock: Clock, seed: int = 0) -> None:
        self._profile = profile
        self._clock = clock
        self._seed = seed

        self._rng_link = random.Random(seed ^ _SUB_LINK)
        self._rng_supply = random.Random(seed ^ _SUB_SUPPLY)
        self._rng_watchdog = random.Random(seed ^ _SUB_WATCHDOG)
        self._rng_current = random.Random(seed ^ _SUB_CURRENT)
        self._rng_config = random.Random(seed ^ _SUB_CONFIG)

        self._open = False
        self._radio = RadioState.IDLE
        self._attenuation_db = 0.0
        self._ambient_c = 22.0
        self._die_c = 22.0
        self._commanded_v: float | None = None

        self._channel = profile.configured_channel
        self._config_torn = False
        self._config_written_at = 0.0
        self._expected_crc = self._crc_for(profile.configured_channel)

        self._channel_state = ChannelState.GOOD
        self._rx_queue: list[RxFrame] = []
        self._pending: list[_Pending] = []
        self._frame_index = 0

        self._down_until: float | None = None
        self._resets: list[ResetEvent] = []
        self._last_step_t = 0.0
        self._tx_frames_since_step = 0

    # --- Device ----------------------------------------------------------

    def open(self) -> None:
        self._open = True
        self._last_step_t = self._clock.now()
        self._die_c = self._ambient_c

    def close(self) -> None:
        self._open = False

    def info(self) -> DeviceInfo:
        return DeviceInfo(
            kind="simulated",
            model=self._profile.model,
            firmware_version=self._profile.firmware_version,
            firmware_sha=firmware_sha(self._profile),
            hardware_serial=None,
        )

    def pop_reset_events(self) -> list[ResetEvent]:
        events, self._resets = self._resets, []
        return events

    def is_up(self) -> bool:
        self._advance()
        return self._down_until is None or self._clock.now() >= self._down_until

    # --- physics ---------------------------------------------------------

    def _advance(self) -> None:
        """Bring the model up to the clock's current time.

        Called from every observable, so the device's state is always consistent
        with when it is being asked -- whatever the clock is doing.
        """
        now = self._clock.now()
        dt = now - self._last_step_t
        if dt <= 0:
            return
        self._last_step_t = now

        # Recover from a reset if its boot time has elapsed.
        if self._down_until is not None and now >= self._down_until:
            self._down_until = None

        state = self._radio if self._down_until is None else RadioState.SLEEP
        self._die_c = self._profile.thermal.step(
            die_c=self._die_c, ambient_c=self._ambient_c, state=state, dt_s=dt
        )

        if self._down_until is None:
            self._maybe_thermal_event(now)
            self._maybe_brownout(now, dt)
            self._maybe_watchdog(now, dt)

    def _maybe_thermal_event(self, now: float) -> None:
        if self._die_c >= self._profile.thermal.thermal_shutdown_c:
            self._reset(now, ResetReason.THERMAL)

    def _supply_v_now(self) -> float:
        ripple = self._rng_supply.gauss(0.0, self._profile.supply.ripple_v_rms)
        load = self._profile.current.base_ma(self._radio)
        return self._profile.supply.voltage(
            t_s=self._clock.now(),
            load_ma=load,
            ripple=ripple,
            commanded_v=self._commanded_v,
        )

    def _maybe_brownout(self, now: float, dt: float) -> None:
        v = self._supply_v_now()
        if v >= self._profile.supply.brownout_threshold_v:
            return
        # A dip must persist to be a brownout; a glitch shorter than the hold
        # time is something the decoupling caps eat.
        if dt * 1000.0 < self._profile.supply.brownout_hold_ms:
            if self._commanded_v is None:
                return
        self._brownout(now)

    def _brownout(self, now: float) -> None:
        """The failure TP-006 exists to find.

        If the dip lands while the config page is being written, the record is
        torn. The firmware's CRC check then correctly detects it and falls back
        to defaults -- silently, on the wrong channel. The device comes up
        healthy and is not on the air.
        """
        if not self._profile.supply.config_atomic:
            phase = (now - self._config_written_at) % self._profile.supply.config_write_interval_s
            if phase < self._profile.supply.config_write_window_s:
                self._config_torn = True
                self._channel = self._profile.default_channel
        self._reset(now, ResetReason.BROWNOUT)

    def _maybe_watchdog(self, now: float, dt: float) -> None:
        tx_duty = 1.0 if self._radio is RadioState.TX else 0.0
        p = self._profile.watchdog.p_hang(die_temp_c=self._die_c, tx_duty=tx_duty, dt_s=dt)
        if p > 0 and self._rng_watchdog.random() < p:
            self._reset(now, ResetReason.WATCHDOG, extra_down_s=self._profile.watchdog.timeout_s)

    def _reset(self, now: float, reason: ResetReason, extra_down_s: float = 0.0) -> None:
        boot = self._profile.supply.boot_time_s + extra_down_s
        self._down_until = now + boot
        self._resets.append(
            ResetEvent(t_s=now, reason=reason, planned=False, boot_duration_s=boot)
        )
        self._rx_queue.clear()
        self._pending.clear()
        self._radio = RadioState.IDLE

    # --- PacketLink ------------------------------------------------------

    def send(self, seq: int, payload_len: int = 64) -> None:
        self._advance()
        if not self._open:
            raise RuntimeError("device is not open")
        if self._down_until is not None:
            return  # A device that is rebooting transmits nothing. The packet is lost.
        if self._channel != self._profile.configured_channel:
            return  # On the wrong channel: transmitting into the void.

        self._frame_index += 1
        self._tx_frames_since_step += 1
        self._step_channel_state()

        snr = self._profile.link.snr_db(
            attenuation_db=self._attenuation_db,
            supply_v=self._supply_v_now(),
            die_temp_c=self._die_c,
        )
        if self._channel_state is ChannelState.BAD:
            snr -= self._profile.link.bad_state_penalty_db

        per = self._profile.link.packet_error_rate(snr)
        rssi = snr + self._profile.link.noise_floor_dbm

        if self._rng_link.random() < per:
            # Corrupted. Some corruptions arrive CRC-bad; the rest vanish.
            if self._rng_link.random() < self._profile.link.crc_error_fraction:
                self._deliver(
                    RxFrame(seq=seq, crc_ok=False, t_rx_s=self._clock.now(), rssi_dbm=rssi)
                )
            return

        self._deliver(RxFrame(seq=seq, crc_ok=True, t_rx_s=self._clock.now(), rssi_dbm=rssi))
        self._maybe_write_config()

    def _step_channel_state(self) -> None:
        r = self._rng_link.random()
        if self._channel_state is ChannelState.GOOD:
            if r < self._profile.link.p_good_to_bad:
                self._channel_state = ChannelState.BAD
        elif r < self._profile.link.p_bad_to_good:
            self._channel_state = ChannelState.GOOD

    def _deliver(self, frame: RxFrame) -> None:
        if self._rng_link.random() < self._profile.link.reorder_prob:
            self._pending.append(
                _Pending(
                    frame=frame,
                    release_at_index=self._frame_index + self._profile.link.reorder_delay_frames,
                )
            )
            return
        self._rx_queue.append(frame)
        self._release_pending()

    def _release_pending(self) -> None:
        still: list[_Pending] = []
        for p in self._pending:
            if self._frame_index >= p.release_at_index:
                self._rx_queue.append(p.frame)
            else:
                still.append(p)
        self._pending = still

    def _maybe_write_config(self) -> None:
        now = self._clock.now()
        if now - self._config_written_at >= self._profile.supply.config_write_interval_s:
            self._config_written_at = now

    def poll(self, max_frames: int = 256) -> list[RxFrame]:
        self._advance()
        out = self._rx_queue[:max_frames]
        self._rx_queue = self._rx_queue[max_frames:]
        return out

    def drain(self) -> list[RxFrame]:
        """Release everything held for reordering. Used at the settle period."""
        self._frame_index += self._profile.link.reorder_delay_frames + 1
        self._release_pending()
        return self.poll(max_frames=len(self._rx_queue))

    # --- RadioStateControl -----------------------------------------------

    def set_radio_state(self, state: RadioState) -> None:
        self._advance()
        self._radio = state

    def get_radio_state(self) -> RadioState:
        return self._radio

    # --- AttenuatorControl -----------------------------------------------

    def set_attenuation_db(self, db: float) -> None:
        lo, hi = self.attenuation_range_db()
        if not lo <= db <= hi:
            raise ValueError(f"attenuation {db} dB outside range {lo}..{hi} dB")
        self._attenuation_db = db

    def attenuation_range_db(self) -> tuple[float, float]:
        return (0.0, 60.0)

    # --- CurrentSense ----------------------------------------------------

    def read_current_ma(self) -> float:
        self._advance()
        state = self._radio if self._down_until is None else RadioState.SLEEP
        base = self._profile.current.current_ma(
            state=state, die_temp_c=self._die_c, supply_v=self._supply_v_now()
        )
        return max(0.0, base + self._rng_current.gauss(0.0, self._profile.current.noise_ma))

    # --- SupplyControl ---------------------------------------------------

    def set_supply_v(self, volts: float) -> None:
        self._advance()
        self._commanded_v = None if volts >= self._profile.supply.nominal_v else volts
        if volts < self._profile.supply.brownout_threshold_v:
            self._brownout(self._clock.now())
        if self._commanded_v is None:
            self._last_step_t = self._clock.now()

    def read_supply_v(self) -> float:
        self._advance()
        return self._supply_v_now()

    # --- ThermalSense / AmbientControl -----------------------------------

    def read_die_temp_c(self) -> float:
        self._advance()
        return self._die_c

    def set_ambient_c(self, celsius: float) -> None:
        self._advance()
        self._ambient_c = celsius

    # --- ConfigStore -----------------------------------------------------

    def read_config(self) -> dict[str, str | int | float]:
        self._advance()
        return {"channel": self._channel, "tx_power_dbm": self._profile.link.tx_power_dbm}

    def config_crc32(self) -> int:
        """What the device computes over what it actually holds."""
        self._advance()
        return self._crc_for(self._channel)

    def expected_config_crc32(self) -> int:
        """What the harness wrote, and expects to still be there."""
        return self._expected_crc

    def provision_config(self, channel: int) -> None:
        """Write a known, non-default configuration. TP-006's setup step."""
        self._channel = channel
        self._config_torn = False
        self._expected_crc = self._crc_for(channel)
        self._config_written_at = self._clock.now()

    @staticmethod
    def _crc_for(channel: int) -> int:
        return zlib.crc32(f"channel={channel}".encode())

    # --- introspection for the procedures --------------------------------

    @property
    def channel(self) -> int:
        return self._channel

    @property
    def config_torn(self) -> bool:
        return self._config_torn

    @property
    def profile(self) -> SimProfile:
        return self._profile

    @property
    def seed(self) -> int:
        return self._seed
