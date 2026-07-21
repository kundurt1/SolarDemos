"""Invariant #1: pass/fail criteria are never edited to match a result.

This is the most important test in the repo. Everything else here measures a
device; this measures us.

The rule it enforces: once (procedure, version) is committed with a digest, that
digest is what that version means, forever. Changing a threshold, reordering
criteria, rewording a statement, adding or removing a criterion -- all of these
change the digest, and all of them are caught. The legal move is always a new
version with a rationale, which leaves the old version's reports standing as they
were judged.
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter

import pytest

from harness.lock import LOCK_PATH, LockEntry, load_lock
from harness.procedures import all_procedures
from harness.procedures.base import Procedure

LOCK = load_lock()
LOCK_BY_KEY: dict[tuple[str, str], LockEntry] = {e.key: e for e in LOCK}


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_live_procedure_is_locked(proc: type[Procedure]) -> None:
    """Every procedure's current version must have a lock entry."""
    key = (proc.id, proc.version)
    assert key in LOCK_BY_KEY, (
        f"{proc.id} v{proc.version} has no entry in procedures/CRITERIA_LOCK.json.\n"
        f"A procedure version that is not locked has no committed bar, so any result "
        f"it produces is unfalsifiable. Append an entry with a rationale."
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_criteria_digest_unchanged(proc: type[Procedure]) -> None:
    """The bar declared in code must still be the bar that was locked.

    If this fails, you changed a criterion in place. That is the one thing this
    repo exists to make impossible.
    """
    entry = LOCK_BY_KEY.get((proc.id, proc.version))
    if entry is None:
        pytest.skip("covered by test_live_procedure_is_locked")

    actual = proc.criteria_digest()
    assert actual == entry.criteria_digest, (
        f"\n{proc.id} v{proc.version} criteria digest changed.\n"
        f"  locked: {entry.criteria_digest}\n"
        f"  code:   {actual}\n\n"
        f"Invariant #1: pass/fail criteria are written before the test runs and are "
        f"never edited to match a result.\n\n"
        f"If the criteria were wrong, that is a new revision, not an edit. Bump "
        f"{proc.id} to a new version, append a lock entry with a written rationale, "
        f"and run `python -m harness.tools.sync --write`. The v{proc.version} reports "
        f"in reports/ stay as they were judged.\n"
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_locked_criterion_ids_unchanged(proc: type[Procedure]) -> None:
    """Criterion IDs within a version are immutable, and the set never shrinks."""
    entry = LOCK_BY_KEY.get((proc.id, proc.version))
    if entry is None:
        pytest.skip("covered by test_live_procedure_is_locked")

    assert proc.criterion_ids() == entry.criteria_ids, (
        f"{proc.id} v{proc.version} criterion IDs changed.\n"
        f"  locked: {list(entry.criteria_ids)}\n"
        f"  code:   {list(proc.criterion_ids())}\n"
        f"A criterion ID identifies a bar in every report that ever cited it. "
        f"Reusing or renaming one silently rewrites history."
    )


def test_lock_has_no_duplicate_keys() -> None:
    """(procedure, version) identifies exactly one bar."""
    counts = Counter(e.key for e in LOCK)
    dupes = [k for k, n in counts.items() if n > 1]
    assert not dupes, (
        f"duplicate (procedure, version) entries in the lock: {dupes}. "
        f"Each version means exactly one thing."
    )


def test_lock_entries_have_rationale() -> None:
    """A version bump without a stated reason is indistinguishable from moving the bar."""
    for e in LOCK:
        assert e.rationale.strip(), (
            f"{e.procedure_id} v{e.version} has an empty rationale. "
            f"A revision whose reason is not written down cannot be told apart from "
            f"a criterion edited to match a result -- which is the thing the rationale exists "
            f"to rule out."
        )


def test_every_procedure_id_maps_to_one_procedure() -> None:
    """Procedure IDs are immutable and never reused (registry enforces; this documents)."""
    ids = [p.id for p in all_procedures()]
    assert len(ids) == len(set(ids))


def _lock_at_head() -> list[dict[str, object]] | None:
    """The lock as committed, or None if unavailable (shallow clone, no git, first commit)."""
    try:
        blob = subprocess.run(
            ["git", "show", f"HEAD:{LOCK_PATH.relative_to(LOCK_PATH.parents[1])}"],
            cwd=LOCK_PATH.parents[1],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if blob.returncode != 0:
        return None
    entries = json.loads(blob.stdout)["entries"]
    assert isinstance(entries, list)
    return entries


def test_lock_is_append_only_against_head() -> None:
    """No committed lock entry may be modified or removed by the working tree.

    The digest check above catches a criterion edited in code. This catches the
    obvious next move: editing the lock to match. Both have to be defeated for a
    bar to move silently, and both are visible in a diff.
    """
    committed = _lock_at_head()
    if committed is None:
        pytest.skip("no committed lock to compare against")

    current = {(e.procedure_id, e.version): e for e in LOCK}

    for old in committed:
        key = (str(old["procedure_id"]), str(old["version"]))
        assert key in current, (
            f"lock entry {key} was committed and is now gone. The lock is append-only: "
            f"deleting an entry erases the evidence that a bar was set before a result."
        )
        now = current[key]
        assert now.criteria_digest == old["criteria_digest"], (
            f"lock entry {key} was committed with digest {old['criteria_digest']} and now "
            f"reads {now.criteria_digest}. Entries are immutable once committed."
        )
        old_ids = old["criteria_ids"]
        assert isinstance(old_ids, list)
        assert list(now.criteria_ids) == old_ids, (
            f"lock entry {key} criterion IDs were modified after commit."
        )
