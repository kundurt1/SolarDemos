"""What a device under test can do, split by capability.

A single fat ``Device`` interface would force every device to stub out things it
cannot physically do -- a serial-attached board has no programmable attenuator,
and pretending it does by raising ``NotImplementedError`` moves the discovery of
that fact to the middle of a run.

So: a thin base for lifecycle and identity, plus one protocol per capability.
Procedures declare what they require; the runner checks before the run starts
and refuses with a clear message. A device advertises a capability by
subclassing its protocol, which gets us nominal signature checking from mypy --
``runtime_checkable`` on its own would only ever check that method *names*
exist.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol, runtime_checkable


class RadioState(StrEnum):
    IDLE = "idle"
    RX = "rx"
    TX = "tx"
    SLEEP = "sleep"


class ResetReason(StrEnum):
    POWER_ON = "power_on"
    WATCHDOG = "watchdog"
    BROWNOUT = "brownout"
    COMMANDED = "commanded"
    THERMAL = "thermal"


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Identity and provenance of the thing under test.

    ``kind`` is not decoration. It is what stops a simulated run from being read
    as a hardware run, and it is carried all the way into the report.
    """

    kind: Literal["simulated", "hardware"]
    model: str
    firmware_version: str
    firmware_sha: str
    hardware_serial: str | None = None


@dataclass(frozen=True, slots=True)
class RxFrame:
    """One frame handed up by the receiver, CRC-good or not.

    A frame with ``crc_ok=False`` arrived but is not an arrival for delivery
    accounting: we know something came in, we do not know that it was this
    packet's payload.
    """

    seq: int
    crc_ok: bool
    t_rx_s: float
    rssi_dbm: float | None = None


@dataclass(frozen=True, slots=True)
class ResetEvent:
    """A device reset. ``planned`` matters for uptime accounting (invariant #5)."""

    t_s: float
    reason: ResetReason
    planned: bool
    boot_duration_s: float


class CapabilityError(RuntimeError):
    """Raised at preflight when a device cannot do what a procedure requires."""


class Device(Protocol):
    """Lifecycle and identity. Deliberately carries nothing domain-specific."""

    def open(self) -> None: ...
    def close(self) -> None: ...
    def info(self) -> DeviceInfo: ...
    def pop_reset_events(self) -> list[ResetEvent]: ...
    def is_up(self) -> bool: ...


@runtime_checkable
class PacketLink(Protocol):
    """Send and receive telemetry packets.

    The caller supplies ``seq``. The device does not generate sequence numbers
    and is never asked how many packets it received -- that is invariant #4, and
    it is enforced here by simply not offering a method that would answer it.
    """

    def send(self, seq: int, payload_len: int = 64) -> None: ...
    def poll(self, max_frames: int = 256) -> list[RxFrame]: ...


@runtime_checkable
class RadioStateControl(Protocol):
    def set_radio_state(self, state: RadioState) -> None: ...
    def get_radio_state(self) -> RadioState: ...


@runtime_checkable
class AttenuatorControl(Protocol):
    """A programmable step attenuator in the RF path. Bench equipment, not the DUT."""

    def set_attenuation_db(self, db: float) -> None: ...
    def attenuation_range_db(self) -> tuple[float, float]: ...


@runtime_checkable
class CurrentSense(Protocol):
    def read_current_ma(self) -> float: ...


@runtime_checkable
class SupplyControl(Protocol):
    """A programmable supply. Required to command the dips TP-006 is about."""

    def set_supply_v(self, volts: float) -> None: ...
    def read_supply_v(self) -> float: ...


@runtime_checkable
class ThermalSense(Protocol):
    def read_die_temp_c(self) -> float: ...


@runtime_checkable
class AmbientControl(Protocol):
    """A thermal chamber. Sets the air around the DUT, not the DUT."""

    def set_ambient_c(self, celsius: float) -> None: ...


@runtime_checkable
class ConfigStore(Protocol):
    """The device's persistent configuration.

    ``config_crc32`` is what the device computes over what it actually holds;
    ``expected_config_crc32`` is what the harness wrote. A mismatch is the whole
    subject of TP-006.
    """

    def read_config(self) -> Mapping[str, str | int | float]: ...
    def config_crc32(self) -> int: ...
    def expected_config_crc32(self) -> int: ...
