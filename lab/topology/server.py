"""ClusterProof lab topology page: a read-only, live picture of the GPU lab.

Reads the Kubernetes API (nodes, pods, events) and Prometheus (DCGM GPU metrics) and
serves one JSON snapshot at /api/state plus the page at /. Standard library only.

In the cluster it uses its ServiceAccount (read-only ClusterRole). For local testing:
  kubectl proxy --port 8001 &
  API_URL=http://127.0.0.1:8001 \
  PROM_URL=http://127.0.0.1:8001/api/v1/namespaces/monitoring/services/monitoring-kube-prometheus-prometheus:9090/proxy \
  python3 server.py
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
API = os.environ.get("API_URL") or (
    f"https://{os.environ.get('KUBERNETES_SERVICE_HOST', 'kubernetes.default.svc')}"
    f":{os.environ.get('KUBERNETES_SERVICE_PORT', '443')}"
)
PROM = os.environ.get(
    "PROM_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"
)
CLUSTER = os.environ.get("CLUSTER_NAME", "clusterproof-demo-cluster")
PORT = int(os.environ.get("PORT", "8080"))
CACHE_SECONDS = 2.0

# Hardware slowdown temperature per Mokka profile (from the profiles' slowdown_threshold_c).
SLOWDOWN_C = {"h100": 87, "b200": 90, "gb200": 90}
# Kubernetes events that are routine noise for this page (image pulls, node start-up bookkeeping).
ROUTINE_REASONS = {
    "Pulling",
    "Pulled",
    "Created",
    "Started",
    "SuccessfulCreate",
    "Starting",
    "RegisteredNode",
    "NodeHasSufficientMemory",
    "NodeHasNoDiskPressure",
    "NodeHasSufficientPID",
    "NodeAllocatableEnforced",
}
# Profiles whose NVLink spans servers (Mokka: nvlink.multi_node: true).
MULTI_NODE_NVLINK = {"gb200", "gb300"}

# Software that runs on every GPU server: (id, label, namespace, pod-name prefix).
PER_NODE = [
    ("mokka", "Mokka nvml-mock", "mokka", "nvml-mock-"),
    ("dcgm", "DCGM", "gpu-operator", "nvidia-dcgm-"),
    ("exporter", "dcgm-exporter", "gpu-operator", "nvidia-dcgm-exporter-"),
    ("deviceplugin", "Device plugin", "gpu-operator", "nvidia-device-plugin-daemonset-"),
    ("monitor", "GPU health monitor", "nvsentinel", "gpu-health-monitor-"),
    ("connector", "Platform connector", "nvsentinel", "platform-connectors-"),
    ("metadata", "Metadata collector", "nvsentinel", "metadata-collector-"),
]
# Cluster-wide software.
CENTRAL = [
    ("mongodb", "MongoDB", "nvsentinel", "mongodb-rs0-"),
    ("quarantine", "fault-quarantine", "nvsentinel", "fault-quarantine-"),
    ("drainer", "node-drainer", "nvsentinel", "node-drainer-"),
    ("labeler", "labeler", "nvsentinel", "labeler-"),
    ("gpuoperator", "GPU Operator", "gpu-operator", "gpu-operator-"),
    ("prometheus", "Prometheus", "monitoring", "prometheus-monitoring-"),
    ("grafana", "Grafana", "monitoring", "monitoring-grafana-"),
]


def _ssl_context() -> ssl.SSLContext | None:
    ca = SA_DIR / "ca.crt"
    if API.startswith("https://") and ca.exists():
        return ssl.create_default_context(cafile=str(ca))
    return None


SSL_CTX = _ssl_context()


def _get_json(url: str, auth: bool) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    token = SA_DIR / "token"
    if auth and token.exists():
        req.add_header("Authorization", f"Bearer {token.read_text().strip()}")
    with urllib.request.urlopen(req, timeout=8, context=SSL_CTX if auth else None) as resp:
        return json.load(resp)


def k8s(path: str) -> Any:
    return _get_json(API + path, auth=True)


def prom(query: str) -> dict[tuple[str, str], float]:
    """Instant query; returns {(hostname, gpu): value}."""
    url = f"{PROM}/api/v1/query?" + urllib.parse.urlencode({"query": query})
    out: dict[tuple[str, str], float] = {}
    try:
        data = _get_json(url, auth=PROM.startswith(API))
    except OSError:
        return out
    for r in data.get("data", {}).get("result", []):
        m = r.get("metric", {})
        try:
            out[(m.get("hostname", ""), m.get("gpu", ""))] = float(r["value"][1])
        except (KeyError, ValueError):
            continue
    return out


def short(name: str) -> str:
    return name.removeprefix(CLUSTER + "-")


def pod_status(pod: dict[str, Any]) -> str:
    """ok | warn | bad, from phase and container readiness."""
    phase = pod.get("status", {}).get("phase")
    if phase == "Succeeded":
        return "done"
    statuses = pod.get("status", {}).get("containerStatuses") or []
    if phase == "Running" and statuses and all(c.get("ready") for c in statuses):
        return "ok"
    for c in statuses:
        waiting = (c.get("state") or {}).get("waiting") or {}
        if waiting.get("reason") in {
            "CrashLoopBackOff",
            "ImagePullBackOff",
            "ErrImagePull",
            "Error",
        }:
            return "bad"
    return "warn"


def match(
    pods: list[dict[str, Any]], ns: str, prefix: str, exclude: str | None = None
) -> list[dict[str, Any]]:
    found = []
    for p in pods:
        md = p["metadata"]
        if md["namespace"] != ns or not md["name"].startswith(prefix):
            continue
        if exclude and md["name"].startswith(exclude):
            continue
        found.append(p)
    return found


def worst(states: list[str]) -> str:
    for s in ("bad", "missing", "warn", "ok"):
        if s in states:
            return s
    return "none"


def ts(obj: dict[str, Any]) -> str:
    return (
        obj.get("lastTimestamp")
        or obj.get("eventTime")
        or obj.get("firstTimestamp")
        or obj.get("metadata", {}).get("creationTimestamp")
        or ""
    )


def build_state() -> dict[str, Any]:
    nodes = k8s("/api/v1/nodes")["items"]
    pods = k8s("/api/v1/pods")["items"]
    events = k8s("/api/v1/events?limit=500")["items"]

    temp = prom("DCGM_FI_DEV_GPU_TEMP_CELSIUS")
    power = prom("DCGM_FI_DEV_BOARD_POWER_WATTS")
    util = prom("DCGM_FI_DEV_GPU_UTIL_RATIO")
    mem = prom("DCGM_FI_DEV_FB_USED_BYTES / DCGM_FI_DEV_FB_CAPACITY_BYTES")
    prom_up = bool(temp)

    # GPU workloads: pods that request nvidia.com/gpu.
    workloads = []
    for p in pods:
        gpus = 0
        for c in p["spec"].get("containers", []):
            lim = (c.get("resources") or {}).get("limits") or {}
            gpus += int(lim.get("nvidia.com/gpu", 0) or 0)
        if gpus and p.get("status", {}).get("phase") not in ("Succeeded", "Failed"):
            workloads.append(
                {
                    "name": p["metadata"]["name"],
                    "namespace": p["metadata"]["namespace"],
                    "node": short(p["spec"].get("nodeName") or ""),
                    "gpus": gpus,
                    "phase": p.get("status", {}).get("phase", ""),
                }
            )

    out_nodes = []
    for n in sorted(nodes, key=lambda x: x["metadata"]["name"]):
        md, labels = n["metadata"], n["metadata"].get("labels", {})
        name = md["name"]
        control = "node-role.kubernetes.io/control-plane" in labels
        conds = n.get("status", {}).get("conditions", [])
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in conds)
        failing = [
            {"check": c["type"], "message": c.get("message", "")[:240]}
            for c in conds
            if c["type"].startswith("Gpu") and c["status"] == "True"
        ]
        profile = labels.get("lab.clusterproof/mock-gpu", "")
        node_pods = [p for p in pods if p["spec"].get("nodeName") == name]

        components = []
        if not control:
            for cid, label, ns, prefix in PER_NODE:
                excl = "nvidia-dcgm-exporter-" if cid == "dcgm" else None
                hits = match(node_pods, ns, prefix, excl)
                components.append(
                    {
                        "id": cid,
                        "label": label,
                        "status": worst([pod_status(p) for p in hits]) if hits else "missing",
                    }
                )

        gpus = []
        for (host, idx), t in temp.items():
            if host != name:
                continue
            gpus.append(
                {
                    "index": int(idx),
                    "temp": round(t),
                    "power": round(power.get((host, idx), 0)),
                    "util": round(util.get((host, idx), 0) * 100),
                    "mem": round(mem.get((host, idx), 0) * 100),
                }
            )
        gpus.sort(key=lambda g: g["index"])

        out_nodes.append(
            {
                "name": name,
                "short": short(name),
                "role": "control-plane" if control else "gpu-server",
                "rack": labels.get("lab.clusterproof/rack", ""),
                "profile": profile,
                "product": labels.get("nvidia.com/gpu.product", "").replace("-", " "),
                "gpuMemoryMiB": labels.get("nvidia.com/gpu.memory", ""),
                "driver": labels.get("nvidia.com/cuda.driver-version.full", ""),
                "allocatable": int(
                    (n.get("status", {}).get("allocatable") or {}).get("nvidia.com/gpu", 0) or 0
                ),
                "ready": ready,
                "cordoned": bool(n["spec"].get("unschedulable")),
                "nvsentinelState": labels.get("dgxc.nvidia.com/nvsentinel-state", ""),
                "failing": failing,
                "slowdownC": SLOWDOWN_C.get(profile, 87),
                "components": components,
                "gpus": gpus,
                "workloads": [w for w in workloads if w["node"] == short(name)],
                "podCount": len(
                    [p for p in node_pods if p.get("status", {}).get("phase") != "Succeeded"]
                ),
            }
        )

    gpu_servers = [n for n in out_nodes if n["role"] == "gpu-server"]
    racks: dict[str, list[str]] = {}
    for n in gpu_servers:
        racks.setdefault(n["rack"] or "unassigned", []).append(n["name"])

    # Per-node software rolled up for the pipeline diagram.
    services: dict[str, dict[str, Any]] = {}
    for cid, label, _, _ in PER_NODE:
        states = [c["status"] for n in gpu_servers for c in n["components"] if c["id"] == cid]
        services[cid] = {
            "label": label,
            "ready": states.count("ok"),
            "total": len(gpu_servers),
            "status": "ok"
            if states and all(s == "ok" for s in states)
            else worst(states)
            if states
            else "missing",
            "scope": "per server",
        }
    for cid, label, ns, prefix in CENTRAL:
        hits = [p for p in match(pods, ns, prefix) if pod_status(p) != "done"]
        states = [pod_status(p) for p in hits]
        services[cid] = {
            "label": label,
            "ready": states.count("ok"),
            "total": len(hits),
            "status": worst(states) if hits else "missing",
            "scope": "cluster",
        }
    services["kubernetes"] = {
        "label": "Kubernetes API",
        "ready": 1,
        "total": 1,
        "status": "ok",
        "scope": "cluster",
    }
    if not prom_up:
        services["prometheus"]["status"] = "bad"

    # Recent events that tell the story: node state changes, NVSentinel, evictions, scheduling of GPU work.
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(hours=2)
    gpu_pod_names = {w["name"] for w in workloads}
    story = []
    for e in events:
        io = e.get("involvedObject", {})
        stamp = ts(e)
        try:
            when = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when < cutoff:
            continue
        relevant = (
            io.get("kind") == "Node"
            or io.get("namespace") == "nvsentinel"
            or (
                io.get("kind") == "Pod"
                and (
                    io.get("name", "").startswith("gpu-sample-workload")
                    or io.get("name") in gpu_pod_names
                )
            )
        )
        if not relevant or e.get("reason") in ROUTINE_REASONS:
            continue
        story.append(
            {
                "time": when.isoformat(),
                "type": e.get("type", "Normal"),
                "reason": e.get("reason", ""),
                "object": short(io.get("name", "")),
                "kind": io.get("kind", ""),
                "message": (e.get("message") or "")[:200],
                "count": e.get("count", 1),
            }
        )
    story.sort(key=lambda x: x["time"], reverse=True)

    links = add_topology(out_nodes, pods)

    all_gpus = [g for n in gpu_servers for g in n["gpus"]]
    return {
        "fabric": DECLARED_FABRIC,
        "links": links,
        "cluster": CLUSTER,
        "generatedAt": dt.datetime.now(dt.UTC).isoformat(),
        "prometheusUp": prom_up,
        "summary": {
            "racks": len(racks),
            "servers": len(gpu_servers),
            "gpus": sum(n["allocatable"] for n in gpu_servers),
            "gpusReporting": len(all_gpus),
            "inService": sum(1 for n in gpu_servers if n["ready"] and not n["cordoned"]),
            "cordoned": sum(1 for n in gpu_servers if n["cordoned"]),
            "failingChecks": sum(len(n["failing"]) for n in out_nodes),
            "hottest": max((g["temp"] for g in all_gpus), default=None),
            "powerKw": round(sum(g["power"] for g in all_gpus) / 1000, 2),
        },
        "racks": [{"name": r, "servers": sorted(v)} for r, v in sorted(racks.items())],
        "nodes": out_nodes,
        "services": services,
        "workloads": workloads,
        "events": story[:40],
    }


def _load_fabric() -> dict[str, Any]:
    try:
        return json.loads((HERE / "fabric.json").read_text())
    except (OSError, ValueError):
        return {}


DECLARED_FABRIC = _load_fabric()


def fetch_collectors(pods: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """GET /topology from every running collector pod, in parallel: {node name: data}."""
    targets = [
        (p["spec"].get("nodeName", ""), p["status"].get("podIP"))
        for p in pods
        if p["metadata"]["namespace"] == "lab-topology"
        and p["metadata"].get("labels", {}).get("app") == "topology-collector"
        and p.get("status", {}).get("podIP")
    ]

    def one(t: tuple[str, str]) -> tuple[str, dict[str, Any]]:
        node, ip = t
        try:
            return node, _get_json(f"http://{ip}:8081/topology", auth=False)
        except (OSError, ValueError) as exc:
            return node, {"errors": [f"collector unreachable: {exc}"]}

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, targets))


def add_topology(out_nodes: list[dict[str, Any]], pods: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach each server's discovered links (from its collector) and derive cross-server links."""
    collected = fetch_collectors(pods)
    lid_owner: dict[str, str] = {}
    for n in out_nodes:
        c = collected.get(n["name"])
        if n["role"] != "gpu-server":
            continue
        if not c:
            n["topo"] = {"collected": False, "errors": ["no collector running on this server yet"]}
            continue
        if c.get("status") == "starting" or "collectedAt" not in c:
            n["topo"] = {
                "collected": False,
                "errors": c.get("errors") or ["collector starting: first scan in progress"],
            }
            continue
        topo = c.get("topology", {}) or {}
        matrix = topo.get("matrix", {}) or {}
        kinds = [v for row in matrix.values() for k, v in row.items() if v not in ("X", "")]
        link_type = max(set(kinds), key=kinds.count) if kinds else ""
        nvl = c.get("nvlink", {}) or {}
        fabric = c.get("fabric", {}) or {}
        gpus = []
        for g in c.get("gpus", []):
            links = nvl.get(str(g["index"]), [])
            speeds = [lk["gbps"] for lk in links if lk.get("gbps")]
            fab = fabric.get(str(g["index"]))
            gpus.append(
                {
                    "index": g["index"],
                    "numa": (topo.get("numa") or {}).get(f"GPU{g['index']}", ""),
                    "linksUp": sum(1 for lk in links if lk.get("up")),
                    "linksTotal": len(links),
                    "gbps": speeds[0] if speeds else None,
                    "domain": f"{fab['clusterUuid']}/{fab['cliqueId']}" if fab else None,
                }
            )
        hcas = [
            {
                "name": h.get("name"),
                "state": h.get("state"),
                "phys": h.get("phys"),
                "rateGbps": h.get("rateGbps"),
                "lid": h.get("lid"),
            }
            for h in c.get("hcas", [])
        ]
        # Each Mokka release (one per GPU type) runs its own mock InfiniBand fabric with its
        # own LID numbering, so LIDs are only unique within a profile.
        for h in hcas:
            if h["lid"]:
                lid_owner[f"{n['profile']}:{h['lid']}"] = n["name"]
        # Only rack-scale profiles have NVLink between servers. Single-server NVSwitch systems
        # (H100/B200 HGX) also report a default fabric ID, which must not group servers.
        if n["profile"] not in MULTI_NODE_NVLINK:
            for g in gpus:
                g["domain"] = None
        domains = sorted({g["domain"] for g in gpus if g["domain"]})
        n["topo"] = {
            "collected": True,
            "collectedAt": c.get("collectedAt"),
            "errors": c.get("errors", []),
            "linkType": link_type,
            "gpus": gpus,
            "hcas": hcas,
            "hcaActive": sum(1 for h in hcas if h["state"] == "Active"),
            "hcaTotal": len(hcas),
            "nvlinkDomain": domains[0] if domains else None,
            "ibLinks": c.get("ibLinks", []),
        }

    # Discovered InfiniBand peers: map each link's peer LID back to the server owning that card.
    pairs: dict[tuple[str, str], dict[str, Any]] = {}
    for n in out_nodes:
        for lk in (n.get("topo") or {}).get("ibLinks", []):
            peer = lid_owner.get(f"{n['profile']}:{lk.get('peerLid')}")
            if not peer or peer == n["name"]:
                continue
            a, b = sorted((n["name"], peer))
            e = pairs.setdefault((a, b), {"a": short(a), "b": short(b), "links": 0, "active": 0})
            e["links"] += 1
            e["active"] += 1 if lk.get("state") == "Active" else 0
        (n.get("topo") or {}).pop("ibLinks", None)

    # Multi-node NVLink domains (GB200-style): servers whose GPUs report the same cluster UUID + clique.
    domains: dict[str, list[str]] = {}
    for n in out_nodes:
        d = (n.get("topo") or {}).get("nvlinkDomain")
        if d:
            domains.setdefault(d, []).append(n["short"])
    return {
        "ibPeers": list(pairs.values()),
        "nvlinkDomains": [{"id": d, "servers": s} for d, s in sorted(domains.items())],
    }


_cache: dict[str, Any] = {"at": 0.0, "body": b"", "error": ""}
_lock = threading.Lock()


def snapshot() -> tuple[int, bytes]:
    with _lock:
        if time.monotonic() - _cache["at"] > CACHE_SECONDS:
            try:
                _cache["body"] = json.dumps(build_state()).encode()
                _cache["error"] = ""
            except Exception as exc:  # report, don't crash the page
                _cache["error"] = f"{type(exc).__name__}: {exc}"
            _cache["at"] = time.monotonic()
        if _cache["error"] and not _cache["body"]:
            return 503, json.dumps({"error": _cache["error"]}).encode()
        return 200, _cache["body"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        path = urllib.parse.urlsplit(self.path).path  # ignore ?query (the page's display options)
        if path == "/api/state":
            code, body = snapshot()
            ctype = "application/json"
        elif path in ("/", "/index.html"):
            code, body, ctype = 200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8"
        elif path == "/healthz":
            code, body, ctype = 200, b"ok", "text/plain"
        else:
            code, body, ctype = 404, b"not found", "text/plain"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 — view only
        self.send_error(405, "This page is view-only")

    def log_message(self, fmt: str, *args: Any) -> None:
        if not self.path.startswith(("/api/state", "/healthz")):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    print(f"topology page on :{PORT}  api={API}  prometheus={PROM}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
