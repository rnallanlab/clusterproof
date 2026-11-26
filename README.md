# ClusterProof

ClusterProof checks that a GPU cluster is healthy before real work runs on it.

New and rented GPU clusters often arrive with problems that don't show up until a training
job slows down or fails hours in: a GPU that has dropped off the bus, memory errors, a card
throttling from heat, a power cap set too low, or one node on a different driver.
ClusterProof checks each node against a hardware profile and writes a clear pass/fail
report: what is wrong, on which node and GPU, the evidence, and what to do next.

This repository also contains a **simulation lab**: a GPU data center with 3 racks, 6 servers
and 40 GPUs (H100, B200 and GB200) that runs on a laptop with **no NVIDIA GPU**, using
Kubernetes and NVIDIA's own tools. You can break a GPU on purpose and watch it be detected,
taken out of service and recovered.

![The lab's topology page: 3 racks of mock H100, B200 and GB200 servers, every GPU's temperature and power, and the software running on each server](docs/learning/images/gpu-lab-racks.png)

**Contents:** [What ClusterProof checks](#what-clusterproof-checks) ·
[Quick start (5 minutes)](#quick-start-5-minutes) ·
[Run the GPU lab on your laptop](#run-the-gpu-lab-on-your-laptop) ·
[How it works](#how-it-works) · [Develop](#develop) · [Roadmap](#roadmap)

## What ClusterProof checks

| Check | Fails when |
| --- | --- |
| `gpu-count` | Fewer GPUs are visible than the profile expects |
| `driver` | The installed driver differs from the profile's version |
| `ecc` | A GPU reports uncorrectable memory errors |
| `thermal` | A GPU is over the temperature limit or thermally throttling |
| `power-cap` | A GPU's power limit is below the profile's minimum |
| `xid` | The kernel log has GPU hardware errors (Xid codes), such as a GPU that fell off the bus |
| `consistency` | Across nodes: one node's GPU model (or driver, if the profile doesn't pin one) differs from the rest |

Every finding carries a confidence label, evidence and a next step:

- **confirmed:** measured directly and outside the profile's limits; fix before use
- **likely:** an indirect signal that points at a problem; investigate
- **open:** the GPU didn't report the value, so it couldn't be checked

A node's verdict is **FAIL** if anything is confirmed, **REVIEW** if there are only likely or
open findings, and **PASS** otherwise. Exit codes: `0` pass or review, `1` confirmed
problem, `2` bad input.

## Quick start (5 minutes)

Runs on macOS, Linux or Windows (WSL). No GPU needed: without `nvidia-smi`, ClusterProof
uses recorded data and labels the report as simulated.

**1. Install [uv](https://docs.astral.sh/uv/)**, the Python project manager (it also installs
Python 3.12 for you):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**2. Get the code and install dependencies:**

```bash
git clone https://github.com/rnallanlab/clusterproof.git
cd clusterproof
uv sync
```

**3. Run it:**

```bash
uv run clusterproof check                          # a healthy simulated node; opens the HTML report
uv run clusterproof check --scenario demo          # several faults at once
uv run clusterproof check --cluster lab4_faults    # a simulated 4-node cluster with planted faults
uv run clusterproof check --scenario demo --json   # machine-readable output
uv run clusterproof check --help                   # all options
```

The `lab4_faults` run ends with **FAIL** and exit code 1, because faults are planted on 3 of
its 4 nodes: a missing GPU, a GPU that fell off the bus (Xid 79), a throttling GPU and a
driver mismatch. Reports are written to `reports/`.

Simulated node scenarios: `healthy`, `missing_gpu`, `driver_mismatch`, `ecc_error`,
`thermal_throttle`, `low_power_cap`, `xid_fell_off_bus`, `unsupported_fields`, `demo`.
Simulated clusters: `lab4` and `lab4_faults`. On a machine with NVIDIA GPUs, `uv run
clusterproof check` reads the real `nvidia-smi` and kernel log instead.

## Run the GPU lab on your laptop

The lab builds a Kubernetes cluster in Docker whose servers look like real NVIDIA GPU servers,
then runs NVIDIA's monitoring and fault-handling software on it, unmodified.
Walk-through with screenshots: [GPU lab showcase](docs/learning/gpu-lab-showcase.md).
Reference: [lab/README.md](lab/README.md).

### What you need

| | Minimum |
| --- | --- |
| Computer | macOS (Apple Silicon or Intel) or Linux, x86-64 or ARM |
| Memory | 16 GB RAM, with **at least 8 GB given to Docker** (the lab uses about 6 GB) |
| Disk | About 20 GB free (container images) |
| Network | Internet access to download images (several GB on the first build) |
| Time | About 25 minutes for the first build, mostly downloads |

### Step 1: Install the tools

**macOS** (with [Homebrew](https://brew.sh)):

```bash
brew install --cask orbstack            # Docker for Mac; Docker Desktop also works
brew install kind kubectl helm jq yq uv
open -a OrbStack                        # first run: choose "Docker", then wait until it's running
```

**Linux:** install [Docker Engine](https://docs.docker.com/engine/install/),
[kind](https://kind.sigs.k8s.io/docs/user/quick-start/#installation),
[kubectl](https://kubernetes.io/docs/tasks/tools/), [Helm](https://helm.sh/docs/intro/install/),
`jq`, `yq`, `curl` and `python3`.

Check that Docker works and has enough memory:

```bash
docker run --rm hello-world
docker info --format 'Docker memory: {{.MemTotal}} bytes'   # want 8000000000 or more
```

With Docker Desktop, raise the limit under **Settings → Resources → Memory**. OrbStack
gives Docker up to half your RAM by default.

### Step 2: Build the lab

From the repository root:

```bash
lab/rebuild.sh
```

It runs 8 steps and prints each one: create the cluster, set up the servers, install the mock
GPUs, install NVIDIA GPU Operator, cert-manager and NVSentinel, install Prometheus and
Grafana, start a sample GPU workload, deploy the topology page, and run the checks. It ends
with:

```text
  PASS  GPUs Kubernetes can schedule       40 of 40
  PASS  GPUs reporting metrics             40 of 40
  PASS  failing NVSentinel GPU checks      0
  PASS  cordoned nodes                     0
  PASS  pods not Running/Completed         0
  PASS  Grafana http://localhost:3000      HTTP 200
  PASS  Topology page http://localhost:3001 HTTP 200
```

If a step times out (usually GPU Operator on a slow first download), resume without starting
over:

```bash
START_AT=4 lab/rebuild.sh
```

### Step 3: Look around

| Open | What you see |
| --- | --- |
| http://localhost:3001 | Topology page: racks, servers, every GPU, NVLink and InfiniBand, software status. Add `?server=worker5` to open a GB200 server's detail |
| http://localhost:3000 | Grafana dashboard "ClusterProof GPU Lab": all 40 GPUs over time, NVSentinel timelines |

Both listen on your computer only (`127.0.0.1`). From a terminal:

```bash
kubectl get nodes -L lab.clusterproof/rack,nvidia.com/gpu.product   # 6 GPU servers in 3 racks
docker exec clusterproof-demo-cluster-worker /run/nvidia/driver/usr/bin/nvidia-smi   # 8 mock H100s
lab/verify.sh                                                       # health check, any time
lab/watch-gpu-cluster.sh                                            # live terminal view (Ctrl-C to stop)
```

### Step 4: Break a GPU and watch it recover

Overheat GPU 0 on a B200 server. B200s slow themselves down at 90 °C; this pins it at 142 °C:

```bash
NODE=clusterproof-demo-cluster-worker4
MOCK=$(kubectl -n mokka get pod -l app.kubernetes.io/name=nvml-mock --field-selector spec.nodeName=$NODE -o name)
kubectl -n mokka exec $MOCK -c node-agent -- nvml-mock-ctl temp --gpu 0 142
```

Within about a minute, on the topology page or with `kubectl get nodes`:

1. NVSentinel reports `GpuThermalMarginWatch` on `worker4` (GPU 0's tile turns red).
2. `worker4` is **cordoned** (`SchedulingDisabled`): no new work lands on it.
3. Its GPU workload is evicted and restarted on another GPU server.

Now cool it down:

```bash
kubectl -n mokka exec $MOCK -c node-agent -- nvml-mock-ctl reset --gpu 0
```

About 25 seconds later NVSentinel sees a healthy reading and puts `worker4` back in service.

![During the fault: worker4 cordoned, GPU 0 red at 95 °C, NVSentinel's reason shown](docs/learning/images/gpu-lab-fault-racks.png)

### Step 5: Clean up

```bash
kind delete cluster --name clusterproof-demo-cluster
```

This removes the whole lab. The downloaded `kindest/node` image stays cached for the next
build; remove it with `docker image rm kindest/node:v1.35.0` if you need the space.

### Troubleshooting

| Symptom | Fix |
| --- | --- |
| `port is already allocated` for 3000 or 3001 | Something else uses that port. Stop it, or change `hostPort` in `lab/kind-cluster.yaml` |
| Step 4 times out (`ClusterPolicy not ready`) | First downloads are slow. Run `START_AT=4 lab/rebuild.sh` |
| Pods stuck `Pending`, or Docker slow | Give Docker more memory (8 GB or more) |
| MongoDB pod in `CrashLoopBackOff` | Already handled: `lab/values/nvsentinel-values.yaml` pins MongoDB `8.0.38-16`, because older images refuse Linux kernel 6.19+ |
| `kubectl` talks to the wrong cluster | `kubectl config use-context kind-clusterproof-demo-cluster` |

## How it works

### ClusterProof today

```mermaid
flowchart LR
    CLI["clusterproof check<br/>(CLI)"] --> B{Backend}
    B -->|real GPU machine| R["Real backend<br/>nvidia-smi + kernel log"]
    B -->|no GPU| F["Fake backend<br/>recorded nvidia-smi + logs"]
    R --> P["Shared parsers"]
    F --> P
    P --> C["Checks (plugins)<br/>gpu-health · xid · inventory"]
    PR["Hardware profile (YAML)<br/>e.g. h100-sxm-8"] --> C
    C --> RES["Results<br/>findings + verdict"]
    RES --> H["HTML report"]
    RES --> J["--json"]
```

- **Backends** are the only code that collects data. Real and fake backends share one parser,
  so the whole tool runs on a laptop with recorded `nvidia-smi` output.
- **Checks** hold the logic and know nothing about where the data came from.
- **Profiles** (`src/clusterproof/profiles/*.yaml`) hold expected values and thresholds as
  data; `src/clusterproof/catalog/xid.yaml` explains each Xid code.
- **Results** are Pydantic models, so the HTML report and `--json` share one shape.

Today ClusterProof checks the local machine, or a simulated cluster from recorded data.
Checking remote nodes, including the lab's servers, arrives with the dispatcher on the
[roadmap](#roadmap).

### The simulation lab

```mermaid
flowchart TB
    subgraph host["Your laptop"]
      subgraph docker["Docker (one Linux VM, shared kernel)"]
        subgraph cp["control-plane node"]
          K8S["Kubernetes API + scheduler"]
          NVS["NVSentinel decisions<br/>fault-quarantine · node-drainer"]
          DB[("MongoDB<br/>health events")]
          MON["Prometheus + Grafana<br/>:3000"]
          TOPO["Topology page<br/>:3001"]
        end
        subgraph rackA["Rack A"]
          A1["worker · H100 ×8"]
          A2["worker2 · H100 ×8"]
        end
        subgraph rackB["Rack B"]
          B1["worker3 · B200 ×8"]
          B2["worker4 · B200 ×8"]
        end
        subgraph rackC["Rack C · one NVLink domain"]
          C1["worker5 · GB200 ×4"]
          C2["worker6 · GB200 ×4"]
        end
      end
    end
```

Every GPU server runs the same stack, one copy per server:

```mermaid
flowchart LR
    M["Mokka nvml-mock<br/>fake NVIDIA driver,<br/>nvidia-smi, NVLink, InfiniBand"] --> D["DCGM<br/>GPU health"]
    M --> DP["Device plugin<br/>advertises nvidia.com/gpu"]
    D --> HM["NVSentinel<br/>GPU health monitor"]
    D --> EX["dcgm-exporter<br/>metrics"]
    M --> COL["Topology collector<br/>nvidia-smi topo, ibstat"]
    HM --> PC["Platform connector"]
    PC --> DB[("MongoDB<br/>on control plane")]
    EX --> PROM["Prometheus<br/>on control plane"]
```

What happens when a GPU fails:

```mermaid
sequenceDiagram
    participant GPU as Mock GPU (Mokka)
    participant DCGM
    participant Mon as GPU health monitor
    participant DB as MongoDB
    participant FQ as fault-quarantine
    participant ND as node-drainer
    participant K as Kubernetes
    GPU->>DCGM: temperature 142 °C (above 90 °C slowdown)
    Mon->>DCGM: poll health
    Mon->>DB: health event: GpuThermalMarginWatch
    DB-->>FQ: change stream
    FQ->>K: cordon server
    DB-->>ND: change stream
    ND->>K: evict GPU workload
    K->>K: reschedule workload on a healthy server
    Note over GPU,K: GPU cools: monitor reports healthy, fault-quarantine uncordons
```

| Layer | Tool | Version |
| --- | --- | --- |
| Cluster | [kind](https://kind.sigs.k8s.io/) (Kubernetes in Docker) | node image v1.35.0 |
| Mock GPUs | [NVIDIA Mokka `nvml-mock`](https://github.com/NVIDIA/k8s-test-infra) | 0.7.0 |
| GPU software | [NVIDIA GPU Operator](https://github.com/NVIDIA/gpu-operator) (DCGM, device plugin, feature discovery, dcgm-exporter) | v26.7.3 |
| Fault handling | [NVIDIA NVSentinel](https://github.com/NVIDIA/NVSentinel) | v1.33.0 |
| Certificates | cert-manager | v1.19.1 |
| Monitoring | kube-prometheus-stack (Prometheus, Grafana) | chart 93.11.0 |

**What the lab can't tell you:** Mokka 0.7.0's B200 profile reports PCIe instead of NVLink
between GPUs; InfiniBand switches aren't simulated (the page draws a declared switch layer
from `lab/topology/fabric.json`); and the GPUs run no real work, so the lab tests detection and
response, not performance.

## Develop

```bash
uv run pytest                                        # tests (each scenario plants a known fault)
uv run ruff check . && uv run ruff format --check .  # lint and format
uv run mypy                                          # strict type checks
```

| Path | Contents |
| --- | --- |
| `src/clusterproof/cli.py` | Command-line interface |
| `src/clusterproof/backends/` | Real (`nvidia-smi`) and fake (recorded data) GPU backends |
| `src/clusterproof/plugins/` | Checks: `gpu_health.py`, `xid.py`, `inventory.py` |
| `src/clusterproof/profiles/` | Hardware profiles (YAML) |
| `src/clusterproof/fixtures/` | Recorded `nvidia-smi` output, kernel logs and simulated clusters |
| `src/clusterproof/templates/` | HTML report template |
| `tests/` | pytest suite |
| `lab/` | The simulation lab: build scripts, Helm values, topology page ([lab/README.md](lab/README.md)) |
| `docs/` | [Design docs](docs/README.md): build plan, tech guide, technical decisions, lab showcase |

## Roadmap

- Remote nodes over SSH, then Kubernetes Jobs and Slurm, so ClusterProof can check the lab's
  servers and real clusters
- Read NVIDIA's tools as evidence: NVSentinel health events and node conditions, DCGM
  diagnostics
- More checks: NVLink, InfiniBand bandwidth, NCCL collective performance, storage,
  sustained-load stress
- Baselines per hardware model, and results stored for comparison across runs
- PDF report and a signed pass/fail certificate

The target architecture (planned; most of it is not built yet):

![Planned architecture: a controller CLI dispatches test plugins to every node over SSH, Kubernetes Jobs or Slurm; plugins run against real hardware or the simulation lab; results are stored, evaluated against baselines and turned into a report and certificate](docs/engineering/images/architecture.png)

## License

Apache License 2.0. See [LICENSE](LICENSE). The lab's GPU Operator and NVSentinel values and
sample workload are adapted from NVIDIA's k8s-test-infra (also Apache-2.0); their headers are kept.
