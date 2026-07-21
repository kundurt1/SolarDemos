"""Every experiment writes config + metrics + git SHA to a timestamped run dir.

This is a project convention (see CLAUDE.md "Conventions"): reproducibility
requires knowing exactly what code and config produced a given result.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


def git_sha() -> str:
    """Best-effort short git SHA of the current tree; 'nogit' if unavailable."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if out.returncode == 0:
            sha = out.stdout.strip()
            dirty = subprocess.run(
                ["git", "status", "--porcelain"], capture_output=True, text=True, timeout=5
            )
            if dirty.returncode == 0 and dirty.stdout.strip():
                sha += "-dirty"
            return sha
    except (OSError, subprocess.SubprocessError):
        pass
    return "nogit"


def make_run_dir(base: str | Path, name: str, timestamp: str) -> Path:
    """Create `base/{timestamp}_{name}/` and return its path.

    `timestamp` is passed in (rather than computed here with time.time()) so
    callers stay deterministic/testable; CLI entry points supply it.
    """
    run_dir = Path(base) / f"{timestamp}_{name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def write_run_manifest(
    run_dir: str | Path,
    config: dict[str, Any],
    metrics: dict[str, Any] | None = None,
) -> None:
    """Write config.json (+ metrics.json if given) + git_sha.txt into run_dir."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.json").write_text(json.dumps(config, indent=2, default=str))
    if metrics is not None:
        (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    (run_dir / "git_sha.txt").write_text(git_sha() + "\n")
