"""Runs plugins against backends and assembles the report. No I/O beyond the backends."""

from __future__ import annotations

from datetime import UTC, datetime

from clusterproof.backends import GpuBackend, KernelLogUnavailable
from clusterproof.backends.fake import FakeBackend
from clusterproof.models import ClusterReport, NodeReport
from clusterproof.plugins import gpu_health, inventory, xid
from clusterproof.profiles import Profile


def check_node(node: str, backend: GpuBackend, profile: Profile) -> NodeReport:
    gpus = backend.list_gpus()
    try:
        kernel_log: str | None = backend.read_kernel_log()
    except KernelLogUnavailable:
        kernel_log = None
    results = gpu_health.run(node, gpus, profile) + [xid.check_xid(node, gpus, kernel_log)]
    return NodeReport(
        node=node,
        scenario=backend.scenario if isinstance(backend, FakeBackend) else None,
        gpus=gpus,
        checks=[r.outcome for r in results],
        findings=[f for r in results for f in r.findings],
    )


def check_cluster(
    targets: list[tuple[str, GpuBackend]], profile: Profile, name: str | None = None
) -> ClusterReport:
    """Check every node, then compare nodes with each other."""
    if not targets:
        raise ValueError("No nodes to check.")
    started = datetime.now(UTC)
    nodes = [check_node(node, backend, profile) for node, backend in targets]
    cluster = inventory.run(nodes, profile)
    first = targets[0][1]
    return ClusterReport(
        name=name or targets[0][0],
        backend=first.name,
        simulated=first.simulated,
        profile=profile.name,
        started_at=started,
        nodes=nodes,
        cluster_checks=[r.outcome for r in cluster],
        cluster_findings=[f for r in cluster for f in r.findings],
    )
