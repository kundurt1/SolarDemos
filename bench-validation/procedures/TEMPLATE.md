---
id: TP-XXX
version: "1.0"
title: Short title — what is being measured
criteria_digest: sha256:0000000000000000000000000000000000000000000000000000000000000000
supersedes: null
---

# TP-XXX — Title

> Copy this file to start a new procedure. Every section below is required and
> they appear in this order in every procedure. The order is not decoration: it
> forces you to state what you are measuring and what would count as a failure
> *before* you describe how to get a number, which is the only sequence in which
> a pass/fail bar means anything.

## 1. Purpose

What question does this procedure answer, and why does anyone care? One
paragraph. If you cannot say why a race engineer would want to know, the
procedure probably should not exist.

## 2. Equipment

Everything needed, including the harness capabilities the procedure requires.
List part numbers or capability protocols, not "a laptop".

## 3. Setup

The physical and logical starting state. Written so that someone who has never
run this procedure can reach the same starting point.

## 4. Steps

Numbered, human-executable. Someone with the equipment and no access to this
repo's code should be able to follow these and get a comparable number. The
harness automates these steps; it does not replace them.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result — if a criterion
turns out to be wrong, that is a new version of this procedure with a rationale
in git history, and the old version's reports stand as they were judged.

The prose and the machine expression below are two statements of the same bar. A
reviewer agrees once that they say the same thing; after that the digest in the
front matter freezes both.

<!-- BEGIN GENERATED CRITERIA — edit the procedure class, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

Exactly what the report will contain. Raw counters, not just derived figures —
someone who disagrees with your arithmetic must be able to redo it from what you
recorded.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
