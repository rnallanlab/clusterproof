from __future__ import annotations

from pathlib import Path

from clusterproof.models import Finding, Status
from clusterproof.report import codeify, headline, render_html, write_html
from tests.conftest import run_scenario


def test_healthy_report_says_pass() -> None:
    html = render_html(run_scenario("healthy"))
    assert ">PASS<" in html
    assert "Ready: all 8 GPUs passed every check." in html
    assert "No findings." in html


def test_failing_report_leads_with_verdict_and_lists_findings() -> None:
    report = run_scenario("demo")
    html = render_html(report)
    assert ">FAIL<" in html
    assert html.index(">FAIL<") < html.index("<h2>Findings</h2>")
    for f in report.findings:
        assert f.title in html


def test_simulated_data_is_labelled() -> None:
    html = render_html(run_scenario("healthy"))
    assert "Simulated data: healthy" in html
    assert "says nothing about real hardware" in html


def test_headline_counts() -> None:
    assert headline(run_scenario("demo")).startswith("Not ready: 3 confirmed problems")
    assert headline(run_scenario("ecc_error")).startswith("Not ready: 1 confirmed problem must")
    assert headline(run_scenario("unsupported_fields")).startswith("Usable, but review")


def test_text_from_the_cluster_is_escaped() -> None:
    report = run_scenario("healthy")
    report.cluster_findings.append(
        Finding(
            check="x",
            status=Status.OPEN,
            title="<script>alert(1)</script>",
            node="n",
            next_step="run `<b>`",
        )
    )
    html = render_html(report)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "<code>&lt;b&gt;</code>" in html


def test_codeify() -> None:
    assert str(codeify("run `nvidia-smi -q` now")) == "run <code>nvidia-smi -q</code> now"


def test_write_html(tmp_path: Path) -> None:
    path = write_html(run_scenario("healthy"), tmp_path / "out")
    assert path.parent == tmp_path / "out"
    assert path.name.startswith("clusterproof-localhost-") and path.suffix == ".html"
    assert ">PASS<" in path.read_text()
