"""Load synthetic runs and split by *run*, never by row.

Splitting by row would let a rolling window straddle train/test and leak
future context into the test set -- the single easiest way to make this
repo's numbers fake. Every split here operates on run ids.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd


@dataclass
class Dataset:
    """All runs plus the manifest, keyed by run_id."""

    runs: dict[str, pd.DataFrame]
    manifest: dict[str, Any]

    @property
    def run_ids(self) -> list[str]:
        return sorted(self.runs.keys())

    def events_for(self, run_id: str) -> list[dict[str, Any]]:
        for r in self.manifest["runs"]:
            if r["run_id"] == run_id:
                return cast(list[dict[str, Any]], r["events"])
        return []

    def dt_s_for(self, run_id: str) -> float:
        for r in self.manifest["runs"]:
            if r["run_id"] == run_id:
                return float(r["dt_s"])
        raise KeyError(run_id)


def load_dataset(data_dir: str | Path) -> Dataset:
    data_dir = Path(data_dir)
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"No manifest.json in {data_dir}. "
            f"Run `python -m data.generator --out {data_dir}` first."
        )
    with open(manifest_path) as f:
        manifest = json.load(f)

    runs: dict[str, pd.DataFrame] = {}
    for run_meta in manifest["runs"]:
        run_id = run_meta["run_id"]
        path = data_dir / f"{run_id}.parquet"
        runs[run_id] = pd.read_parquet(path)

    return Dataset(runs=runs, manifest=manifest)


def _run_group(dataset: Dataset, run_id: str) -> str:
    """The fault type a run's (single) event belongs to, or "nominal"."""
    events = dataset.events_for(run_id)
    return str(events[0]["fault_type"]) if events else "nominal"


def _cut(
    ids: list[str], train_frac: float, val_frac: float
) -> tuple[list[str], list[str], list[str]]:
    """Proportional train/val/test cut that stays sane for tiny groups.

    With only ~2 runs guaranteed per fault type, naive `round(n * frac)`
    cutting can starve a whole split of a whole fault type (e.g. n=3 at
    60/20/20 rounds to train=2, val=1, test=0). This guarantees every
    non-empty group gives the test split at least one run (prioritized,
    since per-event test-set metrics are this repo's headline numbers), then
    fills train and val with what's left.
    """
    n = len(ids)
    if n == 0:
        return [], [], []
    if n == 1:
        return [], [], list(ids)
    if n == 2:
        return [ids[0]], [], [ids[1]]

    n_train = max(1, int(round(n * train_frac)))
    n_val = max(1, int(round(n * val_frac))) if n - n_train >= 2 else max(0, n - n_train - 1)
    if n - n_train - n_val < 1:
        if n_train >= n_val:
            n_train -= 1
        else:
            n_val -= 1
    return ids[:n_train], ids[n_train : n_train + n_val], ids[n_train + n_val :]


def split_by_run(
    dataset: Dataset,
    train_frac: float = 0.6,
    val_frac: float = 0.2,
    seed: int = 0,
) -> tuple[list[str], list[str], list[str]]:
    """Shuffle run ids deterministically and cut into train/val/test.

    Stratified by fault type (thermal_runaway/current_spike/cell_divergence/
    string_dropout/nominal) rather than just "has a fault or not": with only
    a couple of runs guaranteed per fault type, a binary fault/nominal split
    can still dump every run of one fault type into a single split, silently
    erasing that fault type from `eval.report`'s per-type test-set numbers.
    """
    run_ids = dataset.run_ids
    groups: dict[str, list[str]] = {}
    for rid in run_ids:
        groups.setdefault(_run_group(dataset, rid), []).append(rid)

    rng = np.random.default_rng(seed)
    train, val, test = [], [], []
    for group_ids in groups.values():
        group_ids = sorted(group_ids)
        rng.shuffle(group_ids)
        g_train, g_val, g_test = _cut(group_ids, train_frac, val_frac)
        train.extend(g_train)
        val.extend(g_val)
        test.extend(g_test)

    train, val, test = sorted(train), sorted(val), sorted(test)
    overlap = (set(train) & set(val)) | (set(train) & set(test)) | (set(val) & set(test))
    assert not overlap, f"run split overlap: {overlap}"

    return train, val, test
