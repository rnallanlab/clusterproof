"""Fake backend: returns canned nvidia-smi output, so everything runs with no GPU.

Each scenario is one CSV file in fixtures/nvidia_smi/, written in exactly the format
the real nvidia-smi query produces, plus an optional kernel log in
fixtures/kernel_log/<scenario>.log (no file means a clean log). Scenarios plant faults
from the build plan's fault library.
"""

from __future__ import annotations

from importlib import resources

import yaml
from pydantic import BaseModel

from clusterproof.backends import BackendError, KernelLogUnavailable, parse_nvidia_smi_csv
from clusterproof.models import GpuSample

_FIXTURES = resources.files("clusterproof") / "fixtures" / "nvidia_smi"
_KERNEL_LOGS = resources.files("clusterproof") / "fixtures" / "kernel_log"
_CLUSTERS = resources.files("clusterproof") / "fixtures" / "clusters"
# A kernel-log fixture containing only this line simulates a log the backend cannot read.
UNAVAILABLE_MARKER = "#UNAVAILABLE"


def available_scenarios() -> list[str]:
    return sorted(
        p.name.removesuffix(".csv") for p in _FIXTURES.iterdir() if p.name.endswith(".csv")
    )


class FakeBackend:
    name = "fake"
    simulated = True

    def __init__(self, scenario: str = "healthy") -> None:
        if scenario not in available_scenarios():
            raise BackendError(
                f"Unknown scenario '{scenario}'. Available: {', '.join(available_scenarios())}"
            )
        self.scenario = scenario

    def list_gpus(self) -> list[GpuSample]:
        return parse_nvidia_smi_csv((_FIXTURES / f"{self.scenario}.csv").read_text())

    def read_kernel_log(self) -> str:
        log = _KERNEL_LOGS / f"{self.scenario}.log"
        text = log.read_text() if log.is_file() else ""
        if text.strip() == UNAVAILABLE_MARKER:
            raise KernelLogUnavailable("Simulated: kernel log not readable.")
        return text


class FakeCluster(BaseModel):
    """A simulated cluster: node names mapped to per-node scenarios."""

    name: str
    description: str
    nodes: dict[str, str]

    def backends(self) -> list[tuple[str, FakeBackend]]:
        return [(node, FakeBackend(scenario)) for node, scenario in self.nodes.items()]


def available_clusters() -> list[str]:
    return sorted(
        p.name.removesuffix(".yaml") for p in _CLUSTERS.iterdir() if p.name.endswith(".yaml")
    )


def load_cluster(name: str) -> FakeCluster:
    path = _CLUSTERS / f"{name}.yaml"
    if not path.is_file():
        raise BackendError(
            f"Unknown cluster '{name}'. Available: {', '.join(available_clusters())}"
        )
    return FakeCluster.model_validate({"name": name, **yaml.safe_load(path.read_text())})
