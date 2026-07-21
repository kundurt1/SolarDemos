"""Reading the criteria lock.

The lock is the repo's memory of what every procedure version's bar was, written
at the moment that version was committed. Everything else -- the documents, the
classes, the reports -- can be rewritten by anyone with an editor. The lock can
too, but not without a test failing and git noticing, and that is the whole
mechanism.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = REPO_ROOT / "procedures" / "CRITERIA_LOCK.json"


@dataclass(frozen=True, slots=True)
class LockEntry:
    procedure_id: str
    version: str
    criteria_digest: str
    criteria_ids: tuple[str, ...]
    first_committed: str
    rationale: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.procedure_id, self.version)


def load_lock(path: Path | None = None) -> list[LockEntry]:
    data = json.loads((path or LOCK_PATH).read_text(encoding="utf-8"))
    if data.get("lock_version") != 1:
        raise ValueError(f"unsupported lock_version {data.get('lock_version')!r}")
    return [
        LockEntry(
            procedure_id=e["procedure_id"],
            version=e["version"],
            criteria_digest=e["criteria_digest"],
            criteria_ids=tuple(e["criteria_ids"]),
            first_committed=e["first_committed"],
            rationale=e["rationale"],
        )
        for e in data["entries"]
    ]


def known_digests(path: Path | None = None) -> set[str]:
    """Every criteria digest this repo has ever committed to.

    A report whose digest is not in here was judged against a bar that no
    procedure version ever declared.
    """
    return {e.criteria_digest for e in load_lock(path)}
