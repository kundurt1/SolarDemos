"""The document and the code are two views of one procedure. Hold them together.

A procedure document that has drifted from the code that evaluates it is worse
than no document: it is a written pass/fail bar that is not the one being
applied. These tests make that state unreachable.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from harness.criteria import render_criteria_table
from harness.procedures import all_procedures
from harness.procedures.base import Procedure
from harness.tools.sync import (
    REPO_ROOT,
    front_matter_fields,
    generated_block,
    sync_document,
)

PROCEDURES_DIR = REPO_ROOT / "procedures"

REQUIRED_SECTIONS = [
    "## 1. Purpose",
    "## 2. Equipment",
    "## 3. Setup",
    "## 4. Steps",
    "## 5. Pass / fail criteria",
    "## 6. Data recorded",
    "## 7. Revision history",
]


def _doc(proc: type[Procedure]) -> str:
    return (REPO_ROOT / proc.doc_path).read_text(encoding="utf-8")


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_document_exists(proc: type[Procedure]) -> None:
    path = REPO_ROOT / proc.doc_path
    assert path.exists(), f"{proc.id} declares doc_path={proc.doc_path} which does not exist"


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_sections_present_and_ordered(proc: type[Procedure]) -> None:
    """The template order is load-bearing: criteria come after steps, before data.

    It forces the author to state what would count as failure before describing
    how to get a number.
    """
    text = _doc(proc)
    positions = []
    for section in REQUIRED_SECTIONS:
        idx = text.find(section)
        assert idx != -1, f"{proc.id}: missing required section {section!r}"
        positions.append(idx)
    assert positions == sorted(positions), (
        f"{proc.id}: sections are out of template order. Expected {REQUIRED_SECTIONS}"
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_generated_criteria_block_matches_code(proc: type[Procedure]) -> None:
    """Byte equality, not similarity.

    The table in the document must be exactly what the code generates. Anything
    less and a reviewer is agreeing to a bar that is not the one applied.
    """
    text = _doc(proc)
    expected = generated_block(proc)
    assert expected in text, (
        f"{proc.id}: the generated criteria block in {proc.doc_path} does not match the "
        f"criteria declared in code.\n\n"
        f"Run `python -m harness.tools.sync --write`.\n\n"
        f"If that produces a diff you did not intend, the criteria changed -- which needs "
        f"a version bump and a lock entry, not a sync.\n\n"
        f"expected block:\n{expected}"
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_front_matter_matches_class(proc: type[Procedure]) -> None:
    fm = front_matter_fields(_doc(proc))
    assert fm.get("id") == proc.id
    assert fm.get("version") == proc.version
    assert fm.get("criteria_digest") == proc.criteria_digest(), (
        f"{proc.id}: front matter digest does not match the class. The document is "
        f"advertising a bar the code does not implement."
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_every_criterion_is_visible_in_the_document(proc: type[Procedure]) -> None:
    """A criterion that is judged but not written down is not a published bar."""
    text = _doc(proc)
    for c in proc.criteria:
        assert c.id in text, f"{proc.id}: criterion {c.id} does not appear in the document"
        assert c.statement in text, (
            f"{proc.id}: criterion {c.id}'s prose statement does not appear in the document"
        )


def test_sync_check_is_clean() -> None:
    """`sync --check` must pass. This is the same gate as CI, run in-process."""
    problems: list[str] = []
    for proc in all_procedures():
        problems.extend(sync_document(proc, write=False))
    assert not problems, "procedure documents have drifted from code:\n" + "\n".join(problems)


def test_registry_and_documents_are_in_bijection() -> None:
    """No orphan documents, no undocumented procedures."""
    documented = {
        p.name for p in PROCEDURES_DIR.glob("TP-*.md")
    }
    declared = {Path(p.doc_path).name for p in all_procedures()}
    assert documented == declared, (
        f"procedures/ and the registry disagree.\n"
        f"  documents with no registered procedure: {sorted(documented - declared)}\n"
        f"  procedures with no document: {sorted(declared - documented)}"
    )


def test_template_exists_and_is_not_a_procedure() -> None:
    """TEMPLATE.md must not be mistaken for a procedure."""
    template = PROCEDURES_DIR / "TEMPLATE.md"
    assert template.exists()
    assert "TP-XXX" in template.read_text(encoding="utf-8")


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_revision_history_lists_current_version(proc: type[Procedure]) -> None:
    """The document must account for the version it claims to be."""
    text = _doc(proc)
    history = text.split("## 7. Revision history", 1)[1]
    assert re.search(rf"^\|\s*{re.escape(proc.version)}\s*\|", history, re.MULTILINE), (
        f"{proc.id}: revision history has no row for v{proc.version}. A version with no "
        f"stated reason for existing is how a bar moves without anyone noticing."
    )


@pytest.mark.parametrize("proc", all_procedures(), ids=lambda p: p.id)
def test_criteria_table_renders_deterministically(proc: type[Procedure]) -> None:
    assert render_criteria_table(proc.criteria) == render_criteria_table(proc.criteria)
