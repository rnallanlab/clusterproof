"""Xid plugin: finds GPU hardware errors the NVIDIA driver wrote to the kernel log.

Covers fault F3 (Xid 79, GPU fell off the bus) and the other hardware Xids in
catalog/xid.yaml. The kernel log names GPUs by PCI bus address, so findings are matched
to GPU indexes through nvidia-smi's pci.bus_id. A GPU that fell off the bus is often
missing from nvidia-smi, so its finding names the PCI address instead.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import cache
from importlib import resources

import yaml
from pydantic import BaseModel

from clusterproof.models import Finding, GpuSample, Status
from clusterproof.plugins import CheckResult, result

CHECK = "xid"
DESCRIPTION = "No GPU hardware errors (Xid) in the kernel log since boot"

# Example: "[ 8123.004211] NVRM: Xid (PCI:0000:9a:00): 79, pid=2207, GPU has fallen off the bus."
_XID_LINE = re.compile(
    r"NVRM: Xid \(PCI:(?P<bus>[0-9A-Fa-f]+:[0-9A-Fa-f]{2}:[0-9A-Fa-f]{2})(?:\.\d)?\):\s*(?P<code>\d+)"
)


class XidCode(BaseModel):
    meaning: str
    status: Status
    next_step: str


class XidCatalog(BaseModel):
    codes: dict[int, XidCode]
    application_codes: list[int]


class XidEvent(BaseModel):
    bus: tuple[int, int, int]
    pci_address: str
    code: int
    line: str


@cache
def load_catalog() -> XidCatalog:
    path = resources.files("clusterproof") / "catalog" / "xid.yaml"
    return XidCatalog.model_validate(yaml.safe_load(path.read_text()))


def bus_key(address: str) -> tuple[int, int, int]:
    """Normalise '00000000:9A:00.0' (nvidia-smi) and '0000:9a:00' (kernel log) to one key."""
    domain, bus, device = address.split(".")[0].split(":")[-3:]
    return int(domain, 16), int(bus, 16), int(device, 16)


def parse_xid_events(kernel_log: str) -> list[XidEvent]:
    events = []
    for line in kernel_log.splitlines():
        m = _XID_LINE.search(line)
        if m:
            events.append(
                XidEvent(
                    bus=bus_key(m["bus"]),
                    pci_address=m["bus"].lower(),
                    code=int(m["code"]),
                    line=line.strip()[:200],
                )
            )
    return events


def check_xid(node: str, gpus: list[GpuSample], kernel_log: str | None) -> CheckResult:
    """kernel_log is None when the backend could not read it."""
    if kernel_log is None:
        return result(
            CHECK,
            DESCRIPTION,
            [
                Finding(
                    check=CHECK,
                    status=Status.OPEN,
                    title="Kernel log not readable: GPU hardware errors (Xid) not checked",
                    node=node,
                    evidence=["Neither dmesg nor journalctl could read the kernel log"],
                    next_step="Re-run as root or as a member of the adm group.",
                )
            ],
        )

    catalog = load_catalog()
    by_bus = {bus_key(g.pci_bus_id): g for g in gpus}
    events = [e for e in parse_xid_events(kernel_log) if e.code not in catalog.application_codes]
    counts = Counter((e.bus, e.code) for e in events)
    first: dict[tuple[tuple[int, int, int], int], XidEvent] = {}
    for e in events:
        first.setdefault((e.bus, e.code), e)

    findings = []
    for (bus, code), n in counts.items():
        event = first[(bus, code)]
        gpu = by_bus.get(bus)
        where = f"GPU {gpu.index}" if gpu else f"GPU at PCI {event.pci_address}"
        times = "once" if n == 1 else f"{n} times"
        known = catalog.codes.get(code)
        evidence = [f"Xid {code} logged {times} since boot", f"First: {event.line}"]
        if gpu:
            evidence.append(f"GPU UUID {gpu.uuid}, PCI {gpu.pci_bus_id}")
        else:
            evidence.append("This PCI address is not in nvidia-smi's GPU list")
        if known:
            findings.append(
                Finding(
                    check=CHECK,
                    status=known.status,
                    title=f"{where}: {known.meaning} (Xid {code})",
                    node=node,
                    gpu_index=gpu.index if gpu else None,
                    evidence=evidence,
                    next_step=known.next_step,
                )
            )
        else:
            findings.append(
                Finding(
                    check=CHECK,
                    status=Status.OPEN,
                    title=f"{where}: unrecognised Xid {code}",
                    node=node,
                    gpu_index=gpu.index if gpu else None,
                    evidence=evidence,
                    next_step="Look up this code in NVIDIA's Xid reference and decide whether the GPU needs attention.",
                )
            )
    return result(CHECK, DESCRIPTION, findings)
