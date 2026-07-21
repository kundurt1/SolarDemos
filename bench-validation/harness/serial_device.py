"""A real telemetry board, over a serial link.

Note what this class does NOT inherit: AttenuatorControl, SupplyControl,
AmbientControl, CurrentSense. A board on the end of a USB-serial cable cannot
attenuate its own RF, brown out its own rail, or heat its own chamber. Those are
bench instruments, and a real TP-003 run needs a real attenuator wired in and a
device class that drives it.

So TP-003 against this device is refused at preflight with a message naming the
missing capability, rather than 20 minutes into a sweep. That is the entire
argument for capability protocols over one fat interface: the alternative is
NotImplementedError stubs that turn a design fact into a runtime surprise.

None of the committed reports in reports/ came from this class. They are all
simulated, and they say so.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harness.capabilities import (
    ConfigStore,
    DeviceInfo,
    PacketLink,
    RadioState,
    RadioStateControl,
    ResetEvent,
    ResetReason,
    RxFrame,
)
from harness.clock import Clock

try:  # pragma: no cover - exercised only where pyserial is installed
    import serial
except ImportError:  # pragma: no cover
    serial = None


class SerialDevice(PacketLink, RadioStateControl, ConfigStore):
    """Real hardware. Guarded so the module always imports without pyserial.

    The import guard raises at construction rather than import: `pytest` and
    `--device sim` must work on a laptop with no hardware and no pyserial, but
    someone who asks for `--device serial` without the extra deserves a straight
    answer rather than an ImportError traceback.
    """

    def __init__(self, port: str, clock: Clock, baud: int = 921_600) -> None:
        if serial is None:
            raise RuntimeError(
                "--device serial needs pyserial, which is an optional extra.\n"
                "Install it with: uv sync --extra hardware"
            )
        self._port_name = port
        self._baud = baud
        self._clock = clock
        self._port: Any = None
        self._resets: list[ResetEvent] = []
        self._rx: list[RxFrame] = []

    def open(self) -> None:
        self._port = serial.Serial(self._port_name, self._baud, timeout=0.05)
        self._port.reset_input_buffer()

    def close(self) -> None:
        if self._port is not None:
            self._port.close()
            self._port = None

    def _require_port(self) -> Any:  # noqa: ANN401 - pyserial ships no usable stubs
        if self._port is None:
            raise RuntimeError("device is not open")
        return self._port

    def info(self) -> DeviceInfo:
        port = self._require_port()
        port.write(b"?info\n")
        fields = _parse_kv(port.readline().decode("ascii", "replace"))
        return DeviceInfo(
            kind="hardware",
            model=fields.get("model", "unknown"),
            firmware_version=fields.get("fw", "unknown"),
            firmware_sha=fields.get("fw_sha", "unknown"),
            hardware_serial=fields.get("serial"),
        )

    def pop_reset_events(self) -> list[ResetEvent]:
        events, self._resets = self._resets, []
        return events

    def is_up(self) -> bool:
        port = self._require_port()
        port.write(b"?ping\n")
        return bool(port.readline().strip() == b"pong")

    # --- PacketLink ------------------------------------------------------

    def send(self, seq: int, payload_len: int = 64) -> None:
        """Transmit one packet carrying a harness-supplied sequence number.

        The device is told what sequence number to send. It is never asked what
        it received -- invariant #4 is a property of the protocol, not of the
        firmware's honesty.
        """
        port = self._require_port()
        port.write(f"tx {seq} {payload_len}\n".encode("ascii"))

    def poll(self, max_frames: int = 256) -> list[RxFrame]:
        port = self._require_port()
        out: list[RxFrame] = []
        while len(out) < max_frames:
            line = port.readline()
            if not line:
                break
            frame = self._parse_rx(line.decode("ascii", "replace"))
            if frame is not None:
                out.append(frame)
        return out

    def _parse_rx(self, line: str) -> RxFrame | None:
        # "rx seq=1234 crc=ok rssi=-71.5" / "reset reason=watchdog boot=0.81"
        if line.startswith("reset "):
            f = _parse_kv(line[len("reset ") :])
            self._resets.append(
                ResetEvent(
                    t_s=self._clock.now(),
                    reason=ResetReason(f.get("reason", "power_on")),
                    planned=f.get("planned") == "1",
                    boot_duration_s=float(f.get("boot", "0")),
                )
            )
            return None
        if not line.startswith("rx "):
            return None
        f = _parse_kv(line[len("rx ") :])
        rssi = f.get("rssi")
        return RxFrame(
            seq=int(f["seq"]),
            crc_ok=f.get("crc") == "ok",
            t_rx_s=self._clock.now(),
            rssi_dbm=float(rssi) if rssi is not None else None,
        )

    # --- RadioStateControl -----------------------------------------------

    def set_radio_state(self, state: RadioState) -> None:
        self._require_port().write(f"radio {state.value}\n".encode("ascii"))

    def get_radio_state(self) -> RadioState:
        port = self._require_port()
        port.write(b"?radio\n")
        return RadioState(port.readline().decode("ascii", "replace").strip())

    # --- ConfigStore -----------------------------------------------------

    def read_config(self) -> Mapping[str, str | int | float]:
        port = self._require_port()
        port.write(b"?config\n")
        return dict(_parse_kv(port.readline().decode("ascii", "replace")))

    def config_crc32(self) -> int:
        port = self._require_port()
        port.write(b"?config_crc\n")
        return int(port.readline().strip(), 16)

    def expected_config_crc32(self) -> int:
        raise RuntimeError(
            "the expected config CRC is what the harness wrote during setup; "
            "it cannot be read back from the device under test -- asking the DUT "
            "what it should contain defeats the purpose of checking"
        )


def _parse_kv(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for token in line.strip().split():
        if "=" in token:
            k, _, v = token.partition("=")
            out[k] = v
    return out
