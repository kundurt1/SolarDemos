"""Physics-informed synthetic telemetry generator.

Simulates one solar-race-car run at a time: a driving profile drives pack
power demand -> pack current -> per-cell temperature (with thermal lag and
mass) and per-cell voltage (OCV(SOC) - I*R_int), while a separate MPPT/array
model produces per-string current from a shared irradiance signal. Faults
(`data.faults`) are injected as perturbations to the underlying physical
parameters *inside* this same forward loop, so their downstream signatures
(e.g. a current spike's thermal footprint) fall out of the physics rather
than being pasted onto the output.

Real MSU Solar Car telemetry is not published here -- this generator produces
synthetic data only, used to make the whole pipeline runnable end-to-end.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from data import faults as flt
from data.config import GeneratorConfig


@dataclass
class RunResult:
    run_id: str
    df: pd.DataFrame
    events: list[flt.FaultEvent]
    dt_s: float


def _ou_process(
    n_steps: int, rng: np.random.Generator, phi: float, sigma: float, lo: float, hi: float
) -> np.ndarray:
    """Smooth mean-reverting-ish noise, clipped to [lo, hi]. Used for
    acceleration and ambient-temperature drift so both look continuous rather
    than i.i.d.-noisy.
    """
    x = np.zeros(n_steps)
    for i in range(1, n_steps):
        x[i] = np.clip(phi * x[i - 1] + rng.normal(0.0, sigma), lo, hi)
    return x


def _driving_profile(
    n_steps: int, dt_s: float, cfg: GeneratorConfig, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    """Smooth accel signal -> speed via reflected integration at [0, v_max].

    Produces plausible accelerate/cruise/brake(+regen)/idle behavior without
    hand-authored segment logic: a mean-reverting acceleration process
    naturally spends time near zero (cruise) and swings into positive
    (accelerate) and negative (brake/regen) territory.
    """
    v_cfg = cfg.vehicle
    a_raw = _ou_process(
        n_steps,
        rng,
        phi=0.985,
        sigma=0.06,
        lo=-v_cfg.a_brake_mps2,
        hi=v_cfg.a_accel_mps2,
    )
    speed = np.zeros(n_steps)
    accel = np.zeros(n_steps)
    for i in range(1, n_steps):
        a = a_raw[i]
        v_next = speed[i - 1] + a * dt_s
        if v_next <= 0.0:
            v_next = 0.0
            a = (v_next - speed[i - 1]) / dt_s
        elif v_next >= v_cfg.v_max_mps:
            v_next = v_cfg.v_max_mps
            a = (v_next - speed[i - 1]) / dt_s
        speed[i] = v_next
        accel[i] = a
    return speed, accel


def _irradiance(
    n_steps: int, dt_s: float, cfg: GeneratorConfig, rng: np.random.Generator
) -> np.ndarray:
    amb = cfg.ambient
    base = cfg.array.irradiance_base_w_m2
    slow_drift = _ou_process(n_steps, rng, phi=0.995, sigma=3.0, lo=-60.0, hi=60.0)
    irr = base + slow_drift

    duration_s = n_steps * dt_s
    n_clouds = rng.poisson(amb.cloud_event_rate_per_hour * duration_s / 3600.0)
    t = np.arange(n_steps) * dt_s
    for _ in range(n_clouds):
        center = rng.uniform(0, duration_s)
        width = max(amb.cloud_duration_s * rng.uniform(0.6, 1.4), dt_s)
        dip = amb.cloud_dip_frac * rng.uniform(0.5, 1.0)
        irr = irr * (1.0 - dip * np.exp(-0.5 * ((t - center) / (width / 2.355)) ** 2))
    return np.clip(irr, 0.0, None)


def _ocv(soc: np.ndarray, v_min: float, v_max: float) -> np.ndarray:
    """Monotonic Li-ion-like open-circuit-voltage curve: steep near empty/full,
    flat plateau in the middle.
    """
    soc_c = np.clip(soc, 0.0, 1.0)
    shape = soc_c + 0.9 * np.sin(2 * np.pi * soc_c) / (2 * np.pi)
    return np.asarray(v_min + (v_max - v_min) * shape)


def simulate_run(
    run_id: str,
    cfg: GeneratorConfig,
    rng: np.random.Generator,
    fault_choice: flt.FaultType | None,
) -> RunResult:
    dt_s = cfg.dt_s
    duration_s = rng.uniform(cfg.duration_min_s, cfg.duration_max_s)
    n_steps = int(duration_s / dt_s)
    t = np.arange(n_steps) * dt_s

    pack = cfg.pack
    n_cells = pack.n_cells
    n_strings = cfg.array.n_strings

    # --- Environment ---
    amb_drift = _ou_process(n_steps, rng, phi=0.995, sigma=0.05, lo=-3.0, hi=3.0)
    ambient_c = (
        cfg.ambient.ambient_start_c + cfg.ambient.ambient_drift_c * (t / duration_s) + amb_drift
    )
    irradiance = _irradiance(n_steps, dt_s, cfg, rng)

    # --- Driving profile -> power demand ---
    speed, accel = _driving_profile(n_steps, dt_s, cfg, rng)
    v_cfg = cfg.vehicle
    rolling_resist = v_cfg.crr * v_cfg.mass_kg * v_cfg.gravity
    drag = 0.5 * v_cfg.air_density * v_cfg.cd_a * speed**2
    resist_force = rolling_resist + drag
    traction_force = v_cfg.mass_kg * accel + np.where(speed > 0.05, resist_force, 0.0)
    p_drive_w = traction_force * speed

    # --- Per-cell / per-string static parameters (small manufacturing spread) ---
    r_int = pack.r_int_ohm * (1.0 + rng.uniform(-pack.r_int_spread, pack.r_int_spread, n_cells))
    soc = np.full(n_cells, pack.initial_soc) + rng.uniform(
        -pack.initial_soc_spread, pack.initial_soc_spread, n_cells
    )
    string_eff = 1.0 + rng.uniform(
        -cfg.array.string_efficiency_spread, cfg.array.string_efficiency_spread, n_strings
    )

    # --- Fault injection setup ---
    event: flt.FaultEvent | None = None
    modifiers = flt.FaultModifiers(n_steps=n_steps)
    if fault_choice is not None:
        severity = rng.uniform(0.4, 1.0)
        persistent_effect_fault = fault_choice in (
            flt.THERMAL_RUNAWAY,
            flt.CELL_DIVERGENCE,
            flt.STRING_DROPOUT,
        )
        if persistent_effect_fault:
            # These three faults' underlying perturbation (elevated R_int,
            # extra self-heating, dropped string health) never resets once it
            # ramps up -- a real degraded cell or dead connector doesn't heal
            # itself mid-run -- so their label window runs from onset through
            # the end of the run (see data.faults). Placing onset near the
            # end keeps that labeled tail short, which also matches this
            # project's own framing: the fault is discovered and the cell
            # replaced during *scheduled maintenance*, i.e. shortly after a
            # run ends, not mid-run.
            runway_s = rng.uniform(60.0, 150.0)
            onset_idx = max(0, n_steps - int(runway_s / dt_s))
        else:
            onset_idx = int(rng.uniform(0.15, 0.55) * n_steps)
        event_id = f"{run_id}_evt0"
        if fault_choice == flt.THERMAL_RUNAWAY:
            victim_cell = int(rng.integers(0, n_cells))
            modifiers, event = flt.thermal_runaway_precursor(
                n_steps, dt_s, onset_idx, severity, rng, victim_cell, event_id
            )
        elif fault_choice == flt.CURRENT_SPIKE:
            modifiers, event = flt.current_spike(n_steps, dt_s, onset_idx, severity, rng, event_id)
        elif fault_choice == flt.CELL_DIVERGENCE:
            victim_cell = int(rng.integers(0, n_cells))
            modifiers, event = flt.cell_divergence(
                n_steps, dt_s, onset_idx, severity, rng, victim_cell, event_id
            )
        elif fault_choice == flt.STRING_DROPOUT:
            victim_string = int(rng.integers(0, n_strings))
            modifiers, event = flt.array_string_dropout(
                n_steps, dt_s, onset_idx, severity, rng, victim_string, event_id
            )
        else:
            raise ValueError(f"unknown fault type {fault_choice}")

    # --- Forward simulation (single causal pass) ---
    cell_temp = np.zeros((n_steps, n_cells))
    cell_voltage = np.zeros((n_steps, n_cells))
    soc_hist = np.zeros((n_steps, n_cells))
    pack_current = np.zeros(n_steps)
    string_current = np.zeros((n_steps, n_strings))

    cell_temp[0] = ambient_c[0] + rng.normal(0.0, 0.2, n_cells)
    pack_voltage_prev = float(np.sum(_ocv(soc, pack.v_min_cell, pack.v_max_cell)))
    # A real BMS current-limits well before the pack voltage collapses; without
    # this, a near-empty (or, in a small test pack, undersized-relative-to-load)
    # battery hits a divide-by-small-voltage feedback loop: low V -> huge I ->
    # faster depletion -> lower V -> ... -> numerical blowup. `base_current_limit`
    # caps normal driving current at a generous 8C; the current-spike fault is
    # allowed to exceed it (that's the point of the fault), but a wide absolute
    # safety clip still bounds it so a pathological config can't diverge.
    pack_voltage_floor = n_cells * pack.v_min_cell * 0.6
    base_current_limit = pack.capacity_ah * 8.0
    absolute_current_limit = base_current_limit * 3.0
    # A real BMS also cuts discharge current well before any cell's terminal
    # voltage collapses (undervoltage lockout). Without this, a pack that's
    # run down over a long stint can hit OCV(SOC->0) - I*R_int < 0 -- a
    # physically meaningless negative cell voltage -- because nothing here
    # otherwise stops current draw as SOC bottoms out. `undervoltage_floor_v`
    # sits a bit below the nominal v_min_cell, matching how a real cutoff has
    # some margin before the cell's actual minimum rated voltage.
    undervoltage_floor_v = pack.v_min_cell - 0.5

    for i in range(n_steps):
        r_int_t = r_int.copy()
        for cell_idx, mult in modifiers.cell_rint_mult.items():
            r_int_t[cell_idx] *= mult[i]

        ocv_prev = _ocv(soc, pack.v_min_cell, pack.v_max_cell)  # causal: last step's SOC

        v_for_current = max(pack_voltage_prev, pack_voltage_floor)
        raw_i = p_drive_w[i] / v_for_current
        i_pack = raw_i if raw_i >= 0 else v_cfg.regen_efficiency * raw_i
        i_pack = float(np.clip(i_pack, -base_current_limit, base_current_limit))

        if i_pack > 0:
            max_i_voltage = (np.min(ocv_prev) - undervoltage_floor_v) / max(np.max(r_int_t), 1e-6)
            i_pack = min(i_pack, max(float(max_i_voltage), 0.0))

        # The current-spike fault is allowed to exceed the BMS protection above
        # (that's the point of the fault); a wide absolute clip still bounds it
        # so a pathological config or severity can't diverge numerically.
        i_pack += modifiers.pack_current_add_a[i]
        i_pack = float(np.clip(i_pack, -absolute_current_limit, absolute_current_limit))
        pack_current[i] = i_pack

        if i > 0:
            soc = np.clip(soc - i_pack * dt_s / 3600.0 / pack.capacity_ah, -0.1, 1.1)
        soc_hist[i] = soc

        ocv = _ocv(soc, pack.v_min_cell, pack.v_max_cell)
        v_cell = ocv - i_pack * r_int_t
        cell_voltage[i] = v_cell
        pack_voltage_prev = float(np.sum(v_cell))

        if i > 0:
            heat_w = i_pack**2 * r_int_t * pack.heat_coeff
            extra_heat = np.zeros(n_cells)
            for cell_idx, add in modifiers.cell_heat_add_w.items():
                extra_heat[cell_idx] = add[i]
            cooling = (cell_temp[i - 1] - ambient_c[i]) / pack.tau_cooling_s
            dT = (heat_w + extra_heat) / pack.thermal_mass_j_per_k - cooling
            cell_temp[i] = cell_temp[i - 1] + dT * dt_s

        health = np.ones(n_strings)
        for str_idx, mult in modifiers.string_health_mult.items():
            health[str_idx] = mult[i]
        noise = rng.normal(0.0, 0.03, n_strings)
        string_current[i] = np.clip(
            cfg.array.isc_string_a
            * (irradiance[i] / cfg.array.irradiance_base_w_m2)
            * string_eff
            * health
            * (1.0 + noise),
            0.0,
            None,
        )

    # --- Assemble output frame ---
    data: dict[str, np.ndarray] = {
        "t_s": t,
        "speed_mps": speed,
        "accel_mps2": accel,
        "ambient_c": ambient_c,
        "irradiance_w_m2": irradiance,
        "pack_current_a": pack_current,
        "pack_voltage_v": cell_voltage.sum(axis=1),
    }
    for c in range(n_cells):
        data[f"cell_temp_{c:02d}"] = cell_temp[:, c]
        data[f"cell_voltage_{c:02d}"] = cell_voltage[:, c]
    for s in range(n_strings):
        data[f"mppt_current_{s:02d}"] = string_current[:, s]

    label = np.zeros(n_steps, dtype=bool)
    event_id_col = np.full(n_steps, "", dtype=object)
    events: list[flt.FaultEvent] = []
    if event is not None:
        label |= event.label_mask
        event_id_col[event.label_mask] = event.event_id
        events.append(event)
    data["label"] = label
    data["event_id"] = event_id_col

    df = pd.DataFrame(data)
    return RunResult(run_id=run_id, df=df, events=events, dt_s=dt_s)


def generate_dataset(cfg: GeneratorConfig, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    master_rng = np.random.default_rng(cfg.seed)

    # Assign each fault type to a fixed number of runs (not a per-run
    # probability): this guarantees every fault type is actually represented
    # in the dataset regardless of RNG luck, which matters because
    # `data.loaders.split_by_run` stratifies by fault type and needs every
    # type to have runs to draw from.
    counts = cfg.fault_counts
    fault_pool: list[flt.FaultType | None] = []
    fault_pool.extend([flt.THERMAL_RUNAWAY] * counts.thermal_runaway)
    fault_pool.extend([flt.CURRENT_SPIKE] * counts.current_spike)
    fault_pool.extend([flt.CELL_DIVERGENCE] * counts.cell_divergence)
    fault_pool.extend([flt.STRING_DROPOUT] * counts.string_dropout)
    if len(fault_pool) > cfg.n_runs:
        raise ValueError(
            f"fault_counts sum to {len(fault_pool)} but n_runs is only {cfg.n_runs}"
        )
    fault_pool.extend([None] * (cfg.n_runs - len(fault_pool)))
    master_rng.shuffle(fault_pool)  # deterministic given cfg.seed; assigns fault types to run slots

    manifest: dict[str, Any] = {"config": cfg.model_dump(), "runs": []}
    total_rows = 0
    total_pos = 0

    for run_idx in range(cfg.n_runs):
        run_id = f"run_{run_idx:03d}"
        run_seed = int(master_rng.integers(0, 2**31 - 1))
        run_rng = np.random.default_rng(run_seed)
        fault_choice = fault_pool[run_idx]

        result = simulate_run(run_id, cfg, run_rng, fault_choice)
        result.df.to_parquet(out_dir / f"{run_id}.parquet", index=False)

        total_rows += len(result.df)
        total_pos += int(result.df["label"].sum())

        manifest["runs"].append(
            {
                "run_id": run_id,
                "seed": run_seed,
                "n_steps": len(result.df),
                "dt_s": result.dt_s,
                "duration_s": len(result.df) * result.dt_s,
                "events": [
                    {
                        "event_id": e.event_id,
                        "fault_type": e.fault_type,
                        "victim": e.victim,
                        "onset_t_s": e.onset_t_s,
                        "failure_t_s": e.failure_t_s,
                        "severity": e.severity,
                    }
                    for e in result.events
                ],
            }
        )

    manifest["summary"] = {
        "total_rows": total_rows,
        "total_positive_rows": total_pos,
        "positive_rate": total_pos / total_rows if total_rows else 0.0,
    }
    with open(out_dir / "manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)

    pos_rate = manifest["summary"]["positive_rate"]
    print(f"Wrote {cfg.n_runs} runs to {out_dir}")
    print(f"Total rows: {total_rows}, positive rows: {total_pos} ({pos_rate:.4%})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=40, help="number of runs to generate")
    parser.add_argument("--out", type=str, default="data/synthetic/", help="output directory")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--config", type=str, default=None, help="optional YAML config path")
    args = parser.parse_args()

    if args.config:
        import yaml

        with open(args.config) as f:
            cfg = GeneratorConfig(**yaml.safe_load(f))
    else:
        cfg = GeneratorConfig(seed=args.seed, n_runs=args.runs)

    generate_dataset(cfg, Path(args.out))


if __name__ == "__main__":
    main()
