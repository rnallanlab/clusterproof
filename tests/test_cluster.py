from __future__ import annotations

from clusterproof.backends.fake import FakeBackend, available_clusters, load_cluster
from clusterproof.models import GpuSample, NodeReport, Status, Verdict
from clusterproof.plugins import inventory
from clusterproof.profiles import Profile
from clusterproof.runner import check_cluster

C, L = Status.CONFIRMED, Status.LIKELY


def _run(cluster: str, profile: Profile) -> tuple[dict[str, Verdict], set[tuple[str, str, Status]]]:
    fake = load_cluster(cluster)
    report = check_cluster(list(fake.backends()), profile, name=fake.name)
    verdicts = {n.node: n.verdict for n in report.nodes}
    return verdicts, {(f.node, f.check, f.status) for f in report.findings}


def test_healthy_cluster_passes(profile: Profile) -> None:
    fake = load_cluster("lab4")
    report = check_cluster(list(fake.backends()), profile, name=fake.name)
    assert report.verdict is Verdict.PASS
    assert report.gpu_count == 32 and len(report.nodes) == 4
    assert [c.check for c in report.cluster_checks] == ["consistency"]


def test_faulty_cluster_names_the_right_nodes(profile: Profile) -> None:
    verdicts, findings = _run("lab4_faults", profile)
    assert verdicts == {
        "node-01": Verdict.PASS,
        "node-02": Verdict.FAIL,
        "node-03": Verdict.FAIL,
        "node-04": Verdict.FAIL,
    }
    assert findings == {
        ("node-02", "gpu-count", C),
        ("node-02", "xid", C),  # F3
        ("node-03", "thermal", C),  # F5
        ("node-03", "thermal", L),
        ("node-04", "driver", C),  # F1 against the pinned profile
    }


def test_cluster_headline_counts_affected_nodes(profile: Profile) -> None:
    from clusterproof.report import headline

    fake = load_cluster("lab4_faults")
    report = check_cluster(list(fake.backends()), profile, name=fake.name)
    assert headline(report).startswith("Not ready: 4 confirmed problems on 3 of 4 nodes")


def test_unpinned_profile_uses_cross_node_consistency(profile: Profile) -> None:
    unpinned = profile.model_copy(update={"driver_version": None})
    _, findings = _run("lab4_faults", unpinned)
    assert ("node-04", "consistency", C) in findings
    assert not any(check == "driver" for _, check, _ in findings)


def test_check_summary_lists_failing_nodes(profile: Profile) -> None:
    fake = load_cluster("lab4_faults")
    report = check_cluster(list(fake.backends()), profile, name=fake.name)
    summary = {c.check: failed for c, failed in report.check_summary()}
    assert summary["thermal"] == ["node-03"]
    assert summary["ecc"] == []


def _node(name: str, model: str, driver: str = "550.54.15") -> NodeReport:
    gpu = GpuSample(index=0, name=model, uuid="u", pci_bus_id="0:1:0", driver_version=driver)
    return NodeReport(node=name, gpus=[gpu], checks=[], findings=[])


def test_gpu_model_odd_one_out(profile: Profile) -> None:
    nodes = [_node("a", "H100 SXM"), _node("b", "H100 SXM"), _node("c", "H100 PCIe")]
    [res] = inventory.run(nodes, profile)
    [finding] = res.findings
    assert finding.node == "c" and finding.status is C
    assert "H100 PCIe differs from the other 2 nodes" in finding.title


def test_split_cluster_is_likely_not_confirmed(profile: Profile) -> None:
    unpinned = profile.model_copy(update={"driver_version": None})
    nodes = [_node("a", "H100", "550"), _node("b", "H100", "535")]
    [res] = inventory.run(nodes, unpinned)
    [finding] = res.findings
    assert finding.status is L and finding.node == "cluster"


def test_single_node_has_no_consistency_check(profile: Profile) -> None:
    assert inventory.run([_node("a", "H100")], profile) == []


def test_cluster_fixtures_reference_real_scenarios() -> None:
    for name in available_clusters():
        for _, backend in load_cluster(name).backends():
            assert isinstance(backend, FakeBackend)
