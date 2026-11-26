"""Real backend: runs nvidia-smi and reads the kernel log on this machine."""

from __future__ import annotations

import shutil
import subprocess

from clusterproof.backends import (
    QUERY_FIELDS,
    BackendError,
    KernelLogUnavailable,
    parse_nvidia_smi_csv,
)
from clusterproof.models import GpuSample


def nvidia_smi_available() -> bool:
    return shutil.which("nvidia-smi") is not None


class NvidiaSmiBackend:
    name = "nvidia-smi"
    simulated = False

    def __init__(self, timeout_s: float = 30.0) -> None:
        self.timeout_s = timeout_s

    def list_gpus(self) -> list[GpuSample]:
        if not nvidia_smi_available():
            raise BackendError("nvidia-smi is not installed on this machine.")
        cmd = [
            "nvidia-smi",
            f"--query-gpu={','.join(QUERY_FIELDS)}",
            "--format=csv,noheader,nounits",
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout_s, check=False
            )
        except subprocess.TimeoutExpired as e:
            raise BackendError(f"nvidia-smi did not answer within {self.timeout_s:.0f}s.") from e
        if result.returncode != 0:
            raise BackendError(f"nvidia-smi failed: {result.stderr.strip() or result.stdout}")
        return parse_nvidia_smi_csv(result.stdout)

    def read_kernel_log(self) -> str:
        # dmesg is restricted to root on many distributions; journalctl -k works for the
        # adm/systemd-journal groups. Try both before giving up.
        for cmd in (["dmesg"], ["journalctl", "-k", "-b", "--no-pager", "-q"]):
            if shutil.which(cmd[0]) is None:
                continue
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=self.timeout_s, check=False
                )
            except subprocess.TimeoutExpired:
                continue
            if result.returncode == 0:
                return result.stdout
        raise KernelLogUnavailable(
            "Could not read the kernel log with dmesg or journalctl; run as root or a member "
            "of the adm group."
        )
