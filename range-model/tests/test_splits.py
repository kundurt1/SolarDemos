"""Split-by-run invariant: no run id may appear in more than one of
train/calibration/test (CLAUDE.md invariant #1).
"""

from __future__ import annotations

from common.splits import split_run_ids


def test_split_is_disjoint_and_covers_all_runs() -> None:
    run_ids = [f"run_{i:03d}" for i in range(23)]
    train, cal, test = split_run_ids(run_ids, train_frac=0.6, cal_frac=0.2, seed=1234)

    assert set(train) & set(cal) == set()
    assert set(train) & set(test) == set()
    assert set(cal) & set(test) == set()
    assert set(train) | set(cal) | set(test) == set(run_ids)


def test_split_is_deterministic() -> None:
    run_ids = [f"run_{i:03d}" for i in range(23)]
    assert split_run_ids(run_ids, seed=1234) == split_run_ids(run_ids, seed=1234)


def test_split_uses_whole_runs_not_rows(synthetic_runs) -> None:  # type: ignore[no-untyped-def]
    run_ids = list(synthetic_runs.keys())
    train, cal, test = split_run_ids(run_ids)
    for rid in run_ids:
        assert sum(rid in group for group in (train, cal, test)) == 1
