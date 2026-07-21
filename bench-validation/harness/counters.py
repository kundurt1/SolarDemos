"""Counters, and the sequence accounting behind the drop rate.

Invariant #4 lives here. The harness generates sequence numbers and owns
``sent``; the device is never asked how many packets it thinks it got. Drop rate
is ``sent`` minus what actually arrived, identified by sequence number.

The distinction this module exists to defend: **a reordered packet is not a
dropped packet.** It arrived. Folding reordering into the drop rate would
flatter a link that is delivering everything out of sequence, and hide a real
problem behind a good-looking headline. So reordering is counted separately and
gets its own criterion.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from harness.capabilities import ResetEvent, RxFrame


@dataclass(slots=True)
class LinkCounters:
    """Raw packet accounting. Every field is a count of something observed."""

    sent: int = 0
    frames_seen: int = 0
    """Every frame handed up by the receiver, including CRC failures."""

    crc_fail: int = 0
    delivered_unique: int = 0
    """Distinct sequence numbers that arrived CRC-good. The delivery numerator."""

    delivered_in_order: int = 0
    """Arrived with no higher sequence number already delivered.

    A gap left by a lost packet does not disqualify the packets after it: they
    are still in order. Loss is counted by drop_rate_pct and nowhere else.
    """

    out_of_order: int = 0
    """Arrived behind one of its own successors (RFC 4737 reordering)."""

    duplicates: int = 0
    late_beyond_window: int = 0
    """Reordered so far behind the front that a real receiver would have given up."""

    max_reorder_depth: int = 0
    """Worst reordering extent seen: how far behind the front a packet arrived."""
    first_seq: int | None = None
    last_seq: int | None = None

    @property
    def lost(self) -> int:
        return self.sent - self.delivered_unique

    @property
    def drop_rate_pct(self) -> float:
        """The TP-001 headline: sent minus unique CRC-good arrivals, over sent."""
        if self.sent == 0:
            return 0.0
        return 100.0 * self.lost / self.sent

    @property
    def in_order_rate_pct(self) -> float:
        if self.sent == 0:
            return 0.0
        return 100.0 * self.delivered_in_order / self.sent

    @property
    def out_of_order_pct(self) -> float:
        if self.sent == 0:
            return 0.0
        return 100.0 * self.out_of_order / self.sent

    @property
    def duplicate_pct(self) -> float:
        if self.sent == 0:
            return 0.0
        return 100.0 * self.duplicates / self.sent

    @property
    def crc_fail_pct(self) -> float:
        return 100.0 * self.crc_fail / max(self.frames_seen, 1)


class SequenceTracker:
    """Accounts for arrivals, keeping loss and reordering strictly apart.

    Reordering uses the RFC 4737 definition: **a packet is reordered if it
    arrives after a packet with a higher sequence number has already arrived.**

    That definition is chosen carefully, because the obvious alternative is
    wrong in a way that is easy to miss. If you track "the next sequence number
    I expect" and count everything above it as out of order, then a single lost
    packet stalls the expectation and every well-behaved packet after it is
    counted as reordered -- one drop manufacturing dozens of phantom
    reorderings. That conflates loss with disorder, which is precisely the
    confusion this module exists to prevent, merely in the opposite direction
    from the usual one.

    Under RFC 4737 a gap left by loss creates no reordering at all: the packets
    after it still carry increasing sequence numbers, and they did arrive in
    order. Only a packet that turns up behind one of its successors is
    reordered, which is what the word means.
    """

    __slots__ = ("_c", "_max_seq_seen", "_recent", "_recent_set", "_reorder_window")

    def __init__(self, reorder_window: int = 64) -> None:
        if reorder_window < 1:
            raise ValueError("reorder_window must be >= 1")
        self._reorder_window = reorder_window
        self._c = LinkCounters()
        self._max_seq_seen: int | None = None
        # Duplicate detection is bounded, and we say so rather than implying
        # otherwise. A 24h run sends millions of packets; keeping every sequence
        # number ever seen is not an option. We keep the most recent
        # 8x reorder_window. A duplicate older than that is not counted --
        # undercounting duplicates is the safe direction, since duplicates are a
        # link-health signal and never touch the drop rate numerator.
        self._recent: deque[int] = deque(maxlen=max(reorder_window * 8, 512))
        self._recent_set: set[int] = set()

    def on_send(self, seq: int) -> None:
        if self._c.first_seq is None:
            self._c.first_seq = seq
        self._c.last_seq = seq
        self._c.sent += 1

    def on_receive(self, frame: RxFrame) -> None:
        c = self._c
        c.frames_seen += 1

        if not frame.crc_ok:
            # Arrived, but corrupt. We know a frame came in; we do not know this
            # packet's payload made it. Not a delivery.
            c.crc_fail += 1
            return

        seq = frame.seq
        if seq in self._recent_set:
            c.duplicates += 1
            return
        self._remember(seq)

        c.delivered_unique += 1

        if self._max_seq_seen is None or seq > self._max_seq_seen:
            # A new high-water mark: nothing that has arrived is ahead of this
            # packet, so it is in order regardless of any gap behind it.
            c.delivered_in_order += 1
            self._max_seq_seen = seq
            return

        # Something with a higher sequence number got here first.
        c.out_of_order += 1
        extent = self._max_seq_seen - seq
        c.max_reorder_depth = max(c.max_reorder_depth, extent)
        if extent > self._reorder_window:
            # A receiver cannot wait forever. This packet arrived so far behind
            # the front that any real receiver would have given up on it --
            # delivered, but too late to be useful. Recorded separately so the
            # window size cannot quietly flatter the link.
            c.late_beyond_window += 1

    def _remember(self, seq: int) -> None:
        if len(self._recent) == self._recent.maxlen:
            self._recent_set.discard(self._recent[0])
        self._recent.append(seq)
        self._recent_set.add(seq)

    def finalize(self) -> LinkCounters:
        """Close the books. Every arrival was accounted for as it happened."""
        return self._c

    @property
    def counters(self) -> LinkCounters:
        return self._c


@dataclass(slots=True)
class UptimeCounters:
    """Uptime accounting. Invariant #5: the denominator is the whole window.

    ``planned_resets_excluded`` defaults to False and no procedure currently
    sets it. If one ever does, the schema requires a written rationale and the
    renderer prints a banner -- excluding anything from uptime is a claim that
    has to be defended in the report, not a default.
    """

    window_s: float
    down_s: float = 0.0
    resets: list[ResetEvent] = field(default_factory=list)
    planned_resets_excluded: bool = False
    exclusion_rationale: str = ""

    @property
    def up_s(self) -> float:
        return self.window_s - self.down_s

    @property
    def uptime_pct(self) -> float:
        if self.window_s <= 0:
            return 0.0
        return 100.0 * self.up_s / self.window_s

    @property
    def unplanned_resets(self) -> int:
        return sum(1 for r in self.resets if not r.planned)

    @property
    def planned_resets(self) -> int:
        return sum(1 for r in self.resets if r.planned)

    @property
    def total_resets(self) -> int:
        return len(self.resets)
