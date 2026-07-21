"""The runner, end to end, on every procedure.

Fast because every run here is time-compressed against the simulator. That is
the point of --fast: the full six-procedure campaign, including a 24 hour soak,
runs in the time it takes to read this docstring.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from harness.capabilities import CapabilityError, RxFrame
from harness.lock import known_digests
from harness.procedures import all_procedures, get
from harness.procedures.base import Procedure
from harness.runner import build_parser, main, preflight, run

FAST_DURATION = {
    "TP-001": 600.0,
    "TP-002": 86400.0,
    "TP-003": 15600.0,
    "TP-004": 480.0,
    "TP-005": 3600.0,
    "TP-006": 600.0,
}


def do_run(
    tmp_path: Path, procedure: str, profile: str = "nominal", seed: int = 0
) -> dict[str, Any]:
    args = build_parser().parse_args(
        [
            "--procedure", procedure,
            "--device", "sim",
            "--duration", str(FAST_DURATION[procedure]),
            "--fast",
            "--sim-profile", profile,
            "--seed", str(seed),
            "--out", str(tmp_path),
        ]
    )
    out_dir = run(args)
    record: dict[str, Any] = json.loads((out_dir / "run.json").read_text(encoding="utf-8"))
    return record


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_every_procedure_runs_and_judges_itself(tmp_path: Path, proc: type[Procedure]) -> None:
    record = do_run(tmp_path, proc.id)
    assert record["verdict"] in {"pass", "fail"}
    assert len(record["results"]) == len(proc.criteria)
    assert {r["criterion_id"] for r in record["results"]} == set(proc.criterion_ids())
    assert not any(r["verdict"] == "error" for r in record["results"]), (
        f"{proc.id} failed to derive a metric its own criteria name: "
        f"{[r for r in record['results'] if r['verdict'] == 'error']}"
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_nominal_profile_passes_every_procedure(tmp_path: Path, proc: type[Procedure]) -> None:
    """The healthy board passes the whole campaign.

    If the nominal profile failed something, every committed pass would look
    cherry-picked -- and a reviewer would be right to think so.
    """
    record = do_run(tmp_path, proc.id)
    assert record["verdict"] == "pass", (
        f"{proc.id} failed on the nominal profile: "
        f"{[r['detail'] for r in record['results'] if r['verdict'] != 'pass']}"
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_run_record_carries_the_digest_it_was_judged_against(
    tmp_path: Path, proc: type[Procedure]
) -> None:
    """The binding that makes 'the bar did not move' checkable."""
    record = do_run(tmp_path, proc.id)
    assert record["procedure"]["criteria_digest"] == proc.criteria_digest()
    assert record["procedure"]["criteria_digest"] in known_digests()


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_run_record_carries_provenance(tmp_path: Path, proc: type[Procedure]) -> None:
    """Invariant #2: a report without provenance is worthless."""
    record = do_run(tmp_path, proc.id)
    p = record["provenance"]
    for field in ("harness_git_sha", "firmware_sha", "firmware_kind", "python_version"):
        assert p[field], f"{proc.id}: provenance.{field} is empty"
    assert p["firmware_kind"] == "simulated"
    assert record["sim"]["seed"] == 0
    assert record["sim"]["profile_sha"].startswith("sha256:")
    assert record["generated_at"]


# --- the failures the campaign rests on ----------------------------------


def test_tp006_fails_on_marginal_supply(tmp_path: Path) -> None:
    """The committed failure, reproduced.

    C1 passes and C2 fails, which is the whole point: the device recovers
    perfectly every time, into the wrong state.
    """
    record = do_run(tmp_path, "TP-006", profile="marginal-supply", seed=0x2F1A)
    assert record["verdict"] == "fail"

    by_id = {r["criterion_id"]: r for r in record["results"]}
    assert by_id["TP-006-C1"]["verdict"] == "pass", "the device recovered from every dip"
    assert by_id["TP-006-C3"]["verdict"] == "pass", "no dip left it unresponsive"
    assert by_id["TP-006-C2"]["verdict"] == "fail", "and its config did not survive"
    assert by_id["TP-006-C4"]["verdict"] == "fail", "so it came up on the wrong channel"

    assert record["extra"]["tear_events"] == 1
    assert record["extra"]["first_corruption_dip"] > 0


def test_tp006_passes_on_fw_121_against_the_same_bar(tmp_path: Path) -> None:
    """The loop closing. Same rail, same seed, same criteria digest -- new firmware."""
    fail = do_run(tmp_path, "TP-006", profile="marginal-supply", seed=0x2F1A)
    fixed = do_run(tmp_path, "TP-006", profile="fw-1.2.1", seed=0x2F1A)

    assert fail["verdict"] == "fail"
    assert fixed["verdict"] == "pass"
    assert fixed["extra"]["config_corruptions"] == 0
    assert (
        fail["procedure"]["criteria_digest"] == fixed["procedure"]["criteria_digest"]
    ), "the bar must be identical across the failure and the retest, or the retest proves nothing"


def test_tp002_fails_on_hot_box_while_uptime_still_passes(tmp_path: Path) -> None:
    """Why C2 exists separately from C1.

    The board clears the >99% uptime bar comfortably and is still unfit: it is
    resetting itself. A campaign that reported only uptime would have shipped it.
    """
    record = do_run(tmp_path, "TP-002", profile="hot-box")
    assert record["verdict"] == "fail"

    by_id = {r["criterion_id"]: r for r in record["results"]}
    assert by_id["TP-002-C1"]["verdict"] == "pass"
    assert record["metrics"]["uptime_pct"] > 99.9
    assert by_id["TP-002-C2"]["verdict"] == "fail"
    assert record["metrics"]["unplanned_resets"] > 0


def test_tp005_localises_the_watchdog_fault(tmp_path: Path) -> None:
    """One procedure's failure explained by another procedure's data.

    TP-002 sees a handful of resets across 24 hours at ~41 C. TP-005 sees more
    than that in a single hour at 55 C ambient. The hazard is temperature, and
    the thermal procedure is where you can see it.
    """
    soak = do_run(tmp_path, "TP-002", profile="hot-box")
    thermal = do_run(tmp_path, "TP-005", profile="hot-box")

    soak_rate = soak["metrics"]["unplanned_resets"] / (soak["metrics"]["window_s"] / 3600)
    thermal_rate = thermal["metrics"]["unplanned_resets"] / (
        thermal["counters"]["uptime"]["window_s"] / 3600
    )
    assert thermal_rate > soak_rate * 5, (
        f"the thermal aggravation should be unmistakable: "
        f"{soak_rate:.3f}/h at room vs {thermal_rate:.3f}/h hot"
    )
    assert thermal["metrics"]["thermal_shutdowns"] == 0, "it never shuts down; it hangs"


def test_tp003_measures_a_cliff_not_a_slope(tmp_path: Path) -> None:
    """Margin alone does not tell a race engineer what happens past it."""
    record = do_run(tmp_path, "TP-003")
    assert record["verdict"] == "pass"
    assert record["metrics"]["link_margin_db"] >= 6.0
    assert record["metrics"]["knee_width_db"] < 8.0, (
        "the 1%->50% knee should be narrow enough to report as a cliff"
    )


# --- honesty guards -------------------------------------------------------


def test_fast_against_real_hardware_is_refused() -> None:
    args = build_parser().parse_args(
        ["--procedure", "TP-002", "--device", "serial", "--port", "/dev/null",
         "--duration", "86400", "--fast"]
    )
    with pytest.raises(SystemExit, match="cannot compress real hardware"):
        run(args)


def test_preflight_refuses_a_device_that_cannot_do_the_procedure() -> None:
    """TP-003 needs an attenuator. Refuse before the run, not during it."""

    class NoAttenuator:
        def send(self, seq: int, payload_len: int = 64) -> None: ...
        def poll(self, max_frames: int = 256) -> list[RxFrame]:
            return []
        def set_radio_state(self, state: object) -> None: ...
        def get_radio_state(self) -> object:
            return None

    with pytest.raises(CapabilityError, match="AttenuatorControl"):
        preflight(get("TP-003"), NoAttenuator())  # type: ignore[arg-type]


def test_unknown_procedure_lists_the_known_ones() -> None:
    with pytest.raises(KeyError, match="TP-001"):
        get("TP-999")


def test_main_exit_code_reflects_the_verdict(tmp_path: Path) -> None:
    """A failing run must exit non-zero, or CI will cheerfully ignore it."""
    ok = main(
        ["--procedure", "TP-001", "--device", "sim", "--duration", "600",
         "--fast", "--out", str(tmp_path)]
    )
    assert ok == 0

    bad = main(
        ["--procedure", "TP-006", "--device", "sim", "--duration", "600", "--fast",
         "--sim-profile", "marginal-supply", "--seed", "0x2f1a", "--out", str(tmp_path)]
    )
    assert bad == 1


# --- determinism ----------------------------------------------------------


def test_a_run_is_reproducible_from_its_seed_and_profile(tmp_path: Path) -> None:
    """What makes a committed failure checkable rather than a story."""
    a = do_run(tmp_path, "TP-001", seed=0x2F1A)
    b = do_run(tmp_path, "TP-001", seed=0x2F1A)
    assert a["metrics"] == b["metrics"]
    assert a["counters"] == b["counters"]
