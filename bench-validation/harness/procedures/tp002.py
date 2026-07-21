"""TP-002 Soak / uptime."""

from __future__ import annotations

from typing import ClassVar

from harness.capabilities import PacketLink, RadioStateControl, ThermalSense
from harness.criteria import Criterion, MetricValue
from harness.procedures._link import link_metrics, sustained_tx
from harness.procedures.base import Procedure
from harness.procedures.registry import register
from harness.run_record import ProcedureRun, RunContext


@register
class TP002(Procedure):
    id: ClassVar[str] = "TP-002"
    version: ClassVar[str] = "1.0"
    title: ClassVar[str] = "Soak / uptime — 24 h continuous run"
    doc_path: ClassVar[str] = "procedures/TP-002-soak-uptime.md"
    requires: ClassVar[tuple[type, ...]] = (PacketLink, RadioStateControl, ThermalSense)
    nominal_duration_s: ClassVar[float] = 86400.0
    supports_fast: ClassVar[bool] = True

    criteria: ClassVar[tuple[Criterion, ...]] = (
        Criterion(
            id="TP-002-C1",
            statement="System uptime above 99% across the full observation window",
            metric="uptime_pct",
            op=">",
            threshold=99.0,
            unit="%",
            note=(
                "the denominator is the entire window; nothing is excluded. Planned resets "
                "count against uptime and this procedure does not exempt them"
            ),
        ),
        Criterion(
            id="TP-002-C2",
            statement="No unplanned resets",
            metric="unplanned_resets",
            op="==",
            threshold=0,
            note="watchdog, brownout and thermal resets are all unplanned",
        ),
        Criterion(
            id="TP-002-C3",
            statement="Packet drop rate below 1% sustained across the soak",
            metric="drop_rate_pct",
            op="<",
            threshold=1.0,
            unit="%",
            note="the TP-001 bar, held for 24 h rather than 10 min",
        ),
    )

    def execute(self, ctx: RunContext) -> ProcedureRun:
        link = sustained_tx(
            ctx.device, ctx.clock, ctx.duration_s, sample_temp=True, track_uptime=True
        )
        return ProcedureRun(
            time_basis=ctx.time_basis(self.nominal_duration_s),
            link=link.counters,
            uptime=link.uptime,
            series=link.series,
            events=link.events,
            resets=link.resets,
        )

    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        assert run.link is not None
        assert run.uptime is not None
        u = run.uptime
        metrics: dict[str, MetricValue] = dict(link_metrics(run.link))
        metrics.update(
            {
                # Invariant #5: window_s is the whole observation window and
                # down_s includes every second the device was not there. No
                # procedure-specific exclusions, and this one grants none.
                "uptime_pct": u.uptime_pct,
                "window_s": u.window_s,
                "down_s": u.down_s,
                "unplanned_resets": u.unplanned_resets,
                "planned_resets": u.planned_resets,
                "total_resets": u.total_resets,
            }
        )
        return metrics
