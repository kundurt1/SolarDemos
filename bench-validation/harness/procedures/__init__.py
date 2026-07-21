"""Procedures, in executable form.

Importing this package registers all six. The document in ``procedures/`` and the
class here are two views of one procedure, held together by the criteria digest.
"""

from __future__ import annotations

from harness.procedures import tp001, tp002, tp003, tp004, tp005, tp006  # noqa: F401
from harness.procedures.base import Procedure
from harness.procedures.registry import REGISTRY, all_procedures, get, register

__all__ = ["REGISTRY", "Procedure", "all_procedures", "get", "register"]
