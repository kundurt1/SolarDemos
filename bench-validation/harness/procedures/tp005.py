"""TP-005 Thermal."""

from __future__ import annotations

from typing import ClassVar, cast

from harness.capabilities import (
    AmbientControl,
    PacketLink,
    RadioStateControl,
    ResetReason,
    ThermalSense,
)
from harness.criteria import Criterion, MetricValue
from harness.procedures._link import link_metrics, sustained_tx
from harness.procedures.base import Procedure
from harness.procedures.registry import register
from harness.run_record import ProcedureRun, RunContext, RunEvent


@register
class TP005(Procedure):
    id: ClassVar[str] = "TP-005"
    version: ClassVar[str] = "1.0"
    title: ClassVar[str] = "Thermal — sustained TX at elevated ambient"
    doc_path: ClassVar[str] = "procedures/TP-005-thermal.md"
    requires: ClassVar[tuple[type, ...]] = (
        PacketLink,
        RadioStateControl,
        ThermalSense,
        AmbientControl,
    )
    nominal_duration_s: ClassVar[float] = 3600.0
    supports_fast: ClassVar[bool] = True

    ambient_c: ClassVar[float] = 55.0
    """Chamber setpoint. Roughly a closed car body in Australian sun."""

    shutdown_threshold_c: ClassVar[float] = 85.0
    """The device's thermal shutdown limit, from the datasheet. Headroom is
    measured against this, so it is stated here rather than read back from the
    device -- a part that is wrong about its own limit is exactly the case this
    procedure needs to catch."""

    criteria: ClassVar[tuple[Criterion, ...]] = (
        Criterion(
            id="TP-005-C1",
            statement="No thermal shutdown during sustained TX at 55 °C ambient",
            metric="thermal_shutdowns",
            op="==",
            threshold=0,
            note="a thermal reset here is a hard fail regardless of what the link did",
        ),
        Criterion(
            id="TP-005-C2",
            statement="Peak die temperature at least 10 °C below the shutdown threshold",
            metric="thermal_headroom_c",
            op=">=",
            threshold=10.0,
            unit="°C",
            note=(
                "not shutting down is not the same as having margin; measured after the "
                "thermal transient has settled"
            ),
        ),
        Criterion(
            id="TP-005-C3",
            statement="Packet drop rate below 1% while hot",
            metric="drop_rate_pct",
            op="<",
            threshold=1.0,
            unit="%",
            note="TP-001's bar must survive temperature, or TP-001 was measured in a fridge",
        ),
        Criterion(
            id="TP-005-C4",
            statement="No unplanned resets while hot",
            metric="unplanned_resets",
            op="==",
            threshold=0,
            note=(
                "recorded here because temperature is the most likely aggravator of a "
                "marginal watchdog; TP-002 is where such a fault usually shows up first"
            ),
        ),
    )

    def execute(self, ctx: RunContext) -> ProcedureRun:
        chamber = cast(AmbientControl, ctx.device)
        chamber.set_ambient_c(self.ambient_c)

        # Step 2 of the procedure: soak at setpoint before the run starts. The
        # device is not powered into TX cold -- we are testing it at 55 C, not
        # testing it warming up.
        ctx.clock.sleep(1800.0)

        link = sustained_tx(
            ctx.device, ctx.clock, ctx.duration_s, sample_temp=True, track_uptime=True
        )

        run = ProcedureRun(
            time_basis=ctx.time_basis(self.nominal_duration_s),
            link=link.counters,
            uptime=link.uptime,
            series=link.series,
            events=link.events,
            resets=link.resets,
        )
        run.extra["ambient_c"] = self.ambient_c
        run.extra["thermal_shutdown_c"] = self.shutdown_threshold_c
        run.events.append(
            RunEvent(t_s=0.0, kind="chamber", detail=f"ambient setpoint {self.ambient_c} °C")
        )
        return run

    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        assert run.link is not None
        assert run.uptime is not None
        metrics: dict[str, MetricValue] = dict(link_metrics(run.link))

        shutdowns = sum(1 for r in run.resets if r.reason is ResetReason.THERMAL)
        peak = self._settled_peak_c(run)

        metrics.update(
            {
                "thermal_shutdowns": shutdowns,
                "settled_peak_die_c": peak,
                # Headroom, not survival. A board that settles at 84 C against an
                # 85 C limit did not shut down today and will next summer.
                "thermal_headroom_c": self.shutdown_threshold_c - peak,
                "ambient_c": self.ambient_c,
                "unplanned_resets": run.uptime.unplanned_resets,
                "uptime_pct": run.uptime.uptime_pct,
            }
        )
        return metrics

    def _settled_peak_c(self, run: ProcedureRun) -> float:
        """Peak die temperature after the thermal transient has settled.

        Taking the peak over the whole run would be honest but pessimistic; the
        real question is what it stabilises at. Taking it too early is the
        dangerous direction -- it under-reports steady state and passes a board
        that would have failed at minute 20 -- so we discard the first quarter of
        the samples and take the worst of what remains.
        """
        series = next((s for s in run.series if s.name == "die_temp"), None)
        if series is None or not series.values:
            return float("nan")
        settled_from = len(series.values) // 4
        tail = series.values[settled_from:] or series.values
        return max(tail)
