"""What a run produces, before it becomes a report.

``ProcedureRun`` is raw observation: counters, series, events. Deriving metrics
from it and judging those metrics against criteria happens elsewhere, so that
the thing which *measures* and the thing which *judges* are separable and the
judgement can be recorded next to the evidence it was made from.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from harness.capabilities import ResetEvent
from harness.clock import Clock, WallClockStopwatch
from harness.counters import LinkCounters, UptimeCounters

EvidenceClass = Literal["qualification", "engineering"]
TimeMode = Literal["realtime", "compressed"]


@dataclass(frozen=True, slots=True)
class TimeBasis:
    """How much of this run was real time.

    Kept as four separate numbers rather than one duration because the
    interesting question is never "how long did it take" -- it is "how long did
    the device experience, versus how long did you actually wait". A single
    duration field is exactly how a 47-second run comes to be described as 24
    hours.
    """

    mode: TimeMode
    nominal_duration_s: float
    """What the procedure calls for."""

    observed_duration_s: float
    """Device time simulated or elapsed."""

    wall_clock_duration_s: float
    """What you actually waited."""

    @property
    def compression_ratio(self) -> float:
        if self.wall_clock_duration_s <= 0:
            return 1.0
        return self.observed_duration_s / self.wall_clock_duration_s

    @property
    def evidence_class(self) -> EvidenceClass:
        """A time-compressed run is engineering evidence, never qualification.

        Not a judgement call the operator gets to make -- it follows from the
        mode, so it cannot be argued up.
        """
        return "qualification" if self.mode == "realtime" else "engineering"

    @property
    def duration_shortfall_s(self) -> float:
        """Positive when the run was shorter than the procedure calls for."""
        return max(0.0, self.nominal_duration_s - self.observed_duration_s)


@dataclass(frozen=True, slots=True)
class Series:
    """A named time series recorded during a run, for plots and for evidence."""

    name: str
    unit: str
    t_s: list[float]
    values: list[float]


@dataclass(frozen=True, slots=True)
class RunEvent:
    """Something worth noting on a timeline."""

    t_s: float
    kind: str
    detail: str


@dataclass
class RunContext:
    """What a procedure is handed in order to execute.

    The device is typed as ``object`` here and narrowed by the procedure after
    the runner's preflight has already proved the required capabilities are
    present. The alternative -- a union of every capability -- would put the
    god-object back in through the type system.
    """

    device: object
    clock: Clock
    duration_s: float
    fast: bool
    seed: int
    stopwatch: WallClockStopwatch = field(default_factory=WallClockStopwatch)
    _t0: float | None = None

    def start(self) -> None:
        self._t0 = self.clock.now()

    def time_basis(self, nominal_duration_s: float) -> TimeBasis:
        """Build the run's time basis from both clocks.

        Procedures call this rather than assembling a TimeBasis themselves, so
        that no procedure can accidentally report device time as wall time. The
        two numbers come from two independent sources and both go in the report.
        """
        t0 = self._t0 if self._t0 is not None else 0.0
        return TimeBasis(
            mode=self.clock.mode,
            nominal_duration_s=nominal_duration_s,
            observed_duration_s=self.clock.now() - t0,
            wall_clock_duration_s=self.stopwatch.elapsed_s(),
        )


@dataclass
class ProcedureRun:
    """Raw observation from one execution. No verdicts, no derived metrics."""

    time_basis: TimeBasis
    link: LinkCounters | None = None
    uptime: UptimeCounters | None = None
    series: list[Series] = field(default_factory=list)
    events: list[RunEvent] = field(default_factory=list)
    resets: list[ResetEvent] = field(default_factory=list)
    extra: dict[str, float | int | bool | str] = field(default_factory=dict)
    """Procedure-specific raw observations, e.g. TP-006's per-dip outcomes."""
