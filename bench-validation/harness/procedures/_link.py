"""Shared machinery for procedures that transmit.

TP-001, TP-002, TP-003 and TP-005 all sustain TX and count what comes back. The
loop lives here once so that "drop rate" means exactly the same operation in
every procedure that reports one -- if TP-005's drop rate were computed by
different code from TP-001's, comparing them (which TP-005's document explicitly
asks you to do) would be comparing two different measurements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, cast

from harness.capabilities import PacketLink, RadioState, RadioStateControl, ResetEvent
from harness.clock import Clock
from harness.counters import LinkCounters, SequenceTracker, UptimeCounters
from harness.run_record import RunEvent, Series

PACKET_INTERVAL_S = 0.05
"""20 packets/second. The production telemetry rate."""

BUCKET_S = 30.0
"""Drop rate is bucketed so a burst is distinguishable from a steady trickle.

Two links with the same 0.4% average are not the same link if one lost
everything in a three-second hole.
"""

SETTLE_S = 2.0
"""Grace at the end of a run so in-flight frames are not counted as lost."""


class LinkDevice(PacketLink, RadioStateControl, Protocol):
    """What a TX loop needs. Narrowed after the runner's preflight."""

    def pop_reset_events(self) -> list[ResetEvent]: ...
    def is_up(self) -> bool: ...


@dataclass
class LinkRun:
    counters: LinkCounters = field(default_factory=LinkCounters)
    uptime: UptimeCounters | None = None
    resets: list[ResetEvent] = field(default_factory=list)
    series: list[Series] = field(default_factory=list)
    events: list[RunEvent] = field(default_factory=list)


def sustained_tx(
    device: object,
    clock: Clock,
    duration_s: float,
    *,
    sample_temp: bool = False,
    track_uptime: bool = False,
) -> LinkRun:
    """Transmit continuously for ``duration_s`` of device time, counting honestly.

    The harness owns the sequence numbers (invariant #4). Down time is measured
    against the full window (invariant #5) -- including the boot time after a
    reset, which is time the car had no telemetry regardless of whose fault it
    was.
    """
    dev = cast(LinkDevice, device)
    dev.set_radio_state(RadioState.TX)

    tracker = SequenceTracker()
    resets: list[ResetEvent] = []
    events: list[RunEvent] = []

    bucket_t: list[float] = []
    bucket_drop: list[float] = []
    temp_t: list[float] = []
    temp_c: list[float] = []

    t0 = clock.now()
    seq = 0
    down_s = 0.0
    bucket_start = t0
    bucket_sent = 0
    bucket_delivered_at_start = 0
    last_temp_sample = t0

    while (now := clock.now()) - t0 < duration_s:
        up = dev.is_up()
        if not up:
            # The device is rebooting. It is not transmitting, and this is time
            # the link did not exist. It counts.
            down_s += PACKET_INTERVAL_S
        else:
            tracker.on_send(seq)
            dev.send(seq)
            seq += 1
            bucket_sent += 1

        for frame in dev.poll():
            tracker.on_receive(frame)

        for reset in dev.pop_reset_events():
            resets.append(reset)
            events.append(
                RunEvent(
                    t_s=reset.t_s - t0,
                    kind=f"reset:{reset.reason.value}",
                    detail=(
                        f"{'planned' if reset.planned else 'unplanned'} reset, "
                        f"device down {reset.boot_duration_s:.2f} s"
                    ),
                )
            )

        if sample_temp and now - last_temp_sample >= 60.0:
            temp_t.append(now - t0)
            temp_c.append(_read_temp(dev))
            last_temp_sample = now

        if now - bucket_start >= BUCKET_S:
            c = tracker.counters
            delivered = c.delivered_unique - bucket_delivered_at_start
            if bucket_sent:
                bucket_t.append(bucket_start - t0)
                bucket_drop.append(100.0 * (bucket_sent - delivered) / bucket_sent)
            bucket_start = now
            bucket_sent = 0
            bucket_delivered_at_start = c.delivered_unique

        clock.sleep(PACKET_INTERVAL_S)

    # Let anything in flight land before closing the books.
    clock.sleep(SETTLE_S)
    for frame in dev.poll():
        tracker.on_receive(frame)
    drain = getattr(dev, "drain", None)
    if callable(drain):
        for frame in drain():
            tracker.on_receive(frame)

    window_s = clock.now() - t0
    run = LinkRun(counters=tracker.finalize(), resets=resets, events=events)

    if track_uptime:
        run.uptime = UptimeCounters(
            window_s=window_s,
            down_s=down_s + sum(r.boot_duration_s for r in resets),
            resets=resets,
        )

    if bucket_t:
        run.series.append(
            Series(name="drop_rate", unit="%", t_s=bucket_t, values=bucket_drop)
        )
    if temp_t:
        run.series.append(Series(name="die_temp", unit="°C", t_s=temp_t, values=temp_c))

    return run


def _read_temp(dev: object) -> float:
    read = getattr(dev, "read_die_temp_c", None)
    if callable(read):
        return float(read())
    return float("nan")


def link_metrics(c: LinkCounters) -> dict[str, float | int | bool]:
    """The metrics every link-bearing procedure derives, computed one way only."""
    return {
        "sent": c.sent,
        "delivered_unique": c.delivered_unique,
        "lost": c.lost,
        "drop_rate_pct": c.drop_rate_pct,
        "in_order_rate_pct": c.in_order_rate_pct,
        "out_of_order_pct": c.out_of_order_pct,
        "duplicate_pct": c.duplicate_pct,
        "crc_fail_pct": c.crc_fail_pct,
        "max_reorder_depth": c.max_reorder_depth,
    }
