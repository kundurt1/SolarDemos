"""Pass/fail criteria: declared once, in code, and frozen.

A criterion is deliberately dumb: one scalar comparison against one key of a
flat metrics dict. Everything hard about a procedure lives in its
``derive_metrics``, never in the shape of a criterion. That is what keeps
criteria renderable into a document, hashable into a digest, and readable in a
diff -- which is what invariant #1 needs in order to be checkable rather than
merely asserted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

Op = Literal["<", "<=", ">", ">=", "==", "!="]
MetricValue = float | int | bool
Verdict = Literal["pass", "fail", "error"]

_OPS: dict[Op, str] = {
    "<": "below",
    "<=": "at most",
    ">": "above",
    ">=": "at least",
    "==": "equal to",
    "!=": "not equal to",
}


def _format_value(value: MetricValue) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


@dataclass(frozen=True, slots=True)
class CriterionResult:
    """The outcome of evaluating one criterion against one run's metrics."""

    criterion_id: str
    observed: MetricValue | None
    verdict: Verdict
    detail: str


@dataclass(frozen=True, slots=True)
class Criterion:
    """One pass/fail bar.

    ``statement`` is prose for a human executing the procedure by hand.
    ``metric``/``op``/``threshold`` are what the harness actually evaluates.
    Both are rendered side by side into the procedure document so a reviewer can
    agree, once, that they say the same thing -- and both are covered by the
    digest, so neither can drift afterwards without the lock test noticing.
    """

    id: str
    statement: str
    metric: str
    op: Op
    threshold: MetricValue
    unit: str = ""
    note: str = ""

    def expression(self) -> str:
        """The machine-checkable form, e.g. ``drop_rate_pct < 1.0 %``."""
        unit = f" {self.unit}" if self.unit else ""
        return f"{self.metric} {self.op} {_format_value(self.threshold)}{unit}"

    def evaluate(self, metrics: Mapping[str, MetricValue]) -> CriterionResult:
        """Judge one criterion.

        A metric the procedure failed to derive is an ``error``, never a silent
        pass. A criterion that cannot be evaluated has not been met.
        """
        if self.metric not in metrics:
            return CriterionResult(
                criterion_id=self.id,
                observed=None,
                verdict="error",
                detail=(
                    f"metric {self.metric!r} was not derived by the procedure; "
                    f"criterion could not be evaluated"
                ),
            )
        observed = metrics[self.metric]
        passed = _compare(observed, self.op, self.threshold)
        unit = f" {self.unit}" if self.unit else ""
        return CriterionResult(
            criterion_id=self.id,
            observed=observed,
            verdict="pass" if passed else "fail",
            detail=(
                f"observed {self.metric} = {_format_value(observed)}{unit}; "
                f"required {_OPS[self.op]} {_format_value(self.threshold)}{unit}"
            ),
        )

    def to_canonical(self) -> dict[str, object]:
        """The digest input. Field order here is part of the frozen digest."""
        return {
            "id": self.id,
            "statement": self.statement,
            "metric": self.metric,
            "op": self.op,
            "threshold": self.threshold,
            "unit": self.unit,
            "note": self.note,
        }


def _compare(observed: MetricValue, op: Op, threshold: MetricValue) -> bool:
    match op:
        case "<":
            return observed < threshold
        case "<=":
            return observed <= threshold
        case ">":
            return observed > threshold
        case ">=":
            return observed >= threshold
        case "==":
            return observed == threshold
        case "!=":
            return observed != threshold


def criteria_digest(procedure_id: str, version: str, criteria: Sequence[Criterion]) -> str:
    """SHA-256 over the criteria as declared, bound to their procedure and version.

    Bound to id and version deliberately: the same thresholds under a different
    procedure are a different bar, and the lock records (id, version) -> digest.
    """
    payload = {
        "procedure_id": procedure_id,
        "version": version,
        "criteria": [c.to_canonical() for c in criteria],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def overall_verdict(results: Sequence[CriterionResult]) -> Verdict:
    """Any error is an error; any failure is a failure; otherwise pass.

    Errors outrank failures because an un-evaluated criterion means the run did
    not answer the question, which is a different thing from answering it badly.
    """
    if not results:
        return "error"
    if any(r.verdict == "error" for r in results):
        return "error"
    if any(r.verdict == "fail" for r in results):
        return "fail"
    return "pass"


def render_criteria_table(criteria: Sequence[Criterion]) -> str:
    """Render the generated block that appears in every procedure document.

    Byte-compared against the document by ``tests/test_procedure_docs.py``, so
    this function is the single source of that table's text.
    """
    lines = [
        "| ID | Criterion | Evaluated as | Notes |",
        "|----|-----------|--------------|-------|",
    ]
    for c in criteria:
        note = c.note or "—"
        lines.append(f"| {c.id} | {c.statement} | `{c.expression()}` | {note} |")
    return "\n".join(lines)
