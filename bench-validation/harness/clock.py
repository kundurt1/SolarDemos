"""Time, injected rather than assumed.

Every time query in the harness and the simulator goes through a ``Clock``. That
is what makes ``--fast`` legitimate: the simulator is a discrete-event model
that never sleeps, so running it against a virtual clock produces the same
statistics as running it against a real one. It is the same experiment, observed
faster.

The moment a bare ``time.time()`` leaks into the model, that stops being true --
compressed and real-time runs quietly diverge, and ``--fast`` becomes a lie
rather than a shortcut. ``tests/test_no_wall_clock.py`` greps for exactly that,
which is why this module and ``provenance.py`` are the only places allowed to
touch the wall clock.
"""

from __future__ import annotations

import time
from typing import Literal, Protocol

TimeMode = Literal["realtime", "compressed"]


class Clock(Protocol):
    def now(self) -> float:
        """Seconds since this clock's origin. Monotonic."""
        ...

    def sleep(self, seconds: float) -> None: ...

    @property
    def mode(self) -> TimeMode: ...


class RealClock:
    """Wall clock. What a real bench run uses."""

    __slots__ = ("_origin",)

    def __init__(self) -> None:
        self._origin = time.monotonic()

    def now(self) -> float:
        return time.monotonic() - self._origin

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    @property
    def mode(self) -> TimeMode:
        return "realtime"


class VirtualClock:
    """Time as a variable. ``sleep`` advances it and returns immediately.

    This does not make the device faster. It makes the *observation* faster, and
    only because the thing being observed is a model with no real dynamics to
    outrun. Against hardware this would be meaningless, which is why the runner
    refuses ``--fast --device serial``.
    """

    __slots__ = ("_t",)

    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def sleep(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("cannot sleep backwards")
        self._t += seconds

    def advance(self, seconds: float) -> None:
        self.sleep(seconds)

    @property
    def mode(self) -> TimeMode:
        return "compressed"


class WallClockStopwatch:
    """Measures how long you actually waited, regardless of the run's clock.

    Deliberately separate from ``Clock``: a virtual-clock run still has a real
    duration, and the report has to state both. This is the only thing that can
    honestly fill in ``wall_clock_duration_s``.
    """

    __slots__ = ("_start",)

    def __init__(self) -> None:
        self._start = time.monotonic()

    def elapsed_s(self) -> float:
        return time.monotonic() - self._start
