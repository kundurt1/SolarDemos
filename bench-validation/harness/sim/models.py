"""The fault model.

A simulator whose failures are `if random() < 0.003: drop()` teaches a harness
nothing, because real hardware does not fail that way. Real loss arrives in
bursts. Real brownouts corrupt things only when they land in the wrong
microsecond. Real watchdogs bite more often when the board is hot. A harness
that has only ever seen uniform noise will look fine and be untested.

So the models here are physically motivated: one SNR figure drives the loss
process, one thermal state drives both the watchdog hazard and the RF, and the
supply couples to all of it. The knobs are correlated the way they are on a
bench, which means a procedure that passes here has been asked a question
resembling the real one.

They are still models. Nothing here is a claim about hardware.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from harness.capabilities import RadioState


class ChannelState(Enum):
    """Gilbert-Elliott. The link is either mostly fine or briefly awful."""

    GOOD = "good"
    BAD = "bad"


# Defaults for the per-radio-state tables. Keyed by str so a profile's TOML can
# override them directly; RadioState is a StrEnum and indexes them as-is.
_DEFAULT_POWER_W: dict[str, float] = {
    "sleep": 0.004,
    "idle": 0.030,
    "rx": 0.115,
    "tx": 0.430,
}

_DEFAULT_CURRENT_MA: dict[str, float] = {
    "sleep": 1.2,
    "idle": 9.0,
    "rx": 34.5,
    "tx": 128.0,
}


@dataclass(frozen=True, slots=True)
class LinkModel:
    """Packet loss, from an SNR curve driven by a two-state burst process.

    Everything routes through one ``snr_db`` figure so that attenuation (TP-003),
    supply sag (TP-006) and temperature (TP-005) all move the link the way they
    move a real one -- rather than each procedure poking its own private loss
    knob and never interacting.
    """

    tx_power_dbm: float = 14.0
    path_loss_db: float = 96.5
    """Chosen so nominal SNR sits ~8 dB above the 1% packet-error crossing.

    That 8 dB is the link margin TP-003 measures against a 6 dB bar. It is a
    property of the modelled bench geometry, not of the criterion -- the bar was
    locked before this number was picked, and if the two had disagreed the
    honest move would have been a failing TP-003 report, not a smaller
    path_loss_db.
    """

    noise_floor_dbm: float = -103.0

    sensitivity_knee_db: float = 8.0
    """SNR at which packet error rate is 50%. A realistic figure for this radio."""

    knee_sharpness: float = 1.1
    """Logistic slope. Produces a genuine cliff: ~0.5% at 7 dB of attenuation,
    16% at 11 dB, 84% at 14 dB. Margin exists, and past it the link does not
    degrade gracefully -- it disappears."""

    p_good_to_bad: float = 0.000301
    p_bad_to_good: float = 0.10
    """Mean burst length is 1/p_bad_to_good = 10 frames. Bursts, not confetti.

    P(BAD) works out at 0.3%, which is deliberately below the 1% drop-rate bar:
    the burst floor must sit under the criterion, or the link could never show
    margin however strong the signal.
    """

    bad_state_penalty_db: float = 14.0
    """SNR lost while in the BAD state -- enough that a burst is essentially a
    hole in the link, which is what a fade actually is."""

    crc_error_fraction: float = 0.25
    """Of corrupted packets, the share that arrive CRC-bad rather than vanishing.

    Both paths exist on real radios and they exercise different counter logic,
    so the simulator must produce both or the CRC accounting is never tested.
    """

    reorder_prob: float = 0.004
    reorder_delay_frames: int = 3

    temp_sensitivity_db_per_10c: float = 0.35
    """RF degrades slightly as the die heats. Small, but it makes TP-005 honest."""

    def snr_db(self, *, attenuation_db: float, supply_v: float, die_temp_c: float) -> float:
        # A sagging rail costs TX power before it costs anything else.
        sag_penalty_db = max(0.0, (3.30 - supply_v) * 4.0)
        temp_penalty_db = max(0.0, (die_temp_c - 25.0) / 10.0) * self.temp_sensitivity_db_per_10c
        rx_power_dbm = (
            self.tx_power_dbm
            - sag_penalty_db
            - temp_penalty_db
            - self.path_loss_db
            - attenuation_db
        )
        return rx_power_dbm - self.noise_floor_dbm

    def packet_error_rate(self, snr_db: float) -> float:
        """Logistic waterfall. 50% at the knee, falling off at knee_sharpness."""
        x = self.knee_sharpness * (snr_db - self.sensitivity_knee_db)
        # Guard the exponential: at +-700 this overflows, and a link that far
        # from the knee is simply fine or simply dead.
        if x > 60:
            return 0.0
        if x < -60:
            return 1.0
        return 1.0 / (1.0 + math.exp(x))


@dataclass(frozen=True, slots=True)
class SupplyModel:
    """The rail, and how it fails.

    ``config_write_window_s`` and the corruption it enables are the reason
    TP-006 exists. A brownout is only interesting if it can land somewhere that
    matters.
    """

    nominal_v: float = 3.30
    drift_v_per_hour: float = 0.0
    """Non-zero models a regulator slowly giving up over a long run."""

    ripple_v_rms: float = 0.015
    sag_per_100ma_v: float = 0.04
    """Load coupling: TX pulls the rail down, which costs SNR, which costs packets."""

    brownout_threshold_v: float = 2.95
    brownout_hold_ms: float = 5.0
    """A dip must be both deep and long enough. A glitch is not a brownout."""

    boot_time_s: float = 0.8

    config_write_interval_s: float = 2.0
    """How often the firmware rewrites its config block."""

    config_write_window_s: float = 0.120
    """How long the config block takes to persist.

    The block spans several EEPROM pages written in sequence, so the device is
    mid-write for ~120 ms out of every 2 s. A brownout landing inside that
    window tears the record.

    6% of the time is the whole character of this bug: small enough that a
    handful of dips miss it entirely and the board looks fine, large enough that
    it is a certainty over a season. It is exactly the shape of defect that
    survives casual testing and is found on track.
    """

    config_atomic: bool = False
    """True models A/B slots with per-slot CRC: a torn write cannot destroy the
    live copy, so there is no window to hit."""

    def voltage(
        self, *, t_s: float, load_ma: float, ripple: float, commanded_v: float | None
    ) -> float:
        if commanded_v is not None:
            return commanded_v
        drift = self.drift_v_per_hour * (t_s / 3600.0)
        sag = self.sag_per_100ma_v * (load_ma / 100.0)
        return self.nominal_v - drift - sag + ripple


@dataclass(frozen=True, slots=True)
class ThermalModel:
    """First-order RC. Die heats toward ambient plus self-heating, with a time constant.

    The time constant is the point: the die does not reach steady state for
    minutes, so a short TP-005 run reports a temperature the device never
    actually settles at. Modelling the transient is what makes the procedure's
    "wait for settling" step mean something.
    """

    tau_s: float = 240.0
    r_th_c_per_w: float = 38.0
    thermal_shutdown_c: float = 85.0
    throttle_c: float = 80.0

    power_w: dict[str, float] | None = None

    def dissipation_w(self, state: RadioState) -> float:
        # RadioState is a StrEnum, so it indexes a str-keyed table straight from
        # TOML without conversion.
        table = self.power_w or _DEFAULT_POWER_W
        return table[state]

    def step(self, *, die_c: float, ambient_c: float, state: RadioState, dt_s: float) -> float:
        target = ambient_c + self.dissipation_w(state) * self.r_th_c_per_w
        # Explicit Euler is fine while dt << tau; clamp so a coarse step under
        # time compression cannot overshoot into oscillation.
        alpha = min(1.0, dt_s / self.tau_s)
        return die_c + alpha * (target - die_c)


@dataclass(frozen=True, slots=True)
class WatchdogModel:
    """Firmware hangs, as a hazard rate that temperature and duty cycle aggravate.

    This is what couples TP-002 to TP-005. A watchdog that bites twice a day at
    25 C bites eight times a day at 45 C, so the soak fails and the thermal
    procedure is where you find out why. That cross-reference is what a real
    campaign looks like, and it only exists because the hazard depends on the
    temperature the thermal model produces.
    """

    base_hang_rate_per_hour: float = 0.0
    temp_coeff_per_10c: float = 2.1
    """Hazard roughly doubles per +10 C. Arrhenius-ish, not Arrhenius."""

    tx_duty_multiplier: float = 3.0
    timeout_s: float = 2.0
    ref_temp_c: float = 25.0

    def hazard_per_hour(self, *, die_temp_c: float, tx_duty: float) -> float:
        if self.base_hang_rate_per_hour <= 0:
            return 0.0
        temp_factor: float = self.temp_coeff_per_10c ** ((die_temp_c - self.ref_temp_c) / 10.0)
        duty_factor = 1.0 + tx_duty * (self.tx_duty_multiplier - 1.0)
        return self.base_hang_rate_per_hour * temp_factor * duty_factor

    def p_hang(self, *, die_temp_c: float, tx_duty: float, dt_s: float) -> float:
        lam = self.hazard_per_hour(die_temp_c=die_temp_c, tx_duty=tx_duty) / 3600.0
        return 1.0 - math.exp(-lam * dt_s)


@dataclass(frozen=True, slots=True)
class CurrentModel:
    """Current per radio state, with the second-order effects that make TP-004 real."""

    nominal_ma: dict[str, float] | None = None
    noise_ma: float = 0.6
    temp_coeff_pct_per_10c: float = 1.2
    supply_coeff_pct_per_100mv: float = 0.8

    def base_ma(self, state: RadioState) -> float:
        table = self.nominal_ma or _DEFAULT_CURRENT_MA
        return table[state]

    def current_ma(self, *, state: RadioState, die_temp_c: float, supply_v: float) -> float:
        base = self.base_ma(state)
        temp_factor = 1.0 + (die_temp_c - 25.0) / 10.0 * (self.temp_coeff_pct_per_10c / 100.0)
        supply_factor = 1.0 + (supply_v - 3.30) / 0.100 * (self.supply_coeff_pct_per_100mv / 100.0)
        return base * temp_factor * supply_factor


@dataclass(frozen=True, slots=True)
class SimProfile:
    """A named bench scenario. Resolved from TOML, hashed into the report."""

    name: str
    description: str
    firmware_version: str
    model: str
    link: LinkModel
    supply: SupplyModel
    thermal: ThermalModel
    watchdog: WatchdogModel
    current: CurrentModel
    default_channel: int = 11
    configured_channel: int = 42
    """Not the default, on purpose. TP-006 cannot detect a config loss otherwise."""
