"""Run-level train/calibration/test split, shared by physics/fit.py, models/train.py,
and eval/report.py so every stage of the pipeline agrees on the same partition.

CLAUDE.md invariant #1: split by run, never by row — rows from the same run
are temporally correlated (same driver, route, weather), so splitting by time
window within a run would leak information across the split.
"""

from __future__ import annotations

import numpy as np


def split_run_ids(
    run_ids: list[str], train_frac: float = 0.6, cal_frac: float = 0.2, seed: int = 1234
) -> tuple[list[str], list[str], list[str]]:
    """Partition run ids into (train, calibration, test), assigned whole-run."""
    ids = sorted(run_ids)
    rng = np.random.default_rng(seed)
    perm = rng.permutation(len(ids))
    n = len(ids)
    n_train = int(round(n * train_frac))
    n_cal = int(round(n * cal_frac))
    train_ids = [ids[i] for i in perm[:n_train]]
    cal_ids = [ids[i] for i in perm[n_train : n_train + n_cal]]
    test_ids = [ids[i] for i in perm[n_train + n_cal :]]
    return train_ids, cal_ids, test_ids
