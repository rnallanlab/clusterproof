"""Inventory plugin: compares nodes with each other.

A cluster is only as good as its odd one out. This check flags nodes whose GPU model or
driver version differs from the rest (fault F1 when the profile doesn't pin a driver).
It runs only when there are at least two nodes.
"""

from __future__ import annotations

from collections import Counter

from clusterproof.models import Finding, NodeReport, Status
from clusterproof.plugins import CheckResult, result
from clusterproof.profiles import Profile

CHECK = "consistency"


def _node_value(node: NodeReport, attr: str) -> str | None:
    values = Counter(str(getattr(g, attr)) for g in node.gpus)
    if not values:
        return None
    if len(values) > 1:
        return " + ".join(sorted(values))
    return next(iter(values))


def _compare(nodes: list[NodeReport], attr: str, label: str, fix: str) -> list[Finding]:
    values = {n.node: v for n in nodes if (v := _node_value(n, attr)) is not None}
    counts = Counter(values.values())
    if len(counts) <= 1:
        return []
    (top, top_n), *rest = counts.most_common()
    if rest and rest[0][1] == top_n:
        groups = "; ".join(
            f"{v}: {', '.join(sorted(n for n, x in values.items() if x == v))}" for v in counts
        )
        return [
            Finding(
                check=CHECK,
                status=Status.LIKELY,
                title=f"No majority {label}: nodes are split",
                node="cluster",
                evidence=[groups],
                next_step=f"Decide which {label} is intended, then {fix}.",
            )
        ]
    others = len(values) - 1
    return [
        Finding(
            check=CHECK,
            status=Status.CONFIRMED,
            title=f"{label.capitalize()} {value} differs from the other {others} nodes ({top})",
            node=node,
            evidence=[
                f"{node}: {value}",
                f"{top_n} of {len(values)} nodes: {top}",
            ],
            next_step=f"Bring {node} in line with the rest: {fix}.",
        )
        for node, value in sorted(values.items())
        if value != top
    ]


def run(nodes: list[NodeReport], profile: Profile) -> list[CheckResult]:
    if len(nodes) < 2:
        return []
    findings = _compare(nodes, "name", "GPU model", "swap the node out or give it its own profile")
    description = "All nodes have the same GPU model"
    if profile.driver_version is None:
        findings += _compare(
            nodes, "driver_version", "driver version", "install the same driver everywhere"
        )
        description = "All nodes have the same GPU model and driver version"
    return [result(CHECK, description, findings)]
