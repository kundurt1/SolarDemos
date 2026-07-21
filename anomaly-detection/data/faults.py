"""Injectable fault signatures for synthetic telemetry.

Each fault is a function of the run's timeline that returns:
  1. a `FaultModifiers` bundle of *additive/multiplicative* perturbations to the
     underlying physical parameters (pack current, per-cell heat, per-cell
     internal resistance, per-string health) that `data.generator` applies
     inside its single causal forward-integration loop, and
  2. a `FaultEvent` describing what happened and when, including the row-level
     `label_mask` used for supervised evaluation.

Faults perturb *parameters*, not post-hoc signal values, so the resulting
temperature/voltage/current traces stay physically consistent (e.g. a
current-spike fault also shows up in that cell's temperature response,
because temperature is integrated from current downstream of fault
injection).

Onset is the first moment the underlying degradation begins; failure_t is the
labeled "this has become a real problem" moment. For slow precursors
(thermal runaway, cell divergence) these are tens of minutes apart. For the
current spike, the fault *is* the failure -- there is no meaningful
precursor, so onset ~= failure and the honest lead time is small.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

FaultType = str

THERMAL_RUNAWAY: FaultType = "thermal_runaway"
CURRENT_SPIKE: FaultType = "current_spike"
CELL_DIVERGENCE: FaultType = "cell_divergence"
STRING_DROPOUT: FaultType = "string_dropout"

ALL_FAULT_TYPES: tuple[FaultType, ...] = (
    THERMAL_RUNAWAY,
    CURRENT_SPIKE,
    CELL_DIVERGENCE,
    STRING_DROPOUT,
)


@dataclass
class FaultModifiers:
    """Time-varying additive/multiplicative perturbations, one entry per step.

    All arrays are length `n_steps`. Multiplicative fields default to 1.0
    (no-op); additive fields default to 0.0 (no-op).
    """

    n_steps: int
    # Sentinel empty array as the default (rather than None) so the field stays
    # non-Optional; __post_init__ replaces it with a correctly-sized zero array.
    pack_current_add_a: np.ndarray = field(default_factory=lambda: np.zeros(0))
    cell_heat_add_w: dict[int, np.ndarray] = field(default_factory=dict)
    cell_rint_mult: dict[int, np.ndarray] = field(default_factory=dict)
    string_health_mult: dict[int, np.ndarray] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.pack_current_add_a.shape[0] != self.n_steps:
            self.pack_current_add_a = np.zeros(self.n_steps)


@dataclass
class FaultEvent:
    """Ground-truth metadata for one injected fault."""

    event_id: str
    fault_type: FaultType
    victim: str  # e.g. "cell_07", "string_02", "pack"
    onset_t_s: float
    failure_t_s: float
    severity: float
    label_mask: np.ndarray  # bool, length n_steps


def _label_mask(n_steps: int, onset_idx: int, failure_idx: int) -> np.ndarray:
    mask = np.zeros(n_steps, dtype=bool)
    lo = max(0, onset_idx)
    hi = min(n_steps, failure_idx + 1)
    mask[lo:hi] = True
    return mask


def _ramp(n_steps: int, onset_idx: int, ramp_steps: int) -> np.ndarray:
    """Linear 0->1 ramp starting at onset_idx, holding at 1 after ramp_steps."""
    t = np.arange(n_steps) - onset_idx
    frac = np.clip(t / max(ramp_steps, 1), 0.0, 1.0)
    frac[:onset_idx] = 0.0
    return frac


def thermal_runaway_precursor(
    n_steps: int,
    dt_s: float,
    onset_idx: int,
    severity: float,
    rng: np.random.Generator,
    victim_cell: int,
    event_id: str,
) -> tuple[FaultModifiers, FaultEvent]:
    """One cell's temperature drifts off the pack mean, slowly, over several
    minutes, via an extra self-heating term. Absolute temp stays "fine" for a
    long time -- it's the *drift* that's the tell.
    """
    ramp_minutes = rng.uniform(1.0, 2.5)
    ramp_steps = int(ramp_minutes * 60.0 / dt_s)
    heat_w = severity * rng.uniform(2.5, 6.0)

    frac = _ramp(n_steps, onset_idx, ramp_steps)
    heat_add = heat_w * frac

    failure_idx = min(n_steps - 1, onset_idx + ramp_steps)

    modifiers = FaultModifiers(
        n_steps=n_steps,
        cell_heat_add_w={victim_cell: heat_add},
    )
    event = FaultEvent(
        event_id=event_id,
        fault_type=THERMAL_RUNAWAY,
        victim=f"cell_{victim_cell:02d}",
        onset_t_s=onset_idx * dt_s,
        failure_t_s=failure_idx * dt_s,
        severity=severity,
        # `frac` saturates at 1.0 once the ramp completes and never resets --
        # the extra self-heating is permanent for the rest of the run, same
        # as a real degrading cell would stay degraded. The label reflects
        # that (onset through run end), even though `failure_t_s` (used for
        # lead time) stays at the ramp-completion point.
        label_mask=_label_mask(n_steps, onset_idx, n_steps - 1),
    )
    return modifiers, event


def current_spike(
    n_steps: int,
    dt_s: float,
    onset_idx: int,
    severity: float,
    rng: np.random.Generator,
    event_id: str,
) -> tuple[FaultModifiers, FaultEvent]:
    """Brief, high-magnitude pack-current excursion under load. This is the
    failure -- there's no useful precursor window, so lead time is honestly
    short.
    """
    spike_dur_s = rng.uniform(5.0, 25.0)
    spike_steps = max(1, int(spike_dur_s / dt_s))
    magnitude_a = severity * rng.uniform(35.0, 90.0)
    sign = rng.choice([-1.0, 1.0])  # over-discharge spike or regen/charge spike

    add = np.zeros(n_steps)
    lo = onset_idx
    hi = min(n_steps, onset_idx + spike_steps)
    # Smooth-ish pulse (half-sine) rather than a hard rectangle -- still brief.
    pulse_len = hi - lo
    if pulse_len > 0:
        add[lo:hi] = sign * magnitude_a * np.sin(np.linspace(0, np.pi, pulse_len))

    failure_idx = max(lo, hi - 1)
    modifiers = FaultModifiers(n_steps=n_steps, pack_current_add_a=add)
    event = FaultEvent(
        event_id=event_id,
        fault_type=CURRENT_SPIKE,
        victim="pack",
        onset_t_s=onset_idx * dt_s,
        failure_t_s=failure_idx * dt_s,
        severity=severity,
        label_mask=_label_mask(n_steps, onset_idx, failure_idx),
    )
    return modifiers, event


def cell_divergence(
    n_steps: int,
    dt_s: float,
    onset_idx: int,
    severity: float,
    rng: np.random.Generator,
    victim_cell: int,
    event_id: str,
) -> tuple[FaultModifiers, FaultEvent]:
    """One cell's internal resistance rises, so its voltage sags relative to
    siblings under the same pack current -- the classic degrading-cell tell.
    Rising R_int also dissipates more heat in that cell, which couples
    naturally into the thermal channel too.
    """
    ramp_minutes = rng.uniform(0.75, 1.75)
    ramp_steps = int(ramp_minutes * 60.0 / dt_s)
    rint_increase = severity * rng.uniform(1.5, 4.0)  # multiplicative increase

    frac = _ramp(n_steps, onset_idx, ramp_steps)
    mult = 1.0 + rint_increase * frac

    failure_idx = min(n_steps - 1, onset_idx + ramp_steps)
    modifiers = FaultModifiers(
        n_steps=n_steps,
        cell_rint_mult={victim_cell: mult},
    )
    event = FaultEvent(
        event_id=event_id,
        fault_type=CELL_DIVERGENCE,
        victim=f"cell_{victim_cell:02d}",
        onset_t_s=onset_idx * dt_s,
        failure_t_s=failure_idx * dt_s,
        severity=severity,
        # As in thermal_runaway_precursor: R_int stays elevated for the rest
        # of the run once the ramp completes, so the label does too.
        label_mask=_label_mask(n_steps, onset_idx, n_steps - 1),
    )
    return modifiers, event


def array_string_dropout(
    n_steps: int,
    dt_s: float,
    onset_idx: int,
    severity: float,
    rng: np.random.Generator,
    victim_string: int,
    event_id: str,
) -> tuple[FaultModifiers, FaultEvent]:
    """One MPPT string's current collapses while irradiance (inferred from
    sibling strings) stays constant -- a connector or bypass-diode failure.
    """
    collapse_s = rng.uniform(15.0, 75.0)
    collapse_steps = max(1, int(collapse_s / dt_s))
    floor = 1.0 - severity * rng.uniform(0.7, 0.95)  # residual health after dropout

    frac = _ramp(n_steps, onset_idx, collapse_steps)
    mult = 1.0 - (1.0 - floor) * frac

    failure_idx = min(n_steps - 1, onset_idx + collapse_steps)
    modifiers = FaultModifiers(
        n_steps=n_steps,
        string_health_mult={victim_string: mult},
    )
    event = FaultEvent(
        event_id=event_id,
        fault_type=STRING_DROPOUT,
        victim=f"string_{victim_string:02d}",
        onset_t_s=onset_idx * dt_s,
        failure_t_s=failure_idx * dt_s,
        severity=severity,
        # As above: a dropped string doesn't reconnect itself, so its health
        # stays at `floor` (and the label stays positive) for the rest of the run.
        label_mask=_label_mask(n_steps, onset_idx, n_steps - 1),
    )
    return modifiers, event


def merge_modifiers(mods: list[FaultModifiers], n_steps: int) -> FaultModifiers:
    """Combine multiple faults' modifiers into one (a run has at most one
    fault in this generator, but the merge lets tests compose faults freely).
    """
    merged = FaultModifiers(n_steps=n_steps)
    for m in mods:
        merged.pack_current_add_a = merged.pack_current_add_a + m.pack_current_add_a
        for k, v in m.cell_heat_add_w.items():
            merged.cell_heat_add_w[k] = merged.cell_heat_add_w.get(k, 0.0) + v
        for k, v in m.cell_rint_mult.items():
            merged.cell_rint_mult[k] = merged.cell_rint_mult.get(k, 1.0) * v
        for k, v in m.string_health_mult.items():
            merged.string_health_mult[k] = merged.string_health_mult.get(k, 1.0) * v
    return merged
