from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from clusterproof.cli import app

runner = CliRunner()


def _check(tmp_path: Path, *args: str) -> tuple[int, str]:
    result = runner.invoke(
        app, ["check", "--backend", "fake", "--no-open", "--out", str(tmp_path), *args]
    )
    return result.exit_code, result.output


def test_healthy_exits_zero_and_writes_report(tmp_path: Path) -> None:
    code, out = _check(tmp_path)
    assert code == 0
    assert "PASS" in out
    assert len(list(tmp_path.glob("*.html"))) == 1


def test_confirmed_problem_exits_one(tmp_path: Path) -> None:
    code, out = _check(tmp_path, "--scenario", "ecc_error")
    assert code == 1
    assert "FAIL" in out


def test_review_exits_zero(tmp_path: Path) -> None:
    code, _ = _check(tmp_path, "--scenario", "unsupported_fields")
    assert code == 0


def test_json_output(tmp_path: Path) -> None:
    code, out = _check(tmp_path, "--scenario", "demo", "--json")
    assert code == 1
    data = json.loads(out)
    assert data["simulated"] is True
    assert data["verdict"] == "fail"
    [node] = data["nodes"]
    assert len(node["gpus"]) == 8
    assert {f["status"] for f in node["findings"]} == {"confirmed", "likely", "open"}
    assert not list(tmp_path.glob("*.html"))


def test_remote_node_not_supported_yet(tmp_path: Path) -> None:
    code, _ = _check(tmp_path, "--node", "gpu-node-01")
    assert code == 2


def test_unknown_scenario_and_profile(tmp_path: Path) -> None:
    assert _check(tmp_path, "--scenario", "nope")[0] == 2
    assert _check(tmp_path, "--profile", "nope")[0] == 2


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "clusterproof" in result.output


def test_simulated_cluster(tmp_path: Path) -> None:
    code, out = _check(tmp_path, "--cluster", "lab4")
    assert code == 0
    assert "4 nodes" in out and "32 GPUs" in out
    code, out = _check(tmp_path, "--cluster", "lab4_faults")
    assert code == 1
    assert "node-02" in out


def test_cluster_needs_fake_backend_for_now(tmp_path: Path) -> None:
    result = runner.invoke(app, ["check", "--cluster", "lab4", "--backend", "real", "--no-open"])
    assert result.exit_code == 2
    assert _check(tmp_path, "--cluster", "nope")[0] == 2
