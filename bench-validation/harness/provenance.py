"""Where a run came from.

One of two modules allowed to touch the wall clock (see
``tests/test_no_wall_clock.py``). A report's timestamp must be the real one --
that is the whole point of a timestamp -- so this module is exempt and the
simulator is not.

Invariant #2: a report without provenance is worthless. Everything here exists
so that someone who doubts a number can find out exactly what produced it.
"""

from __future__ import annotations

import platform
import socket
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, slots=True)
class HarnessProvenance:
    git_sha: str
    tree_clean: bool
    python_version: str
    platform: str
    host: str


def _git(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def harness_git_sha() -> str:
    return _git("rev-parse", "HEAD") or "unknown"


def harness_tree_clean() -> bool:
    """False if the working tree has uncommitted changes.

    A dirty-tree run is not evidence: nobody can check out the code that
    produced it. The report says so rather than quietly implying otherwise.
    """
    status = _git("status", "--porcelain")
    if status is None:
        return False
    return status == ""


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_stamp() -> str:
    """Compact UTC stamp for run IDs: 20260714T163105Z."""
    return utc_now().strftime("%Y%m%dT%H%M%SZ")


def collect() -> HarnessProvenance:
    return HarnessProvenance(
        git_sha=harness_git_sha(),
        tree_clean=harness_tree_clean(),
        python_version=sys.version.split()[0],
        platform=platform.platform(),
        host=socket.gethostname(),
    )
