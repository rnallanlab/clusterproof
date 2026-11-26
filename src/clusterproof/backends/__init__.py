"""Backends: where GPU data comes from.

Plugins only talk to the GpuBackend interface, so the same check code runs against
real nvidia-smi on a GPU node or against canned output on a laptop with no GPU.
"""

from __future__ import annotations

import csv
import io
from typing import Protocol

from clusterproof.models import GpuSample

# The nvidia-smi fields we ask for, in order. The fake backend's fixtures use the same order.
QUERY_FIELDS = [
    "index",
    "name",
    "uuid",
    "pci.bus_id",
    "driver_version",
    "temperature.gpu",
    "power.draw",
    "power.limit",
    "clocks_throttle_reasons.hw_thermal_slowdown",
    "clocks_throttle_reasons.sw_thermal_slowdown",
    "ecc.errors.uncorrected.volatile.total",
]

_MISSING = {"", "[N/A]", "N/A", "[Not Supported]", "[Unknown Error]"}


class BackendError(RuntimeError):
    """The backend could not produce GPU data at all."""


class KernelLogUnavailable(BackendError):
    """The kernel log could not be read (often a permissions problem). Checks that need it stay open."""


class GpuBackend(Protocol):
    name: str
    simulated: bool

    def list_gpus(self) -> list[GpuSample]: ...

    def read_kernel_log(self) -> str:
        """Kernel messages since boot, as `dmesg` prints them. Raises KernelLogUnavailable."""
        ...


def _num(value: str) -> float | None:
    return None if value in _MISSING else float(value)


def _active(value: str) -> bool | None:
    if value in _MISSING:
        return None
    return value.strip().lower() == "active"


def parse_nvidia_smi_csv(text: str) -> list[GpuSample]:
    """Parse `nvidia-smi --query-gpu=<QUERY_FIELDS> --format=csv,noheader,nounits` output."""
    gpus: list[GpuSample] = []
    for row in csv.reader(io.StringIO(text), skipinitialspace=True):
        if not row or row[0].startswith("#"):
            continue
        if len(row) != len(QUERY_FIELDS):
            raise BackendError(
                f"Expected {len(QUERY_FIELDS)} columns from nvidia-smi, got {len(row)}: {row}"
            )
        v = dict(zip(QUERY_FIELDS, (c.strip() for c in row), strict=True))
        ecc = _num(v["ecc.errors.uncorrected.volatile.total"])
        gpus.append(
            GpuSample(
                index=int(v["index"]),
                name=v["name"],
                uuid=v["uuid"],
                pci_bus_id=v["pci.bus_id"],
                driver_version=v["driver_version"],
                temperature_c=_num(v["temperature.gpu"]),
                power_draw_w=_num(v["power.draw"]),
                power_limit_w=_num(v["power.limit"]),
                hw_thermal_slowdown=_active(v["clocks_throttle_reasons.hw_thermal_slowdown"]),
                sw_thermal_slowdown=_active(v["clocks_throttle_reasons.sw_thermal_slowdown"]),
                ecc_uncorrected=None if ecc is None else int(ecc),
            )
        )
    return gpus
