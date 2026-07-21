"""Each fault signature perturbs the right channel, records onset<=failure,
and its label_mask matches the perturbation window.
"""

from __future__ import annotations

import numpy as np

from data import faults as flt

N_STEPS = 600
DT_S = 1.0
ONSET_IDX = 100


def _rng():
    return np.random.default_rng(0)


def test_thermal_runaway_perturbs_victim_cell_only():
    mods, event = flt.thermal_runaway_precursor(N_STEPS, DT_S, ONSET_IDX, 0.8, _rng(), victim_cell=2, event_id="e0")
    assert event.fault_type == flt.THERMAL_RUNAWAY
    assert event.onset_t_s <= event.failure_t_s
    heat = mods.cell_heat_add_w[2]
    assert np.all(heat[:ONSET_IDX] == 0.0)
    assert heat[ONSET_IDX + 1 :].max() > 0.0
    assert 2 in mods.cell_heat_add_w and len(mods.cell_heat_add_w) == 1
    assert event.label_mask[:ONSET_IDX].sum() == 0
    assert event.label_mask[ONSET_IDX] == True  # noqa: E712


def test_current_spike_is_brief_and_pack_level():
    mods, event = flt.current_spike(N_STEPS, DT_S, ONSET_IDX, 0.9, _rng(), event_id="e1")
    assert event.fault_type == flt.CURRENT_SPIKE
    assert event.victim == "pack"
    nonzero = np.flatnonzero(mods.pack_current_add_a)
    assert nonzero.size > 0
    # Brief: the spike should end well before the run does.
    assert nonzero.max() < N_STEPS - 100
    # Honest short lead time: failure_t is close to onset_t for this fault type.
    assert event.failure_t_s - event.onset_t_s < 30.0


def test_cell_divergence_ramps_rint_for_victim_only():
    mods, event = flt.cell_divergence(N_STEPS, DT_S, ONSET_IDX, 0.7, _rng(), victim_cell=1, event_id="e2")
    mult = mods.cell_rint_mult[1]
    assert np.allclose(mult[:ONSET_IDX], 1.0)
    assert mult[-1] > 1.0
    assert np.all(np.diff(mult[ONSET_IDX:]) >= -1e-12)  # monotonically non-decreasing ramp
    assert 1 in mods.cell_rint_mult and len(mods.cell_rint_mult) == 1


def test_cell_divergence_label_persists_to_end_of_run():
    # R_int never resets once the ramp completes -- a real degraded cell
    # doesn't heal itself mid-run -- so the label must cover onset through
    # the run's end, not just onset-to-failure (see data/faults.py comments).
    _mods, event = flt.cell_divergence(N_STEPS, DT_S, ONSET_IDX, 0.9, _rng(), victim_cell=0, event_id="e5")
    assert event.label_mask[N_STEPS - 1]
    assert event.label_mask[int(event.failure_t_s / DT_S) :].all()
    assert not event.label_mask[:ONSET_IDX].any()


def test_string_dropout_collapses_victim_string_health():
    mods, event = flt.array_string_dropout(N_STEPS, DT_S, ONSET_IDX, 0.9, _rng(), victim_string=0, event_id="e3")
    mult = mods.string_health_mult[0]
    assert np.allclose(mult[:ONSET_IDX], 1.0)
    assert mult[-1] < 1.0
    assert event.onset_t_s <= event.failure_t_s


def test_label_mask_matches_onset_failure_window():
    _mods, event = flt.current_spike(N_STEPS, DT_S, ONSET_IDX, 0.5, _rng(), event_id="e4")
    onset_idx = int(round(event.onset_t_s / DT_S))
    failure_idx = int(round(event.failure_t_s / DT_S))
    assert event.label_mask[onset_idx : failure_idx + 1].all()
    assert not event.label_mask[: max(onset_idx, 0)].any()
