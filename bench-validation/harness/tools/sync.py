"""Keep each procedure document's criteria block in step with its class.

``--check`` (what pytest runs) reports drift. ``--write`` fixes it. There is no
third option: hand-editing the generated block is caught, and hand-editing the
criteria in code without bumping the version is caught by the lock test.

This tool syncs the *presentation* of criteria. It cannot and must not be used
to change what a committed procedure version means -- that is what a version
bump plus a lock entry is for.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from harness.criteria import render_criteria_table
from harness.procedures import all_procedures
from harness.procedures.base import Procedure

BEGIN = "<!-- BEGIN GENERATED CRITERIA"
END = "<!-- END GENERATED CRITERIA -->"

_BLOCK_RE = re.compile(
    re.escape(BEGIN) + r".*?" + re.escape(END),
    re.DOTALL,
)

_FRONT_MATTER_RE = re.compile(r"\A---\n(?P<body>.*?)\n---\n", re.DOTALL)

REPO_ROOT = Path(__file__).resolve().parents[2]


def generated_block(proc: type[Procedure]) -> str:
    """The exact bytes that must appear between the markers."""
    return (
        f"{BEGIN} — edit harness/procedures/{proc.id.lower().replace('-', '')}.py, "
        f"then `python -m harness.tools.sync --write` -->\n"
        f"{render_criteria_table(proc.criteria)}\n"
        f"{END}"
    )


def front_matter_fields(text: str) -> dict[str, str]:
    m = _FRONT_MATTER_RE.match(text)
    if not m:
        return {}
    fields: dict[str, str] = {}
    for line in m.group("body").splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip().strip('"')
    return fields


def sync_document(proc: type[Procedure], *, write: bool) -> list[str]:
    """Return a list of problems. Empty means the document agrees with the code."""
    path = REPO_ROOT / proc.doc_path
    problems: list[str] = []

    if not path.exists():
        return [f"{proc.id}: document {proc.doc_path} does not exist"]

    text = path.read_text(encoding="utf-8")

    if not _BLOCK_RE.search(text):
        return [f"{proc.id}: {proc.doc_path} has no generated criteria block"]

    expected_block = generated_block(proc)
    new_text = _BLOCK_RE.sub(lambda _: expected_block, text, count=1)

    fm = front_matter_fields(new_text)
    expected_fm = {
        "id": proc.id,
        "version": proc.version,
        "criteria_digest": proc.criteria_digest(),
    }
    for key, expected in expected_fm.items():
        actual = fm.get(key)
        if actual != expected:
            if write:
                new_text = _replace_front_matter_field(new_text, key, expected)
            else:
                problems.append(
                    f"{proc.id}: front matter {key} is {actual!r}, class declares {expected!r}"
                )

    if new_text != text:
        if write:
            path.write_text(new_text, encoding="utf-8")
        elif not problems:
            problems.append(
                f"{proc.id}: generated criteria block in {proc.doc_path} does not match "
                f"the criteria declared in code"
            )

    return problems


def _replace_front_matter_field(text: str, key: str, value: str) -> str:
    m = _FRONT_MATTER_RE.match(text)
    if not m:
        return text
    body = m.group("body")
    pattern = re.compile(rf"^{re.escape(key)}:.*$", re.MULTILINE)
    quoted = f'"{value}"' if key == "version" else value
    if pattern.search(body):
        new_body = pattern.sub(f"{key}: {quoted}", body, count=1)
    else:
        new_body = f"{body}\n{key}: {quoted}"
    return text[: m.start()] + f"---\n{new_body}\n---\n" + text[m.end() :]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m harness.tools.sync",
        description="Sync procedure documents' generated criteria blocks with the code.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="report drift, change nothing")
    group.add_argument("--write", action="store_true", help="rewrite documents to match the code")
    args = parser.parse_args(argv)

    problems: list[str] = []
    for proc in all_procedures():
        problems.extend(sync_document(proc, write=args.write))

    if problems:
        for p in problems:
            print(f"drift: {p}", file=sys.stderr)
        return 1

    print("write: documents synced" if args.write else "check: documents agree with code")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
