"""Physics forward integration — the ground-truth data generator.

This module doubles as both the "true" physics model and the synthetic
telemetry generator. It intentionally includes effects the fittable physics
baseline (physics/energy_model.py) cannot represent:

  - a speed/load-dependent motor efficiency map (`eta_motor_true`) vs. the
    baseline's single constant `eta_motor`;
  - I^2*R resistive pack loss that scales with the square of load current;
  - a pack thermal model feeding a temperature-dependent capacity de-rate,
    vs. the baseline's constant nameplate `E_pack`;
  - MPPT tracking loss (sim/solar.py) vs. the baseline's ideal-tracking
    assumption.

The gap between this module and physics/energy_model.py, run on the same
plan, is exactly the residual models/residual_gbm.py is trained to predict.

Energy bookkeeping: `p_pack_net_w` (net electrical power drawn from the pack,
positive = discharging) is recorded at every step, and SoC is updated as
`SoC -= p_pack_net_w * dt / E_pack(T_pack)`. tests/test_energy_conservation.py
checks this recurrence is self-consistent.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from common.constants import G_M_S2, RHO_AIR_KG_M3, T_REF_K
from common.types import GeneratorParams, RunConfig, VehicleSpec
from sim.driving_profiles import generate_speed_and_grade
from sim.solar import array_power_true_w, measured_irradiance_w_m2, true_irradiance_w_m2

DEFAULT_SPEC = VehicleSpec(
    mass_kg=250.0,
    array_area_m2=4.0,
    array_eta_nominal=0.23,
    e_pack_nominal_j=3.6e6 * 5.0,  # ~5 kWh nameplate pack
    v_pack_nominal_v=120.0,
    p_aux_w=60.0,
)

DEFAULT_GEN_PARAMS = GeneratorParams(
    cda_m2=0.14,
    crr=0.0055,
    eta_motor_peak=0.93,
    r_internal_ohm_ref=0.35,
    thermal_mass_j_per_k=15_000.0,
    cooling_w_per_k=4.0,
    capacity_fade_per_k2=6.0e-4,
    mppt_track_loss_coeff=1.5,
    noise_std_v_mps=0.15,
    noise_std_irradiance_w_m2=12.0,
)

# Shape constants of the true motor efficiency map. Not "fit" by anything —
# they define the hidden nonlinearity the constant-eta baseline can't see.
# The floor is a *fraction of peak* (real motor efficiency maps typically vary
# within ~10-20% of their peak, not collapse toward zero) — kept modest so the
# physics baseline stays a genuinely strong fit and the GBM is learning a
# real but bounded residual, not absorbing a dominant nonlinearity.
_ETA_V_REF_MPS = 12.0
_ETA_V_WIDTH_MPS = 6.0
_ETA_P_REF_W = 800.0
_ETA_FLOOR_FRAC_OF_PEAK = 0.85


def eta_motor_true(
    v_mps: NDArray[np.float64], p_mech_w: NDArray[np.float64], gen: GeneratorParams
) -> NDArray[np.float64]:
    """True motor efficiency: a 'bowl' peaking near a reference speed and load.

    Efficiency drops off at low speed/light load (motor spinning inefficiently)
    and at high load (heavy torque, more copper loss) — a stand-in for a real
    efficiency map. Depends on the same (v, load) the driver's behavior sets,
    so aggressive driving (high transient loads) pulls average efficiency down
    in a way the baseline's single constant eta_motor cannot represent.
    """
    v_term = np.exp(-0.5 * ((v_mps - _ETA_V_REF_MPS) / _ETA_V_WIDTH_MPS) ** 2)
    load = np.clip(p_mech_w, 0.0, None)
    load_term = np.exp(-0.5 * (np.log1p(load / _ETA_P_REF_W)) ** 2)
    combined = 0.5 * v_term + 0.5 * load_term  # in (0, 1], 1 at the (v_ref, p_ref) sweet spot
    eta = gen.eta_motor_peak * (_ETA_FLOOR_FRAC_OF_PEAK + (1 - _ETA_FLOOR_FRAC_OF_PEAK) * combined)
    return np.clip(eta, _ETA_FLOOR_FRAC_OF_PEAK * gen.eta_motor_peak, gen.eta_motor_peak)


def capacity_j(t_pack_k: float, spec: VehicleSpec, gen: GeneratorParams) -> float:
    """Temperature-dependent pack energy capacity; quadratic de-rate from T_REF_K."""
    frac = 1.0 - gen.capacity_fade_per_k2 * (t_pack_k - T_REF_K) ** 2
    return spec.e_pack_nominal_j * float(np.clip(frac, 0.6, 1.0))


def simulate_run(
    config: RunConfig,
    spec: VehicleSpec = DEFAULT_SPEC,
    gen: GeneratorParams = DEFAULT_GEN_PARAMS,
) -> pd.DataFrame:
    """Simulate one run's full telemetry, including ground-truth SoC and pack temperature."""
    rng = np.random.default_rng(config.seed)

    trace = generate_speed_and_grade(
        duration_s=config.duration_s,
        dt_s=config.dt_s,
        rng=rng,
        lap_length_m=config.lap_length_m,
        v_cruise_mps=config.v_cruise_mps,
        aggressiveness=config.aggressiveness,
    )
    n = len(trace.t_s)

    irradiance_true = true_irradiance_w_m2(trace.t_s, config.hour_of_day_start, rng, config.dt_s)
    p_solar_true_w = array_power_true_w(irradiance_true, spec, gen, config.dt_s)

    p_drive_w = (
        0.5 * RHO_AIR_KG_M3 * gen.cda_m2 * trace.v_mps**3
        + gen.crr * spec.mass_kg * G_M_S2 * np.cos(trace.theta_rad) * trace.v_mps
        + spec.mass_kg * G_M_S2 * np.sin(trace.theta_rad) * trace.v_mps
        + spec.mass_kg * trace.a_mps2 * trace.v_mps
    )
    p_prop_w = np.clip(p_drive_w, 0.0, None)  # no regen: braking dissipates outside the pack
    eta = eta_motor_true(trace.v_mps, p_prop_w, gen)
    p_elec_motor_w = p_prop_w / eta
    p_load_w = p_elec_motor_w + spec.p_aux_w
    i_approx_a = p_load_w / spec.v_pack_nominal_v
    p_resistive_w = i_approx_a**2 * gen.r_internal_ohm_ref
    p_pack_net_w = p_load_w + p_resistive_w - p_solar_true_w

    t_pack_k = np.empty(n)
    t_pack_k[0] = config.ambient_temp_k
    soc = np.empty(n)
    soc[0] = 1.0
    for i in range(1, n):
        dt_temp = (
            p_resistive_w[i - 1] - gen.cooling_w_per_k * (t_pack_k[i - 1] - config.ambient_temp_k)
        ) / gen.thermal_mass_j_per_k
        t_pack_k[i] = t_pack_k[i - 1] + dt_temp * config.dt_s
        e_pack = capacity_j(t_pack_k[i - 1], spec, gen)
        soc[i] = np.clip(soc[i - 1] - p_pack_net_w[i - 1] * config.dt_s / e_pack, 0.0, 1.0)

    v_measured = np.clip(trace.v_mps + rng.normal(0.0, gen.noise_std_v_mps, size=n), 0.0, None)
    irradiance_measured = measured_irradiance_w_m2(
        irradiance_true, rng, gen.noise_std_irradiance_w_m2
    )

    return pd.DataFrame(
        {
            "run_id": config.run_id,
            "t_s": trace.t_s,
            "v_mps": v_measured,
            "v_true_mps": trace.v_mps,
            "a_mps2": trace.a_mps2,
            "s_m": trace.s_m,
            "theta_rad": trace.theta_rad,
            "lap_idx": trace.lap_idx,
            "irradiance_w_m2": irradiance_measured,
            "irradiance_true_w_m2": irradiance_true,
            "t_pack_k": t_pack_k,
            "soc": soc,
            "p_pack_net_w": p_pack_net_w,
        }
    )


def sample_run_configs(n_runs: int, seed: int, duration_s: float, dt_s: float) -> list[RunConfig]:
    """Sample a diverse set of run scenarios (route, driver, time-of-day, weather)."""
    rng = np.random.default_rng(seed)
    configs = []
    for i in range(n_runs):
        configs.append(
            RunConfig(
                run_id=f"run_{i:03d}",
                seed=int(rng.integers(0, 2**31 - 1)),
                duration_s=duration_s,
                dt_s=dt_s,
                lap_length_m=float(rng.uniform(3000.0, 7000.0)),
                v_cruise_mps=float(rng.uniform(9.0, 18.0)),
                aggressiveness=float(rng.uniform(0.6, 1.4)),
                hour_of_day_start=float(rng.uniform(7.0, 15.0)),
                ambient_temp_k=float(rng.uniform(288.0, 308.0)),
            )
        )
    return configs


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic solar-car telemetry runs.")
    parser.add_argument("--runs", type=int, default=50)
    parser.add_argument("--out", type=str, default="data/synthetic/")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--duration-s", type=float, default=5400.0, help="run length in seconds (default 90 min)"
    )
    parser.add_argument("--dt-s", type=float, default=1.0)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    configs = sample_run_configs(args.runs, args.seed, args.duration_s, args.dt_s)
    for config in configs:
        df = simulate_run(config)
        df.to_csv(out_dir / f"{config.run_id}.csv", index=False)

    manifest = {
        "n_runs": args.runs,
        "seed": args.seed,
        "duration_s": args.duration_s,
        "dt_s": args.dt_s,
        "vehicle_spec": asdict(DEFAULT_SPEC),
        "generator_params": asdict(DEFAULT_GEN_PARAMS),
        "run_configs": [c.to_dict() for c in configs],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"Wrote {args.runs} runs to {out_dir}")


if __name__ == "__main__":
    main()
