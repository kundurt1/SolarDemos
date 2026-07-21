"""Energy conservation in sim/vehicle.py: integrate p_pack_net_w and compare to
the reported SoC drop, closing within numerical tolerance (CLAUDE.md, "Invariant
tests worth writing"). Capacity fade is disabled here so E_pack is a known
constant and the check is exact, not an approximation of a moving target.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from common.types import RunConfig
from sim.vehicle import DEFAULT_GEN_PARAMS, DEFAULT_SPEC, simulate_run


def test_energy_conservation_closure() -> None:
    gen = replace(DEFAULT_GEN_PARAMS, capacity_fade_per_k2=0.0)
    config = RunConfig(
        run_id="conservation_test",
        seed=7,
        duration_s=600.0,
        dt_s=1.0,
        lap_length_m=3000.0,
        v_cruise_mps=10.0,
        aggressiveness=1.0,
        hour_of_day_start=0.0,  # deep night: zero irradiance, guarantees net discharge only
        ambient_temp_k=298.15,
    )
    df = simulate_run(config, spec=DEFAULT_SPEC, gen=gen)

    assert df["soc"].min() > 0.01, "test should stay off the SoC=0 clip boundary"
    assert (df["soc"].diff().dropna() <= 0).all(), (
        "with zero irradiance p_pack_net_w > 0 always, so SoC must be non-increasing "
        "throughout — otherwise the SoC=1 clip is masking the comparison below"
    )

    p_net = df["p_pack_net_w"].to_numpy()
    expected_drop = float(np.sum(p_net[:-1]) * config.dt_s / DEFAULT_SPEC.e_pack_nominal_j)
    actual_drop = float(df["soc"].iloc[0] - df["soc"].iloc[-1])

    assert abs(actual_drop - expected_drop) < 1e-9
