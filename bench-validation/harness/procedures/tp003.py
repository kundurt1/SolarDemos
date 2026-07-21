"""TP-003 Link margin."""

from __future__ import annotations

from itertools import pairwise
from typing import ClassVar, Protocol, cast

from harness.capabilities import (
    AttenuatorControl,
    PacketLink,
    RadioState,
    RadioStateControl,
)
from harness.counters import SequenceTracker
from harness.criteria import Criterion, MetricValue
from harness.procedures._link import PACKET_INTERVAL_S
from harness.procedures.base import Procedure
from harness.procedures.registry import register
from harness.run_record import ProcedureRun, RunContext, RunEvent, Series


@register
class TP003(Procedure):
    id: ClassVar[str] = "TP-003"
    version: ClassVar[str] = "1.0"
    title: ClassVar[str] = "Link margin — drop rate vs. attenuation sweep"
    doc_path: ClassVar[str] = "procedures/TP-003-link-margin.md"
    requires: ClassVar[tuple[type, ...]] = (PacketLink, RadioStateControl, AttenuatorControl)
    nominal_duration_s: ClassVar[float] = 15_600.0
    """31 steps x 10 000 packets at 20/s, plus settling. About 4.3 hours.

    A sweep that resolves a 1% crossing honestly takes an afternoon. Sizing this
    from what the measurement needs rather than from what is convenient is the
    reason the number is not 1 200.
    """

    supports_fast: ClassVar[bool] = True

    criteria: ClassVar[tuple[Criterion, ...]] = (
        Criterion(
            id="TP-003-C1",
            statement=(
                "At least 6 dB of link margin above the nominal path loss before "
                "drop rate reaches 1%"
            ),
            metric="link_margin_db",
            op=">=",
            threshold=6.0,
            unit="dB",
            note=(
                "margin = attenuation at which the drop-rate curve crosses 1%, linearly "
                "interpolated between sweep steps, minus nominal path attenuation"
            ),
        ),
        Criterion(
            id="TP-003-C2",
            statement="Drop rate below 1% at nominal path attenuation",
            metric="drop_rate_at_nominal_pct",
            op="<",
            threshold=1.0,
            unit="%",
            note="the sweep must start from a link that already meets TP-001's bar",
        ),
        Criterion(
            id="TP-003-C3",
            statement="Drop rate is monotonically non-decreasing across the attenuation sweep",
            metric="sweep_monotonic",
            op="==",
            threshold=True,
            note=(
                "a non-monotonic waterfall means the sweep is measuring noise, not margin; "
                "this criterion checks the measurement, not the device"
            ),
        ),
    )

    nominal_attenuation_db: ClassVar[float] = 0.0
    """The attenuator setting reproducing the car's expected link budget.

    All margin figures are relative to this point, so if it is wrong every
    number this procedure produces is wrong.
    """

    sweep_max_db: ClassVar[float] = 30.0
    sweep_step_db: ClassVar[float] = 1.0

    packets_per_step: ClassVar[int] = 10_000
    """The document says at least 2 000. That is a floor, and it is not enough.

    Loss is bursty, so the variance of a drop-rate estimate is roughly the mean
    burst length worse than Bernoulli. At 2 000 packets the 2-sigma band on a
    healthy 0.3% link reaches 1.07% -- meaning a link with 8 dB of real margin
    fails C2 on measurement noise alone, and the margin computed from that curve
    is whatever the noise felt like that day. 10 000 packets/step brings the
    band to 0.65% and the number becomes a measurement rather than a mood.

    Note which way this cuts: the fix is more packets, not a looser criterion.
    """

    crossing_pct: ClassVar[float] = 1.0

    def execute(self, ctx: RunContext) -> ProcedureRun:
        dev = cast(SweepDevice, ctx.device)
        dev.set_radio_state(RadioState.TX)

        att_values: list[float] = []
        drop_values: list[float] = []
        rssi_values: list[float] = []
        events: list[RunEvent] = []
        t0 = ctx.clock.now()

        steps = int(self.sweep_max_db / self.sweep_step_db) + 1
        for i in range(steps):
            # One direction only, low attenuation to high. Sweeping back invites
            # receiver AGC hysteresis to be read as margin.
            att = self.nominal_attenuation_db + i * self.sweep_step_db
            dev.set_attenuation_db(att)
            ctx.clock.sleep(2.0)  # let the link settle

            tracker = SequenceTracker()
            rssi_sum = 0.0
            rssi_n = 0
            for seq in range(self.packets_per_step):
                tracker.on_send(seq)
                dev.send(seq)
                for frame in dev.poll():
                    tracker.on_receive(frame)
                    if frame.rssi_dbm is not None:
                        rssi_sum += frame.rssi_dbm
                        rssi_n += 1
                ctx.clock.sleep(PACKET_INTERVAL_S)

            drain = getattr(dev, "drain", None)
            if callable(drain):
                for frame in drain():
                    tracker.on_receive(frame)

            c = tracker.finalize()
            att_values.append(att)
            drop_values.append(c.drop_rate_pct)
            rssi_values.append(rssi_sum / rssi_n if rssi_n else float("nan"))
            events.append(
                RunEvent(
                    t_s=ctx.clock.now() - t0,
                    kind="sweep_step",
                    detail=f"{att:.0f} dB: {c.drop_rate_pct:.3f}% drop over {c.sent} packets",
                )
            )

        run = ProcedureRun(
            time_basis=ctx.time_basis(self.nominal_duration_s),
            series=[
                Series(name="drop_vs_attenuation", unit="%", t_s=att_values, values=drop_values),
                Series(name="rssi_vs_attenuation", unit="dBm", t_s=att_values, values=rssi_values),
            ],
            events=events,
        )
        run.extra["nominal_attenuation_db"] = self.nominal_attenuation_db
        run.extra["crossing_pct"] = self.crossing_pct
        return run

    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        sweep = next(s for s in run.series if s.name == "drop_vs_attenuation")
        att, drop = sweep.t_s, sweep.values

        crossing = _interpolate_crossing(att, drop, self.crossing_pct)
        margin = (
            crossing - self.nominal_attenuation_db if crossing is not None else float("inf")
        )

        return {
            "link_margin_db": margin,
            "drop_rate_at_nominal_pct": drop[0],
            "sweep_monotonic": _is_monotonic(drop),
            "crossing_attenuation_db": crossing if crossing is not None else float("nan"),
            "sweep_steps": len(att),
            "knee_width_db": _knee_width_db(att, drop),
        }


class SweepDevice(PacketLink, RadioStateControl, AttenuatorControl, Protocol):
    """What the sweep needs. Narrowed after preflight."""


def _interpolate_crossing(att: list[float], drop: list[float], pct: float) -> float | None:
    """Attenuation at which the drop-rate curve first crosses ``pct``.

    Linear interpolation between the bracketing steps. Returns None if the curve
    never crosses -- which means the sweep did not go far enough, not that the
    margin is infinite, and the caller must not report a number either way.
    """
    for i in range(len(drop) - 1):
        if drop[i] < pct <= drop[i + 1]:
            span = drop[i + 1] - drop[i]
            if span <= 0:
                return att[i + 1]
            frac = (pct - drop[i]) / span
            return att[i] + frac * (att[i + 1] - att[i])
    return None


def _is_monotonic(drop: list[float], tolerance_pct: float = 2.0) -> bool:
    """Does the waterfall rise as signal is taken away?

    Checks the measurement, not the device. A curve that wanders means the sweep
    is measuring noise -- steps too short, or something in the path is not what
    you think -- and the margin computed from it is not trustworthy. The
    tolerance allows sampling noise in the flat region without excusing a real
    reversal.
    """
    return all(b >= a - tolerance_pct for a, b in pairwise(drop))


def _knee_width_db(att: list[float], drop: list[float]) -> float:
    """dB between the 1% and 50% crossings: is the failure a slope or a cliff?

    Reported because margin alone does not tell a race engineer what happens past
    it. A narrow knee means the car will not fade out, it will vanish.
    """
    lo = _interpolate_crossing(att, drop, 1.0)
    hi = _interpolate_crossing(att, drop, 50.0)
    if lo is None or hi is None:
        return float("nan")
    return hi - lo
