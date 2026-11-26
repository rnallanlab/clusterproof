"""Each scenario plants a fault from the build plan's fault library; the report must name
the right check, the right GPU and the right confidence."""

from __future__ import annotations

import pytest

from clusterproof.models import Status, Verdict
from tests.conftest import run_scenario

C, L, OP = Status.CONFIRMED, Status.LIKELY, Status.OPEN

EXPECTED: dict[str, tuple[Verdict, set[tuple[str, Status, int | None]]]] = {
    "healthy": (Verdict.PASS, set()),
    "missing_gpu": (Verdict.FAIL, {("gpu-count", C, None)}),  # F2
    "driver_mismatch": (Verdict.FAIL, {("driver", C, None)}),  # F1
    "ecc_error": (Verdict.FAIL, {("ecc", C, 2)}),  # F4
    "thermal_throttle": (Verdict.FAIL, {("thermal", C, 3), ("thermal", L, 5)}),  # F5
    "low_power_cap": (Verdict.FAIL, {("power-cap", C, i) for i in range(4)}),  # F6
    "unsupported_fields": (
        Verdict.REVIEW,
        {("thermal", OP, 1), ("ecc", OP, 1), ("xid", OP, None)},  # kernel log unreadable
    ),
    "xid_fell_off_bus": (Verdict.FAIL, {("gpu-count", C, None), ("xid", C, None)}),  # F3
    "demo": (
        Verdict.FAIL,
        {
            ("ecc", C, 2),
            ("thermal", C, 3),
            ("power-cap", C, 6),
            ("thermal", L, 5),
            ("ecc", OP, 7),
            ("xid", L, 1),
        },
    ),
}


@pytest.mark.parametrize("scenario", sorted(EXPECTED))
def test_scenario_findings(scenario: str) -> None:
    verdict, expected = EXPECTED[scenario]
    report = run_scenario(scenario)
    got = {(f.check, f.status, f.gpu_index) for f in report.findings}
    assert got == expected
    assert report.verdict is verdict


@pytest.mark.parametrize("scenario", sorted(EXPECTED))
def test_every_finding_has_evidence_and_next_step(scenario: str) -> None:
    for f in run_scenario(scenario).findings:
        assert f.evidence, f"{f.title} has no evidence"
        assert f.next_step.strip(), f"{f.title} has no next step"


def test_missing_gpu_names_the_missing_index() -> None:
    [finding] = run_scenario("missing_gpu").findings
    assert "7 of 8" in finding.title
    assert any("Not visible: GPU 6" in e for e in finding.evidence)


def test_check_outcomes_cover_every_check() -> None:
    report = run_scenario("ecc_error")
    outcomes = {c.check: c.passed for c in report.nodes[0].checks}
    assert outcomes == {
        "gpu-count": True,
        "driver": True,
        "ecc": False,
        "thermal": True,
        "power-cap": True,
        "xid": True,
    }


def test_findings_sorted_confirmed_first() -> None:
    statuses = [f.status for f in run_scenario("demo").sorted_findings()]
    assert statuses == sorted(statuses, key=[C, L, OP].index)
