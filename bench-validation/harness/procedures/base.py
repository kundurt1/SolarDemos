"""What a procedure is.

The split that matters: ``execute`` observes, ``derive_metrics`` reduces, and
the criteria -- declared as class data, frozen in the lock, rendered into the
document -- judge. A procedure cannot judge itself, because the judging is done
by data it declared before it could run.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from harness.criteria import Criterion, MetricValue, criteria_digest
from harness.run_record import ProcedureRun, RunContext


class Procedure(ABC):
    """A bench test procedure, in executable form.

    The class attributes are the contract with the document in ``procedures/``.
    ``tests/test_procedure_docs.py`` holds them to it, and
    ``tests/test_criteria_lock.py`` holds ``criteria`` to what was committed.
    """

    id: ClassVar[str]
    """Immutable forever. TP-004 is TP-004 in every report ever written."""

    version: ClassVar[str]
    """Bumps whenever criteria change. Never a silent in-place edit."""

    title: ClassVar[str]
    doc_path: ClassVar[str]

    requires: ClassVar[tuple[type, ...]]
    """Capability protocols. Checked at preflight, before the run starts."""

    criteria: ClassVar[tuple[Criterion, ...]]
    nominal_duration_s: ClassVar[float]
    """What the procedure calls for. A shorter run is recorded as a shortfall."""

    supports_fast: ClassVar[bool]
    """Whether time compression is meaningful for this procedure."""

    @abstractmethod
    def execute(self, ctx: RunContext) -> ProcedureRun:
        """Run the procedure and collect raw observation. No judging."""

    @abstractmethod
    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        """Reduce raw observation to the flat metrics the criteria name.

        All of a procedure's cleverness belongs here. Criteria stay dumb so they
        stay diffable.
        """

    @classmethod
    def criteria_digest(cls) -> str:
        return criteria_digest(cls.id, cls.version, cls.criteria)

    @classmethod
    def criterion_ids(cls) -> tuple[str, ...]:
        return tuple(c.id for c in cls.criteria)
