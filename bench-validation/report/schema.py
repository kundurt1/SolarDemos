"""The report schema.

A report is a run record (``harness.runner.build_record``) plus a
``schema_version`` and a content-hash ``signature``. "A report that doesn't
validate isn't a report" is only true if something actually refuses to accept
one that doesn't -- that refusal is this module.

Two things are checked here that a human reviewer would otherwise have to
notice by eye:

1. A time-compressed run can never be labelled ``qualification`` evidence.
   ``harness.run_record.TimeBasis.evidence_class`` already derives this
   correctly for any run the harness itself produces, so this check exists for
   the report that did *not* come from the harness -- a hand-edited JSON file,
   or a future schema version's writer that got it wrong. The lie is refused
   at validation time rather than merely discouraged in a docstring.
2. Every criterion the procedure declared was actually judged. A report that
   silently drops a criterion's result is a report that answered a different,
   easier question than the one it claims to.

This module does not, and must not, compute a verdict. See
``harness.runner``'s module docstring for why that separation is load-bearing.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

SCHEMA_VERSION = "1.0"
"""Bumped whenever a field is added, removed, or narrowed. Old reports must
still parse -- widen compatibility in the model, never edit an old report."""


class SchemaError(ValueError):
    """A payload does not satisfy the report schema. It is not a report."""


class ProcedureRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: str
    title: str
    doc_path: str
    criteria_digest: str


class CriterionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    statement: str
    metric: str
    op: Literal["<", "<=", ">", ">=", "==", "!="]
    threshold: float | int | bool
    unit: str = ""
    note: str = ""


class CriterionResultRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    criterion_id: str
    observed: float | int | bool | None
    verdict: Literal["pass", "fail", "error"]
    detail: str


class TimeBasisRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["realtime", "compressed"]
    nominal_duration_s: float
    observed_duration_s: float
    wall_clock_duration_s: float
    compression_ratio: float
    evidence_class: Literal["qualification", "engineering"]
    duration_shortfall_s: float

    @model_validator(mode="after")
    def _compressed_is_never_qualification(self) -> TimeBasisRecord:
        if self.mode == "compressed" and self.evidence_class == "qualification":
            raise ValueError(
                "time_basis.mode == 'compressed' with evidence_class == "
                "'qualification': a time-compressed run is engineering evidence, "
                "never qualification evidence, and this combination is refused "
                "rather than merely discouraged"
            )
        return self


class ProvenanceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    harness_git_sha: str
    harness_tree_clean: bool
    firmware_sha: str
    firmware_version: str
    firmware_kind: Literal["simulated", "hardware"]
    python_version: str
    platform: str
    host: str

    @model_validator(mode="after")
    def _provenance_is_not_empty(self) -> ProvenanceRecord:
        for name in ("harness_git_sha", "firmware_sha", "firmware_version", "python_version"):
            if not getattr(self, name):
                raise ValueError(
                    f"provenance.{name} is empty; a report without provenance is worthless"
                )
        return self


class DeviceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["simulated", "hardware"]
    model: str
    firmware_version: str
    hardware_serial: str | None


class SimRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: str
    profile_sha: str
    seed: int


class SeriesRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    unit: str
    t_s: list[float]
    values: list[float]


class EventRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    t_s: float
    kind: str
    detail: str


class SignatureRecord(BaseModel):
    """A tamper-evident content hash, not a cryptographic signature.

    See the "About the report signature" section of the README: this detects
    accidental or casual modification when checked against an independent
    record of the hash -- here, git history. It does not prove authorship.
    """

    model_config = ConfigDict(extra="forbid")
    algorithm: Literal["sha256"]
    content_hash: str


class Report(BaseModel):
    """A report: a validated, hashed run record.

    ``counters`` and ``extra`` are intentionally left loose (``dict[str,
    Any]``): they carry per-procedure raw observation (TP-006's per-dip
    outcomes, TP-002's reset list) whose shape varies by procedure and is not
    part of the cross-procedure contract this schema polices. Everything that
    every report must have in common -- provenance, the criteria/results
    binding, the evidence-class invariant, the signature -- is modelled
    strictly.
    """

    model_config = ConfigDict(extra="forbid")
    schema_version: str
    run_id: str
    generated_at: str
    procedure: ProcedureRef
    criteria: list[CriterionRecord]
    verdict: Literal["pass", "fail", "error"]
    results: list[CriterionResultRecord]
    metrics: dict[str, float | int | bool]
    counters: dict[str, Any]
    time_basis: TimeBasisRecord
    provenance: ProvenanceRecord
    device: DeviceRecord
    sim: SimRecord | None
    series: list[SeriesRecord]
    events: list[EventRecord]
    extra: dict[str, Any]
    signature: SignatureRecord

    @model_validator(mode="after")
    def _results_cover_every_declared_criterion(self) -> Report:
        declared = {c.id for c in self.criteria}
        judged = {r.criterion_id for r in self.results}
        if declared != judged:
            raise ValueError(
                "results do not match the declared criteria: "
                f"declared {sorted(declared)}, judged {sorted(judged)}"
            )
        return self


def content_hash(payload: dict[str, Any]) -> str:
    """SHA-256 over the report, excluding its own ``signature`` field.

    Canonicalised (sorted keys, no incidental whitespace) so the same report
    hashes the same way regardless of how it was serialised.
    """
    body = {k: v for k, v in payload.items() if k != "signature"}
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def validate(payload: dict[str, Any]) -> Report:
    """Parse and validate a report payload.

    Raises ``SchemaError`` -- never a bare pydantic ``ValidationError`` -- so
    callers only need to catch one thing to know "this is not a report."
    """
    try:
        return Report.model_validate(payload)
    except Exception as exc:  # pydantic.ValidationError, or a manual check above
        raise SchemaError(str(exc)) from exc
