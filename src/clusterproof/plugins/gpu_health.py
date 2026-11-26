"""GPU health plugin: checks one node's GPUs against a hardware profile.

Each check maps to a fault in the build plan's fault library:
  gpu-count   -> F2 (GPU missing)
  driver      -> F1 (driver version mismatch)
  ecc         -> F4 (uncorrectable memory errors)
  thermal     -> F5 (overheating and throttling)
  power-cap   -> F6 (power limit set too low)
"""

from __future__ import annotations

from collections.abc import Callable

from clusterproof.models import Finding, GpuSample, Status
from clusterproof.plugins import CheckResult
from clusterproof.plugins import result as _result
from clusterproof.profiles import Profile

Check = Callable[[str, list[GpuSample], Profile], CheckResult]


def check_gpu_count(node: str, gpus: list[GpuSample], profile: Profile) -> CheckResult:
    desc = f"GPU count is {profile.gpu_count}"
    findings: list[Finding] = []
    if len(gpus) != profile.gpu_count:
        seen = sorted(g.index for g in gpus)
        missing = sorted(set(range(profile.gpu_count)) - set(seen))
        evidence = [
            f"nvidia-smi lists {len(gpus)} GPUs; profile {profile.name} expects {profile.gpu_count}",
            f"Visible GPU indexes: {seen or 'none'}",
        ]
        if missing:
            evidence.append(f"Not visible: GPU {', '.join(map(str, missing))}")
        findings.append(
            Finding(
                check="gpu-count",
                status=Status.CONFIRMED,
                title=f"GPU missing: {len(gpus)} of {profile.gpu_count} visible",
                node=node,
                evidence=evidence,
                next_step=(
                    "Check `dmesg` for Xid 79 (fell off the bus), then reseat or replace the GPU. "
                    "Do not schedule work on this node until all GPUs are visible."
                ),
            )
        )
    return _result("gpu-count", desc, findings)


def check_driver(node: str, gpus: list[GpuSample], profile: Profile) -> CheckResult:
    if profile.driver_version is None:
        # Not pinned: the cluster inventory check compares drivers across nodes instead.
        return _result("driver", "Driver version (not pinned by profile)", [])
    desc = f"Driver version is {profile.driver_version}"
    actual = sorted({g.driver_version for g in gpus})
    findings: list[Finding] = []
    if actual and actual != [profile.driver_version]:
        findings.append(
            Finding(
                check="driver",
                status=Status.CONFIRMED,
                title=f"Driver mismatch: {', '.join(actual)} installed, expected {profile.driver_version}",
                node=node,
                evidence=[
                    f"Installed driver version(s): {', '.join(actual)}",
                    f"Profile {profile.name} expects {profile.driver_version}",
                ],
                next_step=(
                    f"Install driver {profile.driver_version} so every node matches; mixed "
                    "drivers cause hard-to-trace failures in multi-node jobs."
                ),
            )
        )
    return _result("driver", desc, findings)


def check_ecc(node: str, gpus: list[GpuSample], profile: Profile) -> CheckResult:
    desc = "No uncorrectable memory (ECC) errors"
    findings: list[Finding] = []
    for g in gpus:
        if g.ecc_uncorrected is None:
            findings.append(
                Finding(
                    check="ecc",
                    status=Status.OPEN,
                    title=f"GPU {g.index}: memory error count not reported",
                    node=node,
                    gpu_index=g.index,
                    evidence=["nvidia-smi returned N/A for uncorrected volatile ECC errors"],
                    next_step="Check that ECC is enabled (`nvidia-smi -q -d ECC`), then re-run.",
                )
            )
        elif g.ecc_uncorrected > 0:
            findings.append(
                Finding(
                    check="ecc",
                    status=Status.CONFIRMED,
                    title=f"GPU {g.index}: {g.ecc_uncorrected} uncorrectable memory errors",
                    node=node,
                    gpu_index=g.index,
                    evidence=[
                        f"Uncorrected volatile ECC errors: {g.ecc_uncorrected} (expected 0)",
                        f"GPU UUID {g.uuid}",
                    ],
                    next_step=(
                        "Drain this GPU and open an RMA (return to vendor) with the UUID. "
                        "Uncorrectable errors corrupt results silently."
                    ),
                )
            )
    return _result("ecc", desc, findings)


def check_thermal(node: str, gpus: list[GpuSample], profile: Profile) -> CheckResult:
    limit = profile.max_temperature_c
    desc = f"Temperature at or below {limit:.0f} °C, no thermal throttling"
    findings: list[Finding] = []
    for g in gpus:
        throttling = bool(g.hw_thermal_slowdown or g.sw_thermal_slowdown)
        temp = g.temperature_c
        if temp is None and not throttling:
            findings.append(
                Finding(
                    check="thermal",
                    status=Status.OPEN,
                    title=f"GPU {g.index}: temperature not reported",
                    node=node,
                    gpu_index=g.index,
                    evidence=["nvidia-smi returned N/A for temperature.gpu"],
                    next_step="Check the GPU's sensors with `nvidia-smi -q -d TEMPERATURE`.",
                )
            )
            continue
        hot = temp is not None and temp > limit
        if not (hot or throttling):
            continue
        evidence = [
            f"Temperature: {temp:.0f} °C (limit {limit:.0f} °C)"
            if temp is not None
            else "Temperature: not reported"
        ]
        if g.hw_thermal_slowdown:
            evidence.append("Hardware thermal slowdown: active")
        if g.sw_thermal_slowdown:
            evidence.append("Software thermal slowdown: active")
        if g.power_draw_w is not None and g.power_limit_w is not None:
            evidence.append(f"Power draw {g.power_draw_w:.0f} W of {g.power_limit_w:.0f} W cap")
        if hot and throttling:
            findings.append(
                Finding(
                    check="thermal",
                    status=Status.CONFIRMED,
                    title=f"GPU {g.index}: overheating and throttling",
                    node=node,
                    gpu_index=g.index,
                    evidence=evidence,
                    next_step=(
                        "Check airflow and fans for this slot, and inlet temperature for the rack. "
                        "Throttling GPUs slow down every job they are part of."
                    ),
                )
            )
        else:
            reason = (
                "throttling below the temperature limit"
                if throttling
                else "hot, not yet throttling"
            )
            findings.append(
                Finding(
                    check="thermal",
                    status=Status.LIKELY,
                    title=f"GPU {g.index}: {reason}",
                    node=node,
                    gpu_index=g.index,
                    evidence=evidence,
                    next_step=(
                        "Run a sustained load test (gpu-burn) and watch whether this GPU "
                        "throttles; compare its airflow with its neighbours."
                    ),
                )
            )
    return _result("thermal", desc, findings)


def check_power_cap(node: str, gpus: list[GpuSample], profile: Profile) -> CheckResult:
    floor = profile.min_power_limit_w
    desc = f"Power cap at least {floor:.0f} W"
    findings: list[Finding] = []
    for g in gpus:
        if g.power_limit_w is None:
            findings.append(
                Finding(
                    check="power-cap",
                    status=Status.OPEN,
                    title=f"GPU {g.index}: power cap not reported",
                    node=node,
                    gpu_index=g.index,
                    evidence=["nvidia-smi returned N/A for power.limit"],
                    next_step="Check with `nvidia-smi -q -d POWER`.",
                )
            )
        elif g.power_limit_w < floor:
            findings.append(
                Finding(
                    check="power-cap",
                    status=Status.CONFIRMED,
                    title=f"GPU {g.index}: power cap {g.power_limit_w:.0f} W, below {floor:.0f} W spec",
                    node=node,
                    gpu_index=g.index,
                    evidence=[
                        f"power.limit = {g.power_limit_w:.0f} W; profile minimum {floor:.0f} W"
                    ],
                    next_step=(
                        f"Raise it with `nvidia-smi -i {g.index} -pl {floor:.0f}` and find what set "
                        "it low (BMC policy, startup script). A low cap quietly costs performance."
                    ),
                )
            )
    return _result("power-cap", desc, findings)


CHECKS: list[Check] = [check_gpu_count, check_driver, check_ecc, check_thermal, check_power_cap]


def run(node: str, gpus: list[GpuSample], profile: Profile) -> list[CheckResult]:
    return [check(node, gpus, profile) for check in CHECKS]
