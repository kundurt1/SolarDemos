"""The map from a procedure ID to the code that runs it."""

from __future__ import annotations

from harness.procedures.base import Procedure

REGISTRY: dict[str, type[Procedure]] = {}


def register(cls: type[Procedure]) -> type[Procedure]:
    """Register a procedure. IDs are immutable and may not be reused."""
    if cls.id in REGISTRY:
        existing = REGISTRY[cls.id]
        raise ValueError(
            f"procedure ID {cls.id!r} is already registered to "
            f"{existing.__module__}.{existing.__qualname__}. Procedure IDs are "
            f"immutable and never reused; use a new ID."
        )
    REGISTRY[cls.id] = cls
    return cls


def get(procedure_id: str) -> type[Procedure]:
    try:
        return REGISTRY[procedure_id]
    except KeyError:
        known = ", ".join(sorted(REGISTRY))
        raise KeyError(f"unknown procedure {procedure_id!r}; known procedures: {known}") from None


def all_procedures() -> list[type[Procedure]]:
    return [REGISTRY[k] for k in sorted(REGISTRY)]
