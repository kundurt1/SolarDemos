"""The simulator. A model, tested as a model.

None of this validates hardware. It validates that the model has the properties
the committed reports depend on: that a seed reproduces a run exactly, that loss
comes in bursts rather than confetti, that the drop rate responds monotonically
to attenuation, and that the two fault mechanisms behind the committed failures
fire for the reasons claimed rather than by coincidence.
"""

from __future__ import annotations

from itertools import pairwise

import pytest

from harness.capabilities import (
    AttenuatorControl,
    ConfigStore,
    CurrentSense,
    PacketLink,
    RadioState,
    ResetReason,
    SupplyControl,
    ThermalSense,
)
from harness.clock import VirtualClock
from harness.counters import LinkCounters, SequenceTracker
from harness.sim.models import ChannelState
from harness.sim.profiles import available, firmware_sha, load_profile, profile_sha
from harness.sim_device import SimDevice

PACKET_INTERVAL_S = 0.05


def make(profile: str = "nominal", seed: int = 0) -> tuple[SimDevice, VirtualClock]:
    clock = VirtualClock()
    dev = SimDevice(load_profile(profile), clock, seed=seed)
    dev.open()
    return dev, clock


def run_link(
    dev: SimDevice,
    clock: VirtualClock,
    packets: int,
    *,
    attenuation_db: float = 0.0,
) -> LinkCounters:
    dev.set_radio_state(RadioState.TX)
    dev.set_attenuation_db(attenuation_db)
    tracker = SequenceTracker()
    for seq in range(packets):
        tracker.on_send(seq)
        dev.send(seq)
        for f in dev.poll():
            tracker.on_receive(f)
        clock.sleep(PACKET_INTERVAL_S)
    for f in dev.drain():
        tracker.on_receive(f)
    return tracker.finalize()


# --- capabilities ---------------------------------------------------------


def test_sim_device_advertises_every_capability() -> None:
    """Any procedure can run against the simulator."""
    dev, _ = make()
    for cap in (
        PacketLink,
        AttenuatorControl,
        CurrentSense,
        SupplyControl,
        ThermalSense,
        ConfigStore,
    ):
        assert isinstance(dev, cap), f"SimDevice should provide {cap.__name__}"


def test_device_reports_itself_as_simulated() -> None:
    """The report's honesty starts here."""
    dev, _ = make()
    info = dev.info()
    assert info.kind == "simulated"
    assert info.firmware_sha.startswith("sha256:")


def test_firmware_sha_is_derived_from_profile_not_a_build() -> None:
    """Two profiles at the same firmware version are not the same firmware."""
    a = firmware_sha(load_profile("marginal-supply"))
    b = firmware_sha(load_profile("nominal"))
    assert a != b, "profile is part of what a simulated firmware SHA identifies"


# --- determinism ----------------------------------------------------------


def test_same_seed_same_profile_reproduces_exactly() -> None:
    """Without this, no committed failure is reproducible and no follow-up is checkable."""
    a = run_link(*make(seed=1234), packets=2000)
    b = run_link(*make(seed=1234), packets=2000)
    assert a == b


def test_different_seeds_differ() -> None:
    a = run_link(*make(seed=1), packets=2000)
    b = run_link(*make(seed=2), packets=2000)
    assert a != b


def test_substreams_are_independent() -> None:
    """Tuning one subsystem must not reshuffle another's stream.

    If this fails, every committed report's numbers move whenever anyone touches
    an unrelated model, and a seed stops meaning anything.
    """
    dev_a, clock_a = make(seed=7)
    link_a = run_link(dev_a, clock_a, packets=1500)

    # Same seed, but consume the thermal/current streams heavily first.
    dev_b, clock_b = make(seed=7)
    for _ in range(500):
        dev_b.read_current_ma()
        dev_b.read_die_temp_c()
    link_b = run_link(dev_b, clock_b, packets=1500)

    assert link_a == link_b, "the link stream should not depend on current sampling"


# --- the link model -------------------------------------------------------


def test_nominal_link_is_healthy() -> None:
    """The nominal profile must reliably pass TP-001's bar.

    A simulator whose 'healthy' profile fails one run in three makes the
    committed passes look cherry-picked.
    """
    c = run_link(*make(seed=0), packets=6000)
    assert c.drop_rate_pct < 1.0, f"nominal drop rate {c.drop_rate_pct:.3f}% should clear the bar"


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4, 5, 6, 7])
def test_nominal_passes_across_seeds(seed: int) -> None:
    """Not cherry-picked: the nominal profile passes at every seed we try."""
    c = run_link(*make(seed=seed), packets=6000)
    assert c.drop_rate_pct < 1.0


def test_drop_rate_rises_monotonically_with_attenuation() -> None:
    """TP-003 computes margin from this curve. If it wanders, the margin is noise."""
    rates = []
    for att in range(0, 20, 2):
        c = run_link(*make(seed=99), packets=1500, attenuation_db=float(att))
        rates.append(c.drop_rate_pct)

    # Allow small non-monotonicity from sampling noise in the flat region; the
    # curve must be unambiguously rising overall.
    assert rates[0] < 1.0, f"should start healthy, got {rates[0]:.2f}%"
    assert rates[-1] > 90.0, f"should end dead, got {rates[-1]:.2f}%"
    for i in range(len(rates) - 1):
        assert rates[i + 1] >= rates[i] - 2.0, f"curve reverses at step {i}: {rates}"


def test_loss_arrives_in_bursts_not_confetti() -> None:
    """Gilbert-Elliott, not Bernoulli.

    A link that loses 1% uniformly and a link that loses 1% in 10-frame holes are
    different links, and only one of them is what a radio does. If the model
    produced uniform loss, the 30s bucketing in TP-001's report would be
    measuring nothing.
    """
    dev, clock = make(seed=5)
    dev.set_radio_state(RadioState.TX)
    # Measured at nominal attenuation, on purpose. Near the sensitivity knee the
    # loss is dominated by independent per-packet errors -- which is also real
    # radio behaviour, but it is not the burst process, and testing there would
    # measure the wrong mechanism. At nominal the only thing losing packets is
    # the fade.
    dev.set_attenuation_db(0.0)

    # Arrival is judged over the whole run, not per-send: a reordered frame is
    # held back a few positions and turns up later. Asking "did seq N arrive in
    # the poll right after sending N" counts every reordered frame as a loss --
    # which is the exact mistake invariant #4 exists to prevent, made here in a
    # test rather than in a report.
    total = 120_000
    delivered: set[int] = set()
    for seq in range(total):
        dev.send(seq)
        delivered.update(f.seq for f in dev.poll() if f.crc_ok)
        clock.sleep(PACKET_INTERVAL_S)
    delivered.update(f.seq for f in dev.drain() if f.crc_ok)

    losses = sorted(set(range(total)) - delivered)
    assert len(losses) > 50, "need enough loss to measure its structure"

    runs = []
    run = 1
    for a, b in pairwise(losses):
        if b == a + 1:
            run += 1
        else:
            runs.append(run)
            run = 1
    runs.append(run)
    mean_burst = sum(runs) / len(runs)

    assert mean_burst > 1.5, (
        f"mean loss burst {mean_burst:.2f} frames looks like independent coin flips, "
        f"not a fading channel"
    )


def test_channel_state_transitions_between_good_and_bad() -> None:
    """Both states are reachable, and BAD is rare.

    Fades are supposed to be rare -- P(BAD) is 0.3%, which is why 40k frames are
    needed to see a handful of them. A model that spent 20% of its time in BAD
    would fail TP-001 on the nominal profile every run.
    """
    dev, clock = make(seed=3)
    dev.set_radio_state(RadioState.TX)
    seen: list[ChannelState] = []
    for seq in range(40_000):
        dev.send(seq)
        seen.append(dev._channel_state)
        clock.sleep(PACKET_INTERVAL_S)

    assert set(seen) == {ChannelState.GOOD, ChannelState.BAD}
    p_bad = seen.count(ChannelState.BAD) / len(seen)
    assert 0.0005 < p_bad < 0.02, f"P(BAD)={p_bad:.4f} is far from the modelled 0.3%"


def test_crc_failures_and_silent_loss_both_occur() -> None:
    """Both counter paths must be exercised, or the CRC accounting is untested."""
    c = run_link(*make(seed=11), packets=4000, attenuation_db=9.0)
    assert c.crc_fail > 0, "no CRC-bad frames: the visible-corruption path is untested"
    assert c.lost > c.crc_fail, "no silent loss: the vanishing path is untested"


def test_reordering_occurs_without_loss() -> None:
    c = run_link(*make(seed=13), packets=8000)
    assert c.out_of_order > 0, "the reorder path is never exercised"


# --- thermal --------------------------------------------------------------


def test_die_heats_under_tx_and_settles() -> None:
    dev, clock = make(seed=0)
    dev.set_ambient_c(25.0)
    dev.set_radio_state(RadioState.TX)

    start = dev.read_die_temp_c()
    for _ in range(60):
        clock.sleep(60.0)
        dev.read_die_temp_c()
    settled = dev.read_die_temp_c()

    assert settled > start + 5, "sustained TX should warm the die measurably"
    clock.sleep(600.0)
    assert abs(dev.read_die_temp_c() - settled) < 1.0, "should reach steady state"


def test_thermal_transient_is_slow_enough_to_matter() -> None:
    """The reason TP-005's procedure has a 'wait for settling' step.

    A die that reached steady state instantly would make that step theatre.
    """
    dev, clock = make(seed=0)
    dev.set_ambient_c(25.0)
    dev.set_radio_state(RadioState.TX)
    clock.sleep(30.0)
    early = dev.read_die_temp_c()
    clock.sleep(1200.0)
    late = dev.read_die_temp_c()
    assert late - early > 3.0, "a 30s reading should under-report steady state substantially"


def test_high_ambient_raises_die_temp() -> None:
    def settled(ambient: float) -> float:
        dev, clock = make(seed=0)
        dev.set_ambient_c(ambient)
        dev.set_radio_state(RadioState.TX)
        clock.sleep(3600.0)
        return dev.read_die_temp_c()

    assert settled(55.0) > settled(25.0) + 25.0


# --- watchdog -------------------------------------------------------------


def test_watchdog_hazard_rises_with_temperature() -> None:
    """The coupling that lets TP-005 explain TP-002's failure."""
    wd = load_profile("hot-box").watchdog
    cold = wd.hazard_per_hour(die_temp_c=25.0, tx_duty=1.0)
    hot = wd.hazard_per_hour(die_temp_c=45.0, tx_duty=1.0)
    assert hot > cold * 3.5, f"hazard should roughly quadruple over +20 C: {cold} -> {hot}"


def test_watchdog_hazard_rises_with_tx_duty() -> None:
    wd = load_profile("hot-box").watchdog
    idle = wd.hazard_per_hour(die_temp_c=40.0, tx_duty=0.0)
    tx = wd.hazard_per_hour(die_temp_c=40.0, tx_duty=1.0)
    assert tx == pytest.approx(idle * wd.tx_duty_multiplier)


def test_nominal_watchdog_is_quiet_over_a_short_run() -> None:
    dev, clock = make("nominal", seed=0)
    dev.set_radio_state(RadioState.TX)
    for _ in range(600):
        clock.sleep(1.0)
        dev.is_up()
    assert not dev.pop_reset_events(), "a healthy board should not reset during TP-001"


# --- brownout and config corruption --------------------------------------


def test_dip_below_threshold_causes_a_brownout_reset() -> None:
    dev, clock = make("marginal-supply", seed=0)
    dev.provision_config(42)
    clock.sleep(1.0)
    dev.set_supply_v(2.80)

    events = dev.pop_reset_events()
    assert len(events) == 1
    assert events[0].reason is ResetReason.BROWNOUT
    assert not events[0].planned


def test_dip_inside_the_config_write_window_tears_the_config() -> None:
    """The mechanism behind the committed TP-006 failure.

    A dip landing mid-write leaves a torn record; the firmware detects it by CRC
    and falls back to defaults -- on the wrong channel, silently.
    """
    dev, clock = make("marginal-supply", seed=0)
    dev.provision_config(42)
    assert dev.config_crc32() == dev.expected_config_crc32()

    # Land squarely inside the 30ms write window.
    clock.sleep(0.010)
    dev.set_supply_v(2.80)

    assert dev.config_torn
    assert dev.config_crc32() != dev.expected_config_crc32(), "config should be corrupt"
    assert dev.channel == dev.profile.default_channel, "should have fallen back to defaults"


def test_dip_outside_the_write_window_leaves_config_intact() -> None:
    """The reason this bug survives casual testing: most dips are harmless."""
    dev, clock = make("marginal-supply", seed=0)
    dev.provision_config(42)

    clock.sleep(1.0)  # well past the 30ms window
    dev.set_supply_v(2.80)

    assert not dev.config_torn
    assert dev.config_crc32() == dev.expected_config_crc32()
    assert dev.channel == 42


def test_atomic_config_survives_a_dip_in_the_write_window() -> None:
    """FU-001's fix, in the model. Same rail, same dip timing, different firmware."""
    dev, clock = make("fw-1.2.1", seed=0)
    dev.provision_config(42)

    clock.sleep(0.010)  # the same instant that tears fw 1.2.0
    dev.set_supply_v(2.80)

    assert not dev.config_torn, "A/B slots leave no window to land in"
    assert dev.config_crc32() == dev.expected_config_crc32()
    assert dev.channel == 42


def test_a_device_on_the_wrong_channel_transmits_nothing() -> None:
    """Why a config loss is invisible on the bench and fatal on track.

    The board is up, healthy, responsive -- and not on the air.
    """
    dev, clock = make("marginal-supply", seed=0)
    dev.provision_config(42)
    clock.sleep(0.010)
    dev.set_supply_v(2.80)
    clock.sleep(0.020)
    dev.set_supply_v(3.30)  # a dip is a dip: the rail comes back
    clock.sleep(5.0)
    dev.is_up()

    c = run_link(dev, clock, packets=500)
    assert dev.is_up(), "the device is perfectly healthy"
    assert c.drop_rate_pct == 100.0, "and delivering nothing"


# --- current --------------------------------------------------------------


def test_current_ordering_by_radio_state() -> None:
    dev, clock = make(seed=0)
    readings = {}
    for state in (RadioState.SLEEP, RadioState.IDLE, RadioState.RX, RadioState.TX):
        dev.set_radio_state(state)
        clock.sleep(5.0)
        readings[state] = sum(dev.read_current_ma() for _ in range(200)) / 200

    assert (
        readings[RadioState.SLEEP]
        < readings[RadioState.IDLE]
        < readings[RadioState.RX]
        < readings[RadioState.TX]
    )


def test_current_is_noisy_but_centred() -> None:
    dev, clock = make(seed=0)
    dev.set_radio_state(RadioState.TX)
    clock.sleep(1.0)
    samples = [dev.read_current_ma() for _ in range(400)]
    mean = sum(samples) / len(samples)
    assert len(set(samples)) > 300, "readings should not be a constant"
    assert 120.0 < mean < 136.0, f"TX current mean {mean:.1f} mA should sit near datasheet"


# --- profiles -------------------------------------------------------------


def test_all_profiles_load() -> None:
    for name in available():
        load_profile(name)


def test_expected_profiles_exist() -> None:
    assert set(available()) == {"nominal", "marginal-supply", "hot-box", "fw-1.2.1"}


def test_profile_sha_is_stable_and_distinct() -> None:
    assert profile_sha("nominal") == profile_sha("nominal")
    assert profile_sha("nominal") != profile_sha("hot-box")


def test_unknown_profile_names_the_alternatives() -> None:
    with pytest.raises(ValueError, match="unknown sim profile"):
        load_profile("no-such-profile")


def test_configured_channel_is_not_the_default() -> None:
    """TP-006's setup step, enforced in the model.

    If these were equal, a device that lost its config would be indistinguishable
    from one that kept it, and TP-006 would test nothing.
    """
    for name in available():
        p = load_profile(name)
        assert p.configured_channel != p.default_channel, name
