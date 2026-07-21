"""Loading bench scenarios from TOML.

Profiles are data, not code, and they are hashed into the report. That is what
makes "reproduce with seed 0x2f1a on marginal-supply" a real instruction rather
than a hope: the profile SHA in the report says which marginal-supply you meant.
"""

from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path
from typing import Any

from harness.sim.models import (
    CurrentModel,
    LinkModel,
    SimProfile,
    SupplyModel,
    ThermalModel,
    WatchdogModel,
)

PROFILE_DIR = Path(__file__).resolve().parent / "profiles"


class ProfileError(ValueError):
    pass


def profile_path(name: str) -> Path:
    return PROFILE_DIR / f"{name}.toml"


def available() -> list[str]:
    return sorted(p.stem for p in PROFILE_DIR.glob("*.toml"))


def profile_sha(name: str) -> str:
    """SHA-256 of the profile file as committed. Goes in the report."""
    raw = profile_path(name).read_bytes()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    section = data.get(key, {})
    if not isinstance(section, dict):
        raise ProfileError(f"[{key}] must be a table")
    return section


def load_profile(name: str) -> SimProfile:
    path = profile_path(name)
    if not path.exists():
        raise ProfileError(f"unknown sim profile {name!r}; available: {', '.join(available())}")

    data = tomllib.loads(path.read_text(encoding="utf-8"))

    try:
        return SimProfile(
            name=name,
            description=data["description"],
            firmware_version=data["firmware_version"],
            model=data.get("model", "TLM-1"),
            default_channel=data.get("default_channel", 11),
            configured_channel=data.get("configured_channel", 42),
            link=LinkModel(**_section(data, "link")),
            supply=SupplyModel(**_section(data, "supply")),
            thermal=ThermalModel(**_section(data, "thermal")),
            watchdog=WatchdogModel(**_section(data, "watchdog")),
            current=CurrentModel(**_section(data, "current")),
        )
    except KeyError as e:
        raise ProfileError(f"profile {name!r} is missing required key {e}") from None
    except TypeError as e:
        raise ProfileError(f"profile {name!r} has an invalid key: {e}") from None


def firmware_sha(profile: SimProfile) -> str:
    """A simulated firmware "SHA".

    Deliberately derived from the model version and profile rather than a build.
    It is honest about being simulated everywhere it appears -- the report labels
    it firmware_kind=simulated -- because a fake build hash in a provenance field
    is precisely the kind of thing this repo exists to refuse.
    """
    material = f"simulated:{profile.firmware_version}:{profile_sha(profile.name)}"
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()
