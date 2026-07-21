"""The clock. `--fast` is only honest if this is."""

from __future__ import annotations

import time

import pytest

from harness.clock import RealClock, VirtualClock, WallClockStopwatch


def test_virtual_clock_starts_at_zero() -> None:
    assert VirtualClock().now() == 0.0


def test_virtual_clock_sleep_advances_time_and_returns_immediately() -> None:
    c = VirtualClock()
    wall_start = time.monotonic()
    c.sleep(86_400.0)
    wall_elapsed = time.monotonic() - wall_start

    assert c.now() == 86_400.0, "a day of device time passed"
    assert wall_elapsed < 0.5, "and we did not wait a day for it"


def test_virtual_clock_is_monotonic() -> None:
    c = VirtualClock()
    times = []
    for _ in range(10):
        times.append(c.now())
        c.sleep(0.1)
    assert times == sorted(times)


def test_virtual_clock_refuses_to_go_backwards() -> None:
    """Time travel would let a run report a duration it did not have."""
    with pytest.raises(ValueError):
        VirtualClock().sleep(-1.0)


def test_virtual_clock_reports_compressed_mode() -> None:
    assert VirtualClock().mode == "compressed"


def test_real_clock_reports_realtime_mode() -> None:
    assert RealClock().mode == "realtime"


def test_real_clock_actually_waits() -> None:
    c = RealClock()
    start = c.now()
    c.sleep(0.05)
    assert c.now() - start >= 0.04


def test_real_clock_starts_near_zero() -> None:
    assert RealClock().now() < 0.1


def test_stopwatch_measures_wall_clock_regardless_of_run_clock() -> None:
    """The stopwatch is what keeps a compressed run honest.

    The run's clock says 24 hours passed. The stopwatch says you waited a
    minute. The report has to state both, so the two must come from independent
    sources.
    """
    sw = WallClockStopwatch()
    virtual = VirtualClock()
    virtual.sleep(86_400.0)

    assert virtual.now() == 86_400.0
    assert sw.elapsed_s() < 0.5, "the stopwatch is not fooled by the virtual clock"


def test_stopwatch_is_monotonic() -> None:
    sw = WallClockStopwatch()
    a = sw.elapsed_s()
    b = sw.elapsed_s()
    assert b >= a >= 0.0
