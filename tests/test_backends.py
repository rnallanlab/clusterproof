from __future__ import annotations

import subprocess

import pytest

from clusterproof.backends import (
    QUERY_FIELDS,
    BackendError,
    KernelLogUnavailable,
    parse_nvidia_smi_csv,
)
from clusterproof.backends.fake import FakeBackend, available_scenarios
from clusterproof.backends.real import NvidiaSmiBackend

ROW = "0, NVIDIA H100 80GB HBM3, GPU-abc, 00000000:18:00.0, 550.54.15, 41, 71.2, 700.00, Not Active, Active, 0"


def test_parse_row() -> None:
    [gpu] = parse_nvidia_smi_csv(ROW)
    assert gpu.index == 0
    assert gpu.name == "NVIDIA H100 80GB HBM3"
    assert gpu.temperature_c == 41
    assert gpu.power_limit_w == 700
    assert gpu.hw_thermal_slowdown is False
    assert gpu.sw_thermal_slowdown is True
    assert gpu.ecc_uncorrected == 0


def test_parse_not_reported_fields_become_none() -> None:
    row = "1, NVIDIA H100, GPU-x, 00000000:2A:00.0, 550.54.15, [N/A], [N/A], [Not Supported], [N/A], [N/A], [N/A]"
    [gpu] = parse_nvidia_smi_csv(row)
    assert gpu.temperature_c is None
    assert gpu.power_limit_w is None
    assert gpu.hw_thermal_slowdown is None
    assert gpu.ecc_uncorrected is None


def test_parse_skips_comments_and_blank_lines() -> None:
    assert len(parse_nvidia_smi_csv(f"# note\n\n{ROW}\n")) == 1


def test_parse_rejects_wrong_column_count() -> None:
    with pytest.raises(BackendError, match="Expected 11 columns"):
        parse_nvidia_smi_csv("0, NVIDIA H100, GPU-x")


@pytest.mark.parametrize("scenario", available_scenarios())
def test_every_fixture_parses(scenario: str) -> None:
    gpus = FakeBackend(scenario).list_gpus()
    assert gpus, f"{scenario} produced no GPUs"


def test_fake_backend_rejects_unknown_scenario() -> None:
    with pytest.raises(BackendError, match="Unknown scenario"):
        FakeBackend("no-such-scenario")


def _stub_nvidia_smi(
    monkeypatch: pytest.MonkeyPatch, returncode: int, stdout: str, stderr: str = ""
) -> list[list[str]]:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    monkeypatch.setattr("clusterproof.backends.real.shutil.which", lambda _: "/usr/bin/nvidia-smi")
    monkeypatch.setattr("clusterproof.backends.real.subprocess.run", fake_run)
    return calls


def test_real_backend_parses_nvidia_smi_output(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_nvidia_smi(monkeypatch, 0, ROW + "\n")
    [gpu] = NvidiaSmiBackend().list_gpus()
    assert gpu.uuid == "GPU-abc"
    assert calls[0][1] == f"--query-gpu={','.join(QUERY_FIELDS)}"


def test_real_backend_reports_nvidia_smi_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_nvidia_smi(monkeypatch, 9, "", "NVIDIA-SMI has failed")
    with pytest.raises(BackendError, match="NVIDIA-SMI has failed"):
        NvidiaSmiBackend().list_gpus()


def test_real_backend_without_nvidia_smi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("clusterproof.backends.real.shutil.which", lambda _: None)
    with pytest.raises(BackendError, match="not installed"):
        NvidiaSmiBackend().list_gpus()


def test_parse_reads_pci_bus_id() -> None:
    [gpu] = parse_nvidia_smi_csv(ROW)
    assert gpu.pci_bus_id == "00000000:18:00.0"


def test_real_kernel_log_falls_back_to_journalctl(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "dmesg":
            return subprocess.CompletedProcess(cmd, 1, "", "dmesg: read kernel buffer failed")
        return subprocess.CompletedProcess(cmd, 0, "kernel: hello\n", "")

    monkeypatch.setattr("clusterproof.backends.real.shutil.which", lambda c: f"/usr/bin/{c}")
    monkeypatch.setattr("clusterproof.backends.real.subprocess.run", fake_run)
    assert NvidiaSmiBackend().read_kernel_log() == "kernel: hello\n"


def test_real_kernel_log_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, "", "permission denied")

    monkeypatch.setattr("clusterproof.backends.real.shutil.which", lambda c: f"/usr/bin/{c}")
    monkeypatch.setattr("clusterproof.backends.real.subprocess.run", fake_run)
    with pytest.raises(KernelLogUnavailable):
        NvidiaSmiBackend().read_kernel_log()


def test_fake_kernel_log() -> None:
    assert FakeBackend("healthy").read_kernel_log() == ""
    assert "Xid" in FakeBackend("xid_fell_off_bus").read_kernel_log()
    with pytest.raises(KernelLogUnavailable):
        FakeBackend("unsupported_fields").read_kernel_log()
