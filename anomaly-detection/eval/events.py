"""Per-event detection and lead time.

Row-level metrics can't answer the question a race engineer actually asks:
"for this specific degrading cell, did we catch it, and how much warning did
we get?" This module groups labeled rows back into the discrete fault events
that `data.faults` generated and answers exactly that, per event.

Lead time is defined as `failure_t_s - first_alert_t_s`: positive means the
model alerted before the fault became a real problem (good); a small or
negative lead time is reported honestly, not hidden -- e.g. a current spike
*is* the failure, so a near-zero lead time there is a correct finding about
that fault type, not a bug.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class EventResult:
    event_id: str
    fault_type: str
    run_id: str
    onset_t_s: float
    failure_t_s: float
    detected: bool
    first_alert_t_s: float | None
    lead_time_s: float | None


def evaluate_events(
    df: pd.DataFrame,
    scores: np.ndarray,
    threshold: float,
    manifest_runs: list[dict],
) -> list[EventResult]:
    """`df` is a split's feature frame (needs run_id, t_s, event_id columns);
    `scores` are that same model's row scores, aligned positionally to `df`.
    `manifest_runs` is `dataset.manifest["runs"]`, used to look up each
    event's onset/failure time and fault type regardless of whether the
    event's rows survived into this particular split's frame.
    """
    scored = df[["run_id", "t_s"]].copy()
    scored["score"] = np.asarray(scores)

    event_meta: dict[str, dict] = {}
    for run_meta in manifest_runs:
        for ev in run_meta["events"]:
            event_meta[ev["event_id"]] = {**ev, "run_id": run_meta["run_id"]}

    results: list[EventResult] = []
    for event_id, meta in event_meta.items():
        run_id = meta["run_id"]
        run_rows = scored.loc[scored["run_id"] == run_id]
        if run_rows.empty:
            continue  # this event's run isn't in the split being evaluated
        onset = float(meta["onset_t_s"])
        failure = float(meta["failure_t_s"])
        window = run_rows.loc[run_rows["t_s"] >= onset].sort_values("t_s")
        alerts = window.loc[window["score"] >= threshold]
        if alerts.empty:
            results.append(
                EventResult(event_id, meta["fault_type"], run_id, onset, failure, False, None, None)
            )
        else:
            first_alert_t = float(alerts["t_s"].iloc[0])
            results.append(
                EventResult(
                    event_id,
                    meta["fault_type"],
                    run_id,
                    onset,
                    failure,
                    True,
                    first_alert_t,
                    failure - first_alert_t,
                )
            )
    return results


def detection_rate(results: list[EventResult]) -> float:
    if not results:
        return float("nan")
    return sum(r.detected for r in results) / len(results)


def detection_rate_by_fault_type(results: list[EventResult]) -> dict[str, float]:
    fault_types = sorted({r.fault_type for r in results})
    out = {}
    for ft in fault_types:
        subset = [r for r in results if r.fault_type == ft]
        out[ft] = detection_rate(subset)
    return out


def lead_times_s(results: list[EventResult]) -> np.ndarray:
    return np.array([r.lead_time_s for r in results if r.detected])


def median_lead_time_s(results: list[EventResult]) -> float:
    times = lead_times_s(results)
    if len(times) == 0:
        return float("nan")
    return float(np.median(times))


def _alert_episodes(
    t_s: np.ndarray, alert: np.ndarray, merge_gap_s: float
) -> list[tuple[float, float]]:
    """Collapse a boolean alert series into contiguous episodes, merging gaps
    shorter than `merge_gap_s` -- a race engineer experiences one persistent
    alarm as *one* false alarm, not one per row.
    """
    episodes: list[tuple[float, float]] = []
    start: float | None = None
    last_t: float | None = None
    for t, a in zip(t_s, alert, strict=True):
        if a:
            if start is None:
                start = t
            last_t = t
        elif start is not None and last_t is not None and (t - last_t) > merge_gap_s:
            episodes.append((start, last_t))
            start = None
    if start is not None and last_t is not None:
        episodes.append((start, last_t))
    return episodes


def false_alarms_per_hour(
    df: pd.DataFrame,
    scores: np.ndarray,
    threshold: float,
    merge_gap_s: float = 30.0,
) -> float:
    """Operational false-alarm rate: alert *episodes* (not rows) whose entire
    span never overlaps a labeled window, per nominal-hour of telemetry.
    `df` needs run_id, t_s, label columns; `scores` aligned positionally.
    """
    scored = df[["run_id", "t_s", "label"]].copy()
    scored["score"] = np.asarray(scores)

    n_false_episodes = 0
    nominal_seconds = 0.0
    for _run_id, g in scored.groupby("run_id", sort=False):
        g = g.sort_values("t_s")
        t_s = g["t_s"].to_numpy()
        alert = (g["score"].to_numpy() >= threshold)
        label = g["label"].to_numpy()
        for ep_start, ep_end in _alert_episodes(t_s, alert, merge_gap_s):
            overlaps_true = label[(t_s >= ep_start) & (t_s <= ep_end)].any()
            if not overlaps_true:
                n_false_episodes += 1
        if len(t_s) > 1:
            nominal_seconds += float(np.sum(~label)) * float(np.median(np.diff(t_s)))

    nominal_hours = nominal_seconds / 3600.0
    if nominal_hours <= 0:
        return float("nan")
    return n_false_episodes / nominal_hours
