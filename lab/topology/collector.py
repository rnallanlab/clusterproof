"""Per-server topology collector for the ClusterProof lab (read-only).

Runs on every Mokka GPU server as a DaemonSet pod that carries Mokka's opt-in
annotations, so it sees the server's mock GPUs and InfiniBand cards without taking a
GPU allocation. Every REFRESH seconds it runs read-only NVIDIA / InfiniBand tools and
serves the parsed result at GET /topology. It has no Kubernetes credentials.

Commands: nvidia-smi --query-gpu, nvidia-smi topo -m, nvidia-smi nvlink -s,
nvidia-smi --query-gpu=fabric.*, ibstat, iblinkinfo. Standard library only.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

NODE = os.environ.get("NODE_NAME", "")
PORT = int(os.environ.get("PORT", "8081"))
REFRESH = float(os.environ.get("REFRESH_SECONDS", "30"))
# Mokka stages its tools under the driver root; look there as well as on PATH.
EXTRA_PATHS = [
    "/run/nvidia/driver/usr/bin",
    "/usr/local/nvidia/bin",
    "/var/lib/nvml-mock/driver/usr/bin",
]
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for d in EXTRA_PATHS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return None


def run(args: list[str], timeout: float = 20) -> tuple[int, str]:
    exe = tool(args[0])
    if not exe:
        return 127, f"{args[0]}: not found"
    try:
        p = subprocess.run([exe, *args[1:]], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return p.returncode, ANSI.sub("", (p.stdout or "") + (p.stderr if p.returncode else ""))


def csv_rows(text: str) -> list[list[str]]:
    return [
        [c.strip() for c in line.split(",")] for line in text.strip().splitlines() if line.strip()
    ]


def gpus_basic() -> list[dict[str, Any]]:
    code, out = run(
        ["nvidia-smi", "--query-gpu=index,name,uuid,pci.bus_id", "--format=csv,noheader"]
    )
    if code:
        return []
    return [
        {"index": int(r[0]), "name": r[1], "uuid": r[2], "pci": r[3]}
        for r in csv_rows(out)
        if len(r) >= 4
    ]


def fabric() -> dict[int, dict[str, str]]:
    """Multi-node NVLink fabric membership per GPU (GB200-style); empty where unsupported."""
    fields = "index,fabric.clusterUuid,fabric.cliqueId,fabric.state,fabric.status"
    code, out = run(["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader"])
    result: dict[int, dict[str, str]] = {}
    if code:
        return result
    for r in csv_rows(out):
        if len(r) < 5 or not r[0].isdigit():
            continue
        cluster = r[1]
        if (
            not cluster
            or cluster.startswith(("[N/A]", "N/A", "[Not Supported]"))
            or set(cluster) <= {"0", "-"}
        ):
            continue
        result[int(r[0])] = {
            "clusterUuid": cluster,
            "cliqueId": r[2],
            "state": r[3],
            "status": r[4],
        }
    return result


def topo_matrix() -> dict[str, Any]:
    """Parse `nvidia-smi topo -m`: GPU-to-GPU link type (NV18, PIX, SYS, ...) and NUMA node."""
    code, out = run(["nvidia-smi", "topo", "-m"])
    if code:
        return {"error": out.strip()[:200]}
    lines = [line.rstrip() for line in out.splitlines() if line.strip()]
    header = next(
        (
            line
            for line in lines
            if re.search(r"\bGPU0\b", line) and not line.lstrip().startswith("GPU0 ")
        ),
        None,
    )
    if not header:
        return {"error": "no topology table"}
    cols = header.split("\t") if "\t" in header else header.split()
    cols = [c.strip() for c in cols if c.strip()]
    gpu_cols = [c for c in cols if re.fullmatch(r"GPU\d+", c)]
    numa_idx = next((i for i, c in enumerate(cols) if c.startswith("NUMA")), None)
    matrix: dict[str, dict[str, str]] = {}
    numa: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^(GPU\d+)\s+(.*)$", line.strip())
        if not m or line.strip() == header.strip():
            continue
        cells = [c.strip() for c in re.split(r"\t+", line.strip())]
        if len(cells) < len(gpu_cols) + 1:
            cells = line.split()
        row = cells[1:]
        matrix[m.group(1)] = {g: row[i] for i, g in enumerate(gpu_cols) if i < len(row)}
        if numa_idx is not None and numa_idx < len(row):
            numa[m.group(1)] = row[numa_idx]
    return {"gpus": gpu_cols, "matrix": matrix, "numa": numa}


def nvlinks() -> dict[int, list[dict[str, Any]]]:
    code, out = run(["nvidia-smi", "nvlink", "-s"])
    links: dict[int, list[dict[str, Any]]] = {}
    if code:
        return links
    gpu = None
    for line in out.splitlines():
        g = re.match(r"^GPU (\d+):", line.strip())
        if g:
            gpu = int(g.group(1))
            links[gpu] = []
            continue
        m = re.match(r"^Link (\d+):\s*(.*)$", line.strip())
        if m and gpu is not None:
            val = m.group(2)
            speed = re.match(r"([\d.]+)\s*GB/s", val)
            links[gpu].append(
                {
                    "link": int(m.group(1)),
                    "gbps": float(speed.group(1)) if speed else None,
                    "up": bool(speed),
                    "raw": val[:40],
                }
            )
    return links


def hcas() -> list[dict[str, Any]]:
    code, out = run(["ibstat"])
    cards: list[dict[str, Any]] = []
    if code:
        return cards
    cur: dict[str, Any] | None = None
    for line in out.splitlines():
        s = line.strip()
        m = re.match(r"^CA '([^']+)'", s)
        if m:
            cur = {"name": m.group(1), "ports": []}
            cards.append(cur)
            continue
        if cur is None:
            continue
        if s.startswith("CA type:"):
            cur["type"] = s.split(":", 1)[1].strip()
        elif s.startswith("Firmware version:"):
            cur["firmware"] = s.split(":", 1)[1].strip()
        elif re.match(r"^Port \d+:", s):
            cur["ports"].append({})
        elif cur["ports"] and ":" in s:
            k, v = (x.strip() for x in s.split(":", 1))
            key = {
                "State": "state",
                "Physical state": "phys",
                "Rate": "rateGbps",
                "Base lid": "lid",
                "Port GUID": "guid",
                "Link layer": "layer",
            }.get(k)
            if key:
                cur["ports"][-1][key] = v
    for c in cards:
        p = c["ports"][0] if c["ports"] else {}
        c.update(
            {
                "state": p.get("state", "?"),
                "phys": p.get("phys", "?"),
                "rateGbps": p.get("rateGbps"),
                "lid": p.get("lid"),
                "guid": p.get("guid"),
            }
        )
    return cards


def ib_links() -> list[dict[str, Any]]:
    """Discovered InfiniBand links from iblinkinfo: local card -> peer LID."""
    code, out = run(["iblinkinfo"])
    links: list[dict[str, Any]] = []
    if code:
        return links
    local = None
    for line in out.splitlines():
        m = re.match(r"^CA:\s*(.*?):\s*$", line.strip())
        if m:
            local = m.group(1).split()[-1]
            continue
        lk = re.search(
            r"\s(\d+)\s+(\d+)\[.*?\]\s*==\(\s*(\S+)\s+([\d.]+)\s*Gbps\s+(\w+)/\s*(\w+)\)==>\s*(\d+)\s+(\d+)\[",
            line,
        )
        if lk and local:
            links.append(
                {
                    "card": local,
                    "localLid": lk.group(1),
                    "width": lk.group(3),
                    "gbps": float(lk.group(4)),
                    "state": lk.group(5),
                    "phys": lk.group(6),
                    "peerLid": lk.group(7),
                }
            )
    return links


def collect() -> dict[str, Any]:
    started = time.monotonic()
    data: dict[str, Any] = {
        "node": NODE,
        "collectedAt": dt.datetime.now(dt.UTC).isoformat(),
        "errors": [],
    }
    data["gpus"] = gpus_basic()
    if not data["gpus"]:
        data["errors"].append("nvidia-smi saw no GPUs (is the Mokka device annotation applied?)")
    data["topology"] = topo_matrix()
    data["nvlink"] = {str(k): v for k, v in nvlinks().items()}
    data["fabric"] = {str(k): v for k, v in fabric().items()}
    data["hcas"] = hcas()
    if not data["hcas"]:
        data["errors"].append("ibstat found no InfiniBand cards")
    data["ibLinks"] = ib_links()
    data["tookMs"] = round((time.monotonic() - started) * 1000)
    return data


_state: dict[str, Any] = {"body": json.dumps({"node": NODE, "status": "starting"}).encode()}


def loop() -> None:
    while True:
        try:
            _state["body"] = json.dumps(collect()).encode()
        except Exception as exc:  # keep serving the last good result
            print(f"collect failed: {exc!r}", flush=True)
        time.sleep(REFRESH)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/topology"):
            body, ctype, code = _state["body"], "application/json", 200
        elif self.path == "/healthz":
            body, ctype, code = b"ok", "text/plain", 200
        else:
            body, ctype, code = b"not found", "text/plain", 404
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    print(
        f"topology collector on :{PORT} for node {NODE}, refresh {REFRESH}s; "
        f"nvidia-smi={tool('nvidia-smi')} ibstat={tool('ibstat')}",
        flush=True,
    )
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
