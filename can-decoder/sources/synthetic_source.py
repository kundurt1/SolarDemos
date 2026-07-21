"""Generates a plausible synthetic vehicle run: no hardware, no captures.

Everything here is deterministic given `seed` -- there is no `random`
module state shared with anything else, and no wall-clock reads (per
CLAUDE.md's timestamp invariant). Frame values are produced via
`decode.decoder.encode_message`, the same encode path the round-trip tests
use, so decoding a synthetic frame always recovers the value that generated
it (within quantization error).

A handful of frames with IDs the DBC doesn't model are sprinkled in, to
exercise the "unknown ID is counted, never fatal" invariant end-to-end.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterator

from dbc.parser import Database, Message, Signal
from decode.decoder import encode_message
from decode.frame import Frame
from sources.source import Source

# A diagnostic-request-style ID this DBC intentionally does not model.
_UNKNOWN_ID = 0x7DF

ValueFn = Callable[[float, Message, random.Random], dict[str, float]]


def _clamp(value: float, sig: Signal) -> float:
    return min(max(value, sig.minimum), sig.maximum)


def _sig_map(message: Message) -> dict[str, Signal]:
    return {sig.name: sig for sig in message.signals}


class SyntheticSource(Source):
    """Replays a `duration`-second synthetic drive at fixed per-message rates."""

    def __init__(self, db: Database, duration: float, seed: int = 0, speed: float = 1.0) -> None:
        if duration < 0:
            raise ValueError(f"duration must be >= 0, got {duration}")
        if speed <= 0:
            raise ValueError(f"speed must be > 0, got {speed}")
        self._db = db
        self._duration = duration
        self._seed = seed
        self._speed = speed

    def frames(self) -> Iterator[Frame]:
        rng = random.Random(self._seed)
        events: list[tuple[float, Frame]] = []
        events += self._schedule("BMS_PACK", 0.1, self._bms_pack_values, rng)
        events += self._schedule("BMS_CELLS", 0.2, self._bms_cells_values, rng)
        events += self._schedule_mppt(rng)
        events += self._schedule("MOTOR_STATUS", 0.05, self._motor_values, rng)
        events += self._schedule("DRIVER_INPUT", 0.02, self._driver_values, rng)
        events += self._schedule_unknown(rng)
        events.sort(key=lambda pair: pair[0])
        for _, frame in events:
            yield frame

    def _period(self, base_period: float) -> float:
        return base_period / self._speed

    def _frac(self, t: float) -> float:
        return t / self._duration if self._duration > 0 else 0.0

    def _schedule(
        self, message_name: str, base_period: float, value_fn: ValueFn, rng: random.Random
    ) -> list[tuple[float, Frame]]:
        message = self._db.by_name[message_name]
        period = self._period(base_period)
        out: list[tuple[float, Frame]] = []
        t = 0.0
        while t <= self._duration:
            values = value_fn(t, message, rng)
            data = bytes(encode_message(message, values))
            out.append((t, Frame(message.frame_id, len(data), data, t)))
            t += period
        return out

    def _schedule_mppt(self, rng: random.Random) -> list[tuple[float, Frame]]:
        message = self._db.by_name["MPPT_STRING_DETAIL"]
        sigs = _sig_map(message)
        period = self._period(0.5)
        out: list[tuple[float, Frame]] = []
        t = 0.0
        idx = 0
        while t <= self._duration:
            state = idx % 3
            frac = self._frac(t)
            base_v = 60.0 + 8.0 * math.sin(t / 20.0 + state) * (1.0 - 0.4 * frac)
            base_i = 3.0 + 1.5 * math.sin(t / 15.0 + state) * (1.0 - 0.3 * frac)
            v_name, i_name = f"string_{state}_v", f"string_{state}_i"
            values = {
                "mppt_state": float(state),
                v_name: _clamp(base_v + rng.uniform(-1.0, 1.0), sigs[v_name]),
                i_name: _clamp(base_i + rng.uniform(-0.2, 0.2), sigs[i_name]),
            }
            data = bytes(encode_message(message, values))
            out.append((t, Frame(message.frame_id, len(data), data, t)))
            t += period
            idx += 1
        return out

    def _schedule_unknown(self, rng: random.Random) -> list[tuple[float, Frame]]:
        period = self._period(4.0)
        out: list[tuple[float, Frame]] = []
        t = period
        while t <= self._duration:
            payload = bytes(rng.randrange(0, 256) for _ in range(8))
            out.append((t, Frame(_UNKNOWN_ID, len(payload), payload, t)))
            t += period
        return out

    # -- per-message value generators -------------------------------------

    def _bms_pack_values(self, t: float, message: Message, rng: random.Random) -> dict[str, float]:
        sigs = _sig_map(message)
        frac = self._frac(t)
        fault = 1.0 if rng.random() < 0.002 else 0.0
        voltage = 118.0 - 12.0 * frac + rng.uniform(-0.3, 0.3)
        current = 8.0 + 4.0 * math.sin(t / 9.0) + rng.uniform(-0.5, 0.5)
        temp = 22.0 + 18.0 * frac + rng.uniform(-1.0, 1.0)
        soc = 95.0 - 45.0 * frac + rng.uniform(-0.3, 0.3)
        return {
            "pack_voltage_v": _clamp(voltage, sigs["pack_voltage_v"]),
            "pack_current_a": _clamp(current, sigs["pack_current_a"]),
            "pack_temp_c": _clamp(temp, sigs["pack_temp_c"]),
            "soc_pct": _clamp(soc, sigs["soc_pct"]),
            "bms_fault": _clamp(fault, sigs["bms_fault"]),
        }

    def _bms_cells_values(self, t: float, message: Message, rng: random.Random) -> dict[str, float]:
        sigs = _sig_map(message)
        frac = self._frac(t)
        base = 4.15 - 0.35 * frac
        return {
            f"cell_voltage_{i}": _clamp(base + rng.uniform(-0.02, 0.02), sigs[f"cell_voltage_{i}"])
            for i in range(4)
        }

    def _motor_values(self, t: float, message: Message, rng: random.Random) -> dict[str, float]:
        sigs = _sig_map(message)
        frac = self._frac(t)
        rpm = max(0.0, 3000.0 + 1500.0 * math.sin(t / 6.0) - 200.0 * frac)
        temp = 30.0 + 25.0 * frac + rng.uniform(-1.0, 1.0)
        bus_current = 15.0 * math.sin(t / 6.0) + rng.uniform(-2.0, 2.0)
        return {
            "rpm": _clamp(rpm + rng.uniform(-20.0, 20.0), sigs["rpm"]),
            "motor_temp_c": _clamp(temp, sigs["motor_temp_c"]),
            "bus_current_a": _clamp(bus_current, sigs["bus_current_a"]),
            "controller_fault": 0.0,
        }

    def _driver_values(self, t: float, message: Message, rng: random.Random) -> dict[str, float]:
        sigs = _sig_map(message)
        throttle = max(0.0, 55.0 + 40.0 * math.sin(t / 6.0) + rng.uniform(-3.0, 3.0))
        brake = max(0.0, -20.0 * math.sin(t / 6.0) + rng.uniform(-1.0, 1.0))
        return {
            "throttle_pct": _clamp(throttle, sigs["throttle_pct"]),
            "brake_pct": _clamp(brake, sigs["brake_pct"]),
            "drive_mode": 2.0,  # "drive"
        }
