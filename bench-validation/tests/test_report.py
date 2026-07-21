"""The report module: schema, content hash, and rendering.

None of this re-derives a verdict. It checks that a report faithfully carries
the run's verdict forward, that the schema actually refuses what it claims to
refuse, and that the content hash is a real tamper check rather than a field
nobody validates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from harness.runner import build_parser, run
from report.render import build_report, render, verify
from report.schema import SchemaError, content_hash, validate


def do_run(tmp_path: Path, procedure: str = "TP-001", profile: str = "nominal") -> dict[str, Any]:
    args = build_parser().parse_args(
        [
            "--procedure", procedure,
            "--device", "sim",
            "--duration", "600",
            "--fast",
            "--sim-profile", profile,
            "--out", str(tmp_path / "runs"),
        ]
    )
    out_dir = run(args)
    record: dict[str, Any] = json.loads((out_dir / "run.json").read_text(encoding="utf-8"))
    return record


def test_a_real_run_becomes_a_valid_report(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    payload = build_report(record)
    report = validate(payload)  # raises SchemaError if this run record isn't a report
    assert report.verdict == record["verdict"], (
        "the report must carry the run's verdict, not recompute it"
    )


def test_compressed_run_cannot_be_labelled_qualification(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    payload = build_report(record)
    assert payload["time_basis"]["mode"] == "compressed", (
        "the run under test must actually be compressed"
    )
    payload["time_basis"]["evidence_class"] = "qualification"
    with pytest.raises(SchemaError, match="qualification"):
        validate(payload)


def test_a_report_missing_a_criterion_result_is_rejected(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    payload = build_report(record)
    payload["results"] = payload["results"][:-1]
    with pytest.raises(SchemaError, match="results do not match"):
        validate(payload)


def test_empty_provenance_is_rejected(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    payload = build_report(record)
    payload["provenance"]["firmware_sha"] = ""
    with pytest.raises(SchemaError, match="firmware_sha"):
        validate(payload)


def test_render_writes_json_markdown_and_a_plot(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    run_dir = tmp_path / "runs" / record["run_id"]
    out_dir = tmp_path / "reports"

    md_path = render(run_dir, out_dir)

    json_path = out_dir / f"{record['run_id']}.json"
    assert json_path.exists()
    assert md_path.exists()
    assert any(out_dir.glob(f"{record['run_id']}-*.png")), (
        "TP-001 records a series; a plot must exist"
    )

    text = md_path.read_text(encoding="utf-8")
    assert record["verdict"].upper() in text
    assert "time-compressed" in text.lower()


def test_verify_accepts_an_untouched_report(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    run_dir = tmp_path / "runs" / record["run_id"]
    out_dir = tmp_path / "reports"
    render(run_dir, out_dir)

    json_path = out_dir / f"{record['run_id']}.json"
    assert verify(json_path) is True


def test_verify_catches_a_tampered_report(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    run_dir = tmp_path / "runs" / record["run_id"]
    out_dir = tmp_path / "reports"
    render(run_dir, out_dir)

    json_path = out_dir / f"{record['run_id']}.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    payload["verdict"] = "pass" if payload["verdict"] == "fail" else "fail"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    assert verify(json_path) is False


def test_content_hash_is_stable_across_key_order(tmp_path: Path) -> None:
    record = do_run(tmp_path)
    payload = build_report(record)
    reordered = dict(reversed(list(payload.items())))
    assert content_hash(payload) == content_hash(reordered)


def test_tp006_failure_and_its_fix_share_a_criteria_digest(tmp_path: Path) -> None:
    """The pair the committed campaign rests on: same bar, opposite outcome."""
    args_fail = build_parser().parse_args(
        [
            "--procedure", "TP-006",
            "--device", "sim",
            "--duration", "600",
            "--fast",
            "--sim-profile", "marginal-supply",
            "--seed", "0x2f1a",
            "--out", str(tmp_path / "runs"),
        ]
    )
    args_fixed = build_parser().parse_args(
        [
            "--procedure", "TP-006",
            "--device", "sim",
            "--duration", "600",
            "--fast",
            "--sim-profile", "fw-1.2.1",
            "--seed", "0x2f1a",
            "--out", str(tmp_path / "runs"),
        ]
    )
    fail = json.loads((run(args_fail) / "run.json").read_text(encoding="utf-8"))
    fixed = json.loads((run(args_fixed) / "run.json").read_text(encoding="utf-8"))

    assert fail["verdict"] == "fail"
    assert fixed["verdict"] == "pass"
    assert fail["procedure"]["criteria_digest"] == fixed["procedure"]["criteria_digest"]

    fail_report = validate(build_report(fail))
    fixed_report = validate(build_report(fixed))
    assert fail_report.verdict == "fail"
    assert fixed_report.verdict == "pass"
