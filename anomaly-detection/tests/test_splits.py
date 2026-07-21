"""Invariant: splits are by run, never by row."""

from __future__ import annotations

from data.config import GeneratorConfig
from data.generator import generate_dataset
from data.loaders import load_dataset, split_by_run


def _make_small_dataset(tmp_path, n_runs=12):
    cfg = GeneratorConfig(seed=0, n_runs=n_runs, dt_s=1.0, duration_min_s=60.0, duration_max_s=90.0)
    cfg.pack.n_cells = 4
    cfg.array.n_strings = 2
    generate_dataset(cfg, tmp_path)
    return load_dataset(tmp_path)


def test_split_by_run_has_no_overlap_and_covers_all_runs(tmp_path):
    dataset = _make_small_dataset(tmp_path)
    train, val, test = split_by_run(dataset, train_frac=0.6, val_frac=0.2, seed=0)

    assert set(train) & set(val) == set()
    assert set(train) & set(test) == set()
    assert set(val) & set(test) == set()
    assert set(train) | set(val) | set(test) == set(dataset.run_ids)


def test_split_by_run_is_deterministic(tmp_path):
    dataset = _make_small_dataset(tmp_path)
    train1, val1, test1 = split_by_run(dataset, seed=3)
    train2, val2, test2 = split_by_run(dataset, seed=3)
    assert train1 == train2
    assert val1 == val2
    assert test1 == test2


def test_split_stratifies_fault_runs_across_splits(tmp_path):
    # With fault rates summing to 0.6 of the pool, a 12-run dataset should
    # produce at least one fault run in more than one split (not all fault
    # runs dumped into a single split).
    dataset = _make_small_dataset(tmp_path, n_runs=12)
    train, val, test = split_by_run(dataset, train_frac=0.6, val_frac=0.2, seed=0)
    fault_runs = {rid for rid in dataset.run_ids if len(dataset.events_for(rid)) > 0}
    splits_with_fault_runs = sum(
        bool(fault_runs & set(split)) for split in (train, val, test) if split
    )
    if len(fault_runs) >= 2:
        assert splits_with_fault_runs >= 2
