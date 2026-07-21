"""No wall clock outside clock.py and provenance.py.

This test looks petty and is not. `--fast` is defensible only because the
simulator is a discrete-event model with no coupling to real time: run it
against a virtual clock and you get the same statistics, just sooner. That
property is not something the code announces -- it is something a single stray
`time.time()` silently destroys, at which point compressed runs and real-time
runs quietly disagree and `--fast` has become a lie rather than a shortcut.

A grep is a crude way to defend an architectural property. It is also the only
one that will still be working in a year.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

# The only modules allowed to know what time it really is.
#   clock.py      -- provides time to everyone else, and must therefore have it.
#   provenance.py -- stamps reports with a real timestamp, which is the point.
ALLOWED = {
    REPO_ROOT / "harness" / "clock.py",
    REPO_ROOT / "harness" / "provenance.py",
}

FORBIDDEN = re.compile(
    r"""
    \btime\.time\s*\(
    | \btime\.monotonic\s*\(
    | \btime\.perf_counter\s*\(
    | \btime\.sleep\s*\(
    | \bdatetime\.now\s*\(
    | \bdatetime\.utcnow\s*\(
    | \bdatetime\.today\s*\(
    """,
    re.VERBOSE,
)


def source_files() -> list[Path]:
    files: list[Path] = []
    for package in ("harness", "report"):
        root = REPO_ROOT / package
        if root.exists():
            files.extend(sorted(root.rglob("*.py")))
    return [f for f in files if f not in ALLOWED]


@pytest.mark.parametrize("path", source_files(), ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_wall_clock_access(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    offenders = [
        (i, line)
        for i, line in enumerate(text.splitlines(), start=1)
        if FORBIDDEN.search(line) and not line.lstrip().startswith("#")
    ]
    assert not offenders, (
        f"{path.relative_to(REPO_ROOT)} touches the wall clock:\n"
        + "\n".join(f"  line {i}: {line.strip()}" for i, line in offenders)
        + "\n\nEverything in harness/ and report/ takes time from an injected Clock. "
        "A direct wall-clock call couples the model to real time, which makes a "
        "time-compressed run a different experiment from a real-time one -- and "
        "turns --fast from a shortcut into a lie. If this module genuinely needs "
        "real time, it belongs in the ALLOWED set with a reason."
    )


def test_the_guard_can_actually_fail() -> None:
    """A guard nobody has watched fail is decoration."""
    assert FORBIDDEN.search("elapsed = time.time() - start")
    assert FORBIDDEN.search("time.sleep(1)")
    assert FORBIDDEN.search("stamp = datetime.now()")
    assert not FORBIDDEN.search("self._clock.now()")
    assert not FORBIDDEN.search("ctx.clock.sleep(dt)")


def test_allowed_files_are_real() -> None:
    """An exemption for a file that no longer exists is an exemption nobody is checking."""
    for path in ALLOWED:
        if not path.exists():
            pytest.skip(f"{path.name} not yet written")
