"""Hardware profiles: the expected values a node is checked against.

Thresholds live in YAML, not code, so they are easy to review and change.
"""

from __future__ import annotations

from importlib import resources

import yaml
from pydantic import BaseModel


class Profile(BaseModel):
    name: str
    description: str
    gpu_count: int
    gpu_model_contains: str
    # None = don't pin a version; the cluster inventory check then requires all nodes to match.
    driver_version: str | None = None
    max_temperature_c: float
    min_power_limit_w: float


def available_profiles() -> list[str]:
    files = resources.files("clusterproof") / "profiles"
    return sorted(p.name.removesuffix(".yaml") for p in files.iterdir() if p.name.endswith(".yaml"))


def load_profile(name: str) -> Profile:
    path = resources.files("clusterproof") / "profiles" / f"{name}.yaml"
    if not path.is_file():
        raise ValueError(f"Unknown profile '{name}'. Available: {', '.join(available_profiles())}")
    return Profile.model_validate(yaml.safe_load(path.read_text()))
