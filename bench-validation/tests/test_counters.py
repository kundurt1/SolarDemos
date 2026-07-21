"""The sequence accounting. Invariant #4.

Every number in every report ultimately comes from here, so this file is where
the repo is most worth doubting. The property tests exist because table-driven
cases only cover the loss patterns I thought of, and a real link is under no
obligation to be one of them.
"""

from __future__ import annotations

import random

from hypothesis import given, settings
from hypothesis import strategies as st

from harness.capabilities import ResetEvent, ResetReason, RxFrame
from harness.counters import LinkCounters, SequenceTracker, UptimeCounters


def frame(seq: int, *, crc_ok: bool = True, t: float = 0.0) -> RxFrame:
    return RxFrame(seq=seq, crc_ok=crc_ok, t_rx_s=t)


def run_pattern(sent: int, arrivals: list[RxFrame], window: int = 64) -> LinkCounters:
    tracker = SequenceTracker(reorder_window=window)
    for seq in range(sent):
        tracker.on_send(seq)
    for f in arrivals:
        tracker.on_receive(f)
    return tracker.finalize()


# --- the arithmetic that the headline number depends on -------------------


def test_perfect_link() -> None:
    c = run_pattern(100, [frame(i) for i in range(100)])
    assert c.sent == 100
    assert c.delivered_unique == 100
    assert c.delivered_in_order == 100
    assert c.out_of_order == 0
    assert c.drop_rate_pct == 0.0


def test_total_loss() -> None:
    c = run_pattern(100, [])
    assert c.delivered_unique == 0
    assert c.lost == 100
    assert c.drop_rate_pct == 100.0


def test_empty_run_does_not_divide_by_zero() -> None:
    """A zero-packet run has no drop rate. It must not have a 0% one either.

    Zero is reported because there is nothing to report, and the criterion would
    read that as a pass -- which is why the runner records `sent` and the
    procedures require a non-trivial packet count. The guard here is against a
    crash, not against the interpretation.
    """
    c = run_pattern(0, [])
    assert c.drop_rate_pct == 0.0
    assert c.crc_fail_pct == 0.0


def test_crc_failure_is_not_a_delivery() -> None:
    """A corrupt frame arrived. It did not deliver a packet.

    Counting it as delivered would let a link that corrupts everything report a
    0% drop rate.
    """
    c = run_pattern(10, [frame(i, crc_ok=(i % 2 == 0)) for i in range(10)])
    assert c.frames_seen == 10
    assert c.crc_fail == 5
    assert c.delivered_unique == 5
    assert c.drop_rate_pct == 50.0
    assert c.crc_fail_pct == 50.0


def test_reordered_packet_is_not_a_dropped_packet() -> None:
    """The distinction the whole module exists for."""
    # 0, 2, 1, 3 -- everything arrived; seq 2 jumped the queue.
    c = run_pattern(4, [frame(0), frame(2), frame(1), frame(3)])
    assert c.delivered_unique == 4
    assert c.drop_rate_pct == 0.0, "everything arrived; nothing was dropped"
    # Exactly one packet was displaced. Seq 1 arrived late in wall-clock terms but
    # exactly when the sequence expected it, so it is an in-order delivery: the
    # counter measures displacement from expected sequence, not arrival latency.
    assert c.out_of_order == 1
    assert c.delivered_in_order == 3
    assert c.delivered_in_order < c.delivered_unique


def test_fully_reversed_arrival() -> None:
    """Seq 2 arrives first and is in order; 1 and 0 each arrive behind it."""
    c = run_pattern(3, [frame(2), frame(1), frame(0)])
    assert c.delivered_unique == 3
    assert c.delivered_in_order == 1
    assert c.out_of_order == 2


def test_loss_does_not_manufacture_reordering() -> None:
    """A regression test for a bug this code actually had.

    The first implementation tracked "the next sequence number I expect" and
    counted anything above it as out of order. That means one lost packet stalls
    the expectation and every well-behaved packet after it is counted as
    reordered -- here, a single drop produced fifteen phantom reorderings.

    The drop rate was right the whole time; the reordering metric was quietly
    reporting loss under a second name. Which is the same confusion this module
    exists to prevent, just pointing the other way.
    """
    # Packet 5 is lost. Everything else arrives in perfect sequence.
    c = run_pattern(21, [frame(i) for i in list(range(5)) + list(range(6, 21))])
    assert c.lost == 1
    assert c.drop_rate_pct > 0
    assert c.out_of_order == 0, "nothing was reordered; one packet was lost"
    assert c.max_reorder_depth == 0


def test_a_burst_of_loss_does_not_manufacture_reordering() -> None:
    c = run_pattern(100, [frame(i) for i in list(range(20)) + list(range(35, 100))])
    assert c.lost == 15
    assert c.out_of_order == 0
    assert c.delivered_in_order == c.delivered_unique


def test_duplicates_are_not_deliveries() -> None:
    """A packet delivered twice was delivered once."""
    c = run_pattern(3, [frame(0), frame(0), frame(0), frame(1), frame(2)])
    assert c.duplicates == 2
    assert c.delivered_unique == 3
    assert c.drop_rate_pct == 0.0


def test_duplicate_of_a_crc_failed_frame_is_not_a_duplicate() -> None:
    """A corrupt frame was never delivered, so a later good copy is a first arrival."""
    c = run_pattern(1, [frame(0, crc_ok=False), frame(0, crc_ok=True)])
    assert c.crc_fail == 1
    assert c.duplicates == 0
    assert c.delivered_unique == 1
    assert c.drop_rate_pct == 0.0


def test_gap_then_fill() -> None:
    c = run_pattern(5, [frame(0), frame(1), frame(3), frame(4), frame(2)])
    assert c.delivered_unique == 5
    assert c.drop_rate_pct == 0.0


def test_late_beyond_window_is_recorded() -> None:
    """A packet the window gave up on, that then turned up.

    It is still delivered -- it arrived, we saw it. But the window had already
    written it off, and saying so is what stops the window size from quietly
    setting the drop rate.
    """
    window = 4
    arrivals = [frame(0)] + [frame(i) for i in range(2, 12)] + [frame(1)]
    c = run_pattern(12, arrivals, window=window)
    assert c.delivered_unique == 12
    assert c.late_beyond_window >= 1
    assert c.drop_rate_pct == 0.0


def test_window_writes_off_a_gap_that_outlives_it() -> None:
    """Past the window, an unfilled gap is lost and the tracker moves on."""
    window = 4
    # seq 0 never arrives; 1..20 do. The window cannot wait forever.
    c = run_pattern(21, [frame(i) for i in range(1, 21)], window=window)
    assert c.delivered_unique == 20
    assert c.lost == 1
    assert 0 < c.drop_rate_pct < 10


def test_max_reorder_depth_is_tracked() -> None:
    c = run_pattern(5, [frame(4), frame(3), frame(2), frame(1), frame(0)])
    assert c.max_reorder_depth == 4


def test_reorder_window_must_be_positive() -> None:
    try:
        SequenceTracker(reorder_window=0)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


# --- properties: for any pattern at all ----------------------------------

MAX_SENT = 200


@st.composite
def link_pattern(draw: st.DrawFn) -> tuple[int, list[RxFrame]]:
    """An arbitrary link: some loss, some reordering, some duplication, some CRC."""
    sent = draw(st.integers(min_value=1, max_value=MAX_SENT))
    seed = draw(st.integers(min_value=0, max_value=2**32 - 1))
    loss_p = draw(st.floats(min_value=0.0, max_value=1.0))
    dup_p = draw(st.floats(min_value=0.0, max_value=0.3))
    crc_p = draw(st.floats(min_value=0.0, max_value=0.3))
    shuffle = draw(st.booleans())

    rng = random.Random(seed)
    arrivals: list[RxFrame] = []
    for seq in range(sent):
        if rng.random() < loss_p:
            continue
        crc_ok = rng.random() >= crc_p
        arrivals.append(frame(seq, crc_ok=crc_ok))
        if rng.random() < dup_p:
            arrivals.append(frame(seq, crc_ok=crc_ok))
    if shuffle and arrivals:
        # Local reordering, the kind a real radio produces -- not a full shuffle.
        for i in range(len(arrivals) - 1):
            if rng.random() < 0.2:
                arrivals[i], arrivals[i + 1] = arrivals[i + 1], arrivals[i]
    return sent, arrivals


@settings(max_examples=300, deadline=None)
@given(link_pattern())
def test_counters_are_never_negative(pattern: tuple[int, list[RxFrame]]) -> None:
    sent, arrivals = pattern
    c = run_pattern(sent, arrivals)
    for name in (
        "sent",
        "frames_seen",
        "crc_fail",
        "delivered_unique",
        "delivered_in_order",
        "out_of_order",
        "duplicates",
        "late_beyond_window",
        "max_reorder_depth",
    ):
        assert getattr(c, name) >= 0, f"{name} went negative"


@settings(max_examples=300, deadline=None)
@given(link_pattern())
def test_delivered_plus_lost_equals_sent(pattern: tuple[int, list[RxFrame]]) -> None:
    """The identity the drop rate is defined by. If this can break, so can the headline."""
    sent, arrivals = pattern
    c = run_pattern(sent, arrivals)
    assert c.delivered_unique + c.lost == c.sent


@settings(max_examples=300, deadline=None)
@given(link_pattern())
def test_drop_rate_is_a_percentage(pattern: tuple[int, list[RxFrame]]) -> None:
    sent, arrivals = pattern
    c = run_pattern(sent, arrivals)
    assert 0.0 <= c.drop_rate_pct <= 100.0


@settings(max_examples=300, deadline=None)
@given(link_pattern())
def test_never_deliver_more_than_was_sent(pattern: tuple[int, list[RxFrame]]) -> None:
    """Duplicates and reordering must not manufacture deliveries."""
    sent, arrivals = pattern
    c = run_pattern(sent, arrivals)
    assert c.delivered_unique <= c.sent
    assert c.delivered_in_order <= c.delivered_unique


@settings(max_examples=300, deadline=None)
@given(link_pattern())
def test_frames_seen_accounts_for_every_frame(pattern: tuple[int, list[RxFrame]]) -> None:
    sent, arrivals = pattern
    c = run_pattern(sent, arrivals)
    assert c.frames_seen == len(arrivals)
    assert c.crc_fail == sum(1 for f in arrivals if not f.crc_ok)


@settings(max_examples=300, deadline=None)
@given(link_pattern())
def test_a_lossless_link_reports_no_loss(pattern: tuple[int, list[RxFrame]]) -> None:
    """Whatever the reordering and duplication, if it all arrived, nothing dropped."""
    sent, _ = pattern
    arrivals = [frame(i) for i in range(sent)]
    rng = random.Random(sent)
    for i in range(len(arrivals) - 1):
        if rng.random() < 0.3:
            arrivals[i], arrivals[i + 1] = arrivals[i + 1], arrivals[i]
    c = run_pattern(sent, arrivals)
    assert c.drop_rate_pct == 0.0
    assert c.delivered_unique == sent


# --- uptime: invariant #5 -------------------------------------------------


def reset(t: float, *, planned: bool, reason: ResetReason = ResetReason.WATCHDOG) -> ResetEvent:
    return ResetEvent(t_s=t, reason=reason, planned=planned, boot_duration_s=1.0)


def test_uptime_denominator_is_the_whole_window() -> None:
    u = UptimeCounters(window_s=1000.0, down_s=10.0)
    assert u.up_s == 990.0
    assert u.uptime_pct == 99.0


def test_planned_resets_count_against_uptime_by_default() -> None:
    """Invariant #5. A planned reset is still time the car had no telemetry."""
    u = UptimeCounters(
        window_s=1000.0,
        down_s=20.0,
        resets=[reset(100.0, planned=True, reason=ResetReason.COMMANDED)],
    )
    assert u.planned_resets_excluded is False
    assert u.uptime_pct == 98.0, "down time is down time regardless of who asked for it"


def test_reset_classification() -> None:
    u = UptimeCounters(
        window_s=100.0,
        resets=[
            reset(1.0, planned=False, reason=ResetReason.WATCHDOG),
            reset(2.0, planned=False, reason=ResetReason.BROWNOUT),
            reset(3.0, planned=True, reason=ResetReason.COMMANDED),
        ],
    )
    assert u.unplanned_resets == 2
    assert u.planned_resets == 1
    assert u.total_resets == 3


def test_zero_window_does_not_divide_by_zero() -> None:
    assert UptimeCounters(window_s=0.0).uptime_pct == 0.0


def test_fully_down_is_zero_uptime() -> None:
    u = UptimeCounters(window_s=100.0, down_s=100.0)
    assert u.uptime_pct == 0.0
