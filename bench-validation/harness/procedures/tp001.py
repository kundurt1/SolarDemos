"""TP-001 Packet integrity."""

from __future__ import annotations

from typing import ClassVar

from harness.capabilities import PacketLink, RadioStateControl
from harness.criteria import Criterion, MetricValue
from harness.procedures._link import link_metrics, sustained_tx
from harness.procedures.base import Procedure
from harness.procedures.registry import register
from harness.run_record import ProcedureRun, RunContext


@register
class TP001(Procedure):
    id: ClassVar[str] = "TP-001"
    version: ClassVar[str] = "1.0"
    title: ClassVar[str] = "Packet integrity — sustained TX drop rate"
    doc_path: ClassVar[str] = "procedures/TP-001-packet-integrity.md"
    requires: ClassVar[tuple[type, ...]] = (PacketLink, RadioStateControl)
    nominal_duration_s: ClassVar[float] = 600.0
    supports_fast: ClassVar[bool] = True

    criteria: ClassVar[tuple[Criterion, ...]] = (
        Criterion(
            id="TP-001-C1",
            statement="Packet drop rate below 1% over sustained transmission",
            metric="drop_rate_pct",
            op="<",
            threshold=1.0,
            unit="%",
            note=(
                "drop = packets sent minus distinct CRC-good arrivals, counted against "
                "harness-generated sequence numbers; a reordered packet is not a dropped packet"
            ),
        ),
        Criterion(
            id="TP-001-C2",
            statement="Out-of-order delivery below 0.5% of packets sent",
            metric="out_of_order_pct",
            op="<",
            threshold=0.5,
            unit="%",
            note="reordering is reported separately rather than folded into the drop rate",
        ),
        Criterion(
            id="TP-001-C3",
            statement="CRC failures below 0.5% of frames received",
            metric="crc_fail_pct",
            op="<",
            threshold=0.5,
            unit="%",
            note="a corrupt frame arrived but delivered nothing; tracked apart from silent loss",
        ),
    )

    def execute(self, ctx: RunContext) -> ProcedureRun:
        link = sustained_tx(ctx.device, ctx.clock, ctx.duration_s)
        return ProcedureRun(
            time_basis=ctx.time_basis(self.nominal_duration_s),
            link=link.counters,
            series=link.series,
            events=link.events,
            resets=link.resets,
        )

    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        assert run.link is not None
        return link_metrics(run.link)
