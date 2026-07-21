"""TP-004 Power draw."""

from __future__ import annotations

import statistics
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol, cast

from harness.capabilities import CurrentSense, PacketLink, RadioState, RadioStateControl
from harness.criteria import Criterion, MetricValue
from harness.procedures.base import Procedure
from harness.procedures.registry import register
from harness.run_record import ProcedureRun, RunContext, RunEvent, Series

REPO_ROOT = Path(__file__).resolve().parents[2]


@register
class TP004(Procedure):
    id: ClassVar[str] = "TP-004"
    version: ClassVar[str] = "1.0"
    title: ClassVar[str] = "Power draw — current per radio state vs. datasheet"
    doc_path: ClassVar[str] = "procedures/TP-004-power-draw.md"
    requires: ClassVar[tuple[type, ...]] = (PacketLink, RadioStateControl, CurrentSense)
    nominal_duration_s: ClassVar[float] = 480.0
    supports_fast: ClassVar[bool] = True

    datasheet: ClassVar[str] = "procedures/data/datasheet-rev-a.toml"
    """The expectation is a versioned procedure input, not a constant in harness code."""

    criteria: ClassVar[tuple[Criterion, ...]] = (
        Criterion(
            id="TP-004-C1",
            statement="Mean TX current within 10% of the datasheet figure",
            metric="current_tx_delta_pct",
            op="<=",
            threshold=10.0,
            unit="%",
            note="absolute deviation; drawing far less than the datasheet is also a finding",
        ),
        Criterion(
            id="TP-004-C2",
            statement="Mean RX current within 10% of the datasheet figure",
            metric="current_rx_delta_pct",
            op="<=",
            threshold=10.0,
            unit="%",
        ),
        Criterion(
            id="TP-004-C3",
            statement="Mean idle current within 10% of the datasheet figure",
            metric="current_idle_delta_pct",
            op="<=",
            threshold=10.0,
            unit="%",
        ),
        Criterion(
            id="TP-004-C4",
            statement="Mean sleep current within 20% of the datasheet figure",
            metric="current_sleep_delta_pct",
            op="<=",
            threshold=20.0,
            unit="%",
            note=(
                "wider than the active states on purpose: sleep current is small enough that "
                "shunt measurement error dominates, and a tighter bar would be measuring the "
                "bench rather than the device"
            ),
        ),
    )

    settle_s: ClassVar[float] = 5.0
    sample_s: ClassVar[float] = 60.0
    sample_hz: ClassVar[float] = 10.0

    def execute(self, ctx: RunContext) -> ProcedureRun:
        dev = cast(PowerDevice, ctx.device)
        expected = load_datasheet(self.datasheet)

        series: list[Series] = []
        events: list[RunEvent] = []
        run_extra: dict[str, float | int | bool | str] = {
            "datasheet": self.datasheet,
            "datasheet_revision": expected.revision,
        }
        t0 = ctx.clock.now()

        for state in (RadioState.SLEEP, RadioState.IDLE, RadioState.RX, RadioState.TX):
            dev.set_radio_state(state)
            ctx.clock.sleep(self.settle_s)

            samples: list[float] = []
            times: list[float] = []
            n = int(self.sample_s * self.sample_hz)
            for _ in range(n):
                if state is RadioState.TX:
                    # TX current measured while not transmitting is a number
                    # about nothing.
                    dev.send(0)
                    dev.poll()
                samples.append(dev.read_current_ma())
                times.append(ctx.clock.now() - t0)
                ctx.clock.sleep(1.0 / self.sample_hz)

            series.append(
                Series(name=f"current_{state.value}", unit="mA", t_s=times, values=samples)
            )
            mean = statistics.fmean(samples)
            run_extra[f"current_{state.value}_mean_ma"] = mean
            run_extra[f"current_{state.value}_sd_ma"] = statistics.stdev(samples)
            run_extra[f"current_{state.value}_min_ma"] = min(samples)
            run_extra[f"current_{state.value}_max_ma"] = max(samples)
            run_extra[f"current_{state.value}_n"] = len(samples)
            run_extra[f"datasheet_{state.value}_ma"] = expected.current_ma[state.value]
            events.append(
                RunEvent(
                    t_s=ctx.clock.now() - t0,
                    kind="state_measured",
                    detail=(
                        f"{state.value}: {mean:.2f} mA measured vs "
                        f"{expected.current_ma[state.value]:.2f} mA "
                        f"datasheet rev {expected.revision}"
                    ),
                )
            )

        run = ProcedureRun(
            time_basis=ctx.time_basis(self.nominal_duration_s),
            series=series,
            events=events,
        )
        run.extra.update(run_extra)
        return run

    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        metrics: dict[str, MetricValue] = {}
        for state in ("sleep", "idle", "rx", "tx"):
            measured = float(run.extra[f"current_{state}_mean_ma"])
            datasheet = float(run.extra[f"datasheet_{state}_ma"])
            metrics[f"current_{state}_mean_ma"] = measured
            metrics[f"datasheet_{state}_ma"] = datasheet
            # Absolute deviation. Drawing far LESS than the datasheet is a
            # finding, not a bonus: a radio that "sleeps" at a twentieth of its
            # rated current never entered sleep, and that will cost you the link
            # rather than save you a milliamp.
            metrics[f"current_{state}_delta_pct"] = abs(measured - datasheet) / datasheet * 100.0
        return metrics


class PowerDevice(PacketLink, RadioStateControl, CurrentSense, Protocol):
    """What TP-004 needs. Narrowed after preflight."""


@dataclass(frozen=True, slots=True)
class Datasheet:
    revision: str
    issued: str
    part: str
    current_ma: dict[str, float]


def load_datasheet(path: str) -> Datasheet:
    """Load the vendor's expectation from a versioned procedure input."""
    data = tomllib.loads((REPO_ROOT / path).read_text(encoding="utf-8"))
    return Datasheet(
        revision=data["revision"],
        issued=data["issued"],
        part=data["part"],
        current_ma=dict(data["current_ma"]),
    )
