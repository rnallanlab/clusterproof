"""Test plugins. Each plugin reads data through a backend and returns outcomes and findings."""

from __future__ import annotations

from dataclasses import dataclass, field

from clusterproof.models import CheckOutcome, Finding


@dataclass
class CheckResult:
    outcome: CheckOutcome
    findings: list[Finding] = field(default_factory=list)


def result(check: str, description: str, findings: list[Finding]) -> CheckResult:
    """A check passes when it produced no findings."""
    return CheckResult(
        CheckOutcome(check=check, description=description, passed=not findings), findings
    )
