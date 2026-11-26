"""Result types shared by every backend, plugin and report.

Every check emits the same structured result, whatever backend produced the data,
so a report built from fake data looks exactly like one built from a real cluster.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, computed_field


class Status(StrEnum):
    """How sure we are that a finding is a real problem."""

    CONFIRMED = "confirmed"  # measured directly and outside the profile's limits
    LIKELY = "likely"  # indirect signal that points at a problem
    OPEN = "open"  # could not be checked; a human needs to look


STATUS_ORDER = {Status.CONFIRMED: 0, Status.LIKELY: 1, Status.OPEN: 2}


class Verdict(StrEnum):
    PASS = "pass"  # no findings
    REVIEW = "review"  # only likely or open findings
    FAIL = "fail"  # at least one confirmed finding


class GpuSample(BaseModel):
    """One GPU as reported by a backend. None means the backend did not report the field."""

    index: int
    name: str
    uuid: str
    pci_bus_id: str
    driver_version: str
    temperature_c: float | None = None
    power_draw_w: float | None = None
    power_limit_w: float | None = None
    hw_thermal_slowdown: bool | None = None
    sw_thermal_slowdown: bool | None = None
    ecc_uncorrected: int | None = None


class Finding(BaseModel):
    check: str
    status: Status
    title: str
    node: str
    gpu_index: int | None = None
    evidence: list[str] = Field(default_factory=list)
    next_step: str


class CheckOutcome(BaseModel):
    """One row in the 'what we checked' list, pass or not."""

    check: str
    description: str
    passed: bool


def _verdict(findings: list[Finding]) -> Verdict:
    if any(f.status is Status.CONFIRMED for f in findings):
        return Verdict.FAIL
    if findings:
        return Verdict.REVIEW
    return Verdict.PASS


def _sort_key(f: Finding) -> tuple[int, str, int]:
    return (STATUS_ORDER[f.status], f.node, f.gpu_index if f.gpu_index is not None else -1)


class NodeReport(BaseModel):
    node: str
    scenario: str | None = None  # fake backend only
    gpus: list[GpuSample]
    checks: list[CheckOutcome]
    findings: list[Finding]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> Verdict:
        return _verdict(self.findings)

    def count(self, status: Status) -> int:
        return sum(1 for f in self.findings if f.status is status)


class ClusterReport(BaseModel):
    """One run: every node's results plus checks that compare nodes with each other."""

    name: str  # cluster name, or the node name for a single-node run
    backend: str
    simulated: bool
    profile: str
    started_at: datetime
    nodes: list[NodeReport]
    cluster_checks: list[CheckOutcome] = Field(default_factory=list)
    cluster_findings: list[Finding] = Field(default_factory=list)

    @property
    def findings(self) -> list[Finding]:
        return [f for n in self.nodes for f in n.findings] + self.cluster_findings

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> Verdict:
        return _verdict(self.findings)

    @property
    def gpu_count(self) -> int:
        return sum(len(n.gpus) for n in self.nodes)

    def count(self, status: Status) -> int:
        return sum(1 for f in self.findings if f.status is status)

    def sorted_findings(self) -> list[Finding]:
        return sorted(self.findings, key=_sort_key)

    def check_summary(self) -> list[tuple[CheckOutcome, list[str]]]:
        """Each check once, with the nodes where it had findings (cluster checks: 'cluster')."""
        rows: dict[str, tuple[CheckOutcome, list[str]]] = {}
        for n in self.nodes:
            for c in n.checks:
                outcome, failed = rows.setdefault(c.check, (c, []))
                if not c.passed:
                    failed.append(n.node)
        for c in self.cluster_checks:
            rows[c.check] = (c, [] if c.passed else ["cluster"])
        return list(rows.values())
