# Simulation lab

A simulated GPU cluster for building and testing ClusterProof without NVIDIA hardware. It runs
on one Apple Silicon Mac (or any Docker host) with kind, Mokka's mock GPUs and NVIDIA's own
GPU software. Screenshots and a walk-through: [GPU lab showcase](../docs/learning/gpu-lab-showcase.md).

## What it builds

| Piece | Version | Role |
| --- | --- | --- |
| kind cluster `clusterproof-demo-cluster` | node image v1.35.0 | 1 control plane + 6 GPU servers in 3 racks ([kind-cluster.yaml](kind-cluster.yaml)) |
| Mokka `nvml-mock` | 0.7.0 | Mock GPUs: rack A 2 × H100 (8 GPUs), rack B 2 × B200 (8), rack C 2 × GB200 (4, one multi-server NVLink domain). One Helm release per GPU type |
| NVIDIA GPU Operator | v26.7.3 | DCGM, device plugin, feature discovery, dcgm-exporter (driver and toolkit off: the mock provides them) |
| cert-manager | v1.19.1 | Certificates for NVSentinel's MongoDB |
| NVSentinel | v1.33.0 | GPU health monitor, cordon and drain on GPU faults |
| kube-prometheus-stack | chart 93.11.0 | Prometheus and Grafana, with the ClusterProof GPU Lab dashboard |
| Topology page | this folder | Read-only page: racks, servers, GPUs, InfiniBand and NVLink, software status |

40 GPUs in total. Racks and GPU types are node labels (`lab.clusterproof/rack`,
`lab.clusterproof/mock-gpu`).

## Prerequisites

Docker (OrbStack on macOS), `kind`, `kubectl`, `helm` 3.8 or later, `jq`, `curl`, `python3`.
About 6 GB of memory for the cluster.

## Use

Run from the repository root.

```bash
lab/rebuild.sh                 # delete and rebuild everything, ~25 min (images are re-downloaded)
START_AT=4 lab/rebuild.sh      # resume at a step after a timeout, on the existing cluster
lab/verify.sh                  # health check: GPUs, NVSentinel, pods, Grafana, topology page
lab/topology/deploy.sh         # redeploy the topology page after a change
lab/watch-gpu-cluster.sh       # live terminal view of every GPU server
```

| Page | Address |
| --- | --- |
| Topology page | http://localhost:3001 (options: `?server=worker5`, `?only=summary,racks`) |
| Grafana | http://localhost:3000 (anonymous view; `admin` password is in the `monitoring-grafana` secret) |

Both are published on `127.0.0.1` only, through kind's `extraPortMappings`.

## Layout

| Path | Contents |
| --- | --- |
| `kind-cluster.yaml` | Nodes, rack and GPU-type labels, port mappings |
| `rebuild.sh`, `install-gpu-stack.sh`, `verify.sh` | Build steps and the health check |
| `values/` | Helm values: GPU Operator, NVSentinel, monitoring, the GB200 NVLink domain |
| `manifests/` | The DCGM metrics ServiceMonitor and the sample GPU workload |
| `grafana/make-dashboard.py` | Generates the Grafana dashboard as a ConfigMap |
| `topology/` | Page server, page, per-server collector, declared switch layer (`fabric.json`) and their Kubernetes manifests |

## Design notes

- **View only.** The page's ServiceAccount can only `get`, `list` and `watch` nodes, pods and
  events. A collector DaemonSet reads `nvidia-smi` and InfiniBand tools on each GPU server; it
  has no Kubernetes credentials and uses Mokka's opt-in annotations, so it takes no GPU.
- **Discovered and declared.** NVLink, InfiniBand cards and the GB200 NVLink domain are read
  from the servers. Mokka does not simulate InfiniBand switches, so the spine and leaf
  switches come from `topology/fabric.json` and are drawn dashed.
- **Monitoring and the page run on the control plane,** which NVSentinel never drains.

## Known issues

- NVSentinel's bundled Percona MongoDB 8.0.26 refuses Linux kernel 6.19 or later, which
  OrbStack's VM runs. `values/nvsentinel-values.yaml` pins `8.0.38-16`.
- With 6 GPU servers, GPU Operator can take more than 12 minutes to become ready on a cold
  image cache; `install-gpu-stack.sh` waits up to 20.
- Mokka 0.7.0's B200 profile reports PCIe (`PIX`) between GPUs, not NVLink.
- Scripts avoid bash 4 features: `#!/usr/bin/env bash` finds macOS's bash 3.2.

## Credits

`values/gpu-operator-values.yaml`, `values/nvsentinel-values.yaml` and
`manifests/sample-workload.yaml` are adapted from NVIDIA's
[k8s-test-infra NVSentinel guide](https://github.com/NVIDIA/k8s-test-infra/tree/main/docs/guides/nv-sentinel)
(Apache-2.0, headers kept). The local change is the MongoDB image tag, marked in the file.
