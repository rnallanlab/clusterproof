from __future__ import annotations

from clusterproof.backends.fake import FakeBackend
from clusterproof.models import Status
from clusterproof.plugins.xid import bus_key, check_xid, load_catalog, parse_xid_events

LOG = """\
[  12.7] NVRM: loading NVIDIA UNIX x86_64 Kernel Module  550.54.15
[5321.6] NVRM: Xid (PCI:0000:2a:00): 13, pid=31877, name=python, Graphics SM Warp Exception
[8123.0] NVRM: Xid (PCI:0000:9a:00): 79, pid=2207, name=python, GPU has fallen off the bus.
[8123.1] NVRM: Xid (PCI:0000:9a:00): 79, pid='<unknown>', GPU has fallen off the bus.
[9000.0] NVRM: Xid (PCI:0000:18:00.0): 999, something new
"""


def test_bus_key_normalises_both_formats() -> None:
    assert bus_key("00000000:9A:00.0") == bus_key("0000:9a:00") == (0, 0x9A, 0)


def test_parse_xid_events() -> None:
    events = parse_xid_events(LOG)
    assert [(e.code, e.pci_address) for e in events] == [
        (13, "0000:2a:00"),
        (79, "0000:9a:00"),
        (79, "0000:9a:00"),
        (999, "0000:18:00"),
    ]


def test_check_maps_to_gpus_counts_repeats_and_ignores_application_codes() -> None:
    gpus = FakeBackend("healthy").list_gpus()  # GPU 4 is at 9A, GPU 0 at 18
    res = check_xid("n1", gpus, LOG)
    assert not res.outcome.passed
    by_code = {f.title.split("Xid ")[-1].rstrip(")"): f for f in res.findings}
    assert set(by_code) == {"79", "999"}  # 13 is an application error
    fell = by_code["79"]
    assert fell.status is Status.CONFIRMED and fell.gpu_index == 4
    assert "logged 2 times" in fell.evidence[0]
    unknown = by_code["999"]
    assert unknown.status is Status.OPEN and unknown.gpu_index == 0


def test_missing_gpu_is_named_by_pci_address() -> None:
    gpus = FakeBackend("xid_fell_off_bus").list_gpus()
    [finding] = check_xid("n1", gpus, LOG.replace("999", "13")).findings
    assert finding.gpu_index is None
    assert finding.title.startswith("GPU at PCI 0000:9a:00")


def test_clean_log_passes() -> None:
    res = check_xid("n1", FakeBackend("healthy").list_gpus(), "")
    assert res.outcome.passed and not res.findings


def test_unreadable_log_is_open() -> None:
    [finding] = check_xid("n1", [], None).findings
    assert finding.status is Status.OPEN


def test_catalog_loads() -> None:
    catalog = load_catalog()
    assert catalog.codes[79].status is Status.CONFIRMED
    assert 13 in catalog.application_codes
