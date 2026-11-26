# GPU lab showcase

A simulated GPU cluster running on one Apple Silicon Mac with no NVIDIA GPU. NVIDIA's
own software (GPU Operator, DCGM, NVSentinel) runs unchanged on top of Mokka's mock
GPUs, so the lab behaves like a small GPU cluster: it can be monitored, broken on
purpose and repaired. ClusterProof is built and tested against it.

Screenshots taken on 25 Nov 2026. To build the lab yourself, see [`lab/README.md`](../../lab/README.md).

## What the lab contains

| Layer | What runs | Real or simulated |
| --- | --- | --- |
| Machine | OrbStack Linux VM on macOS, Docker | Real |
| Cluster | kind Kubernetes 1.35: 1 control plane, 6 GPU servers | Real Kubernetes; servers are containers |
| GPUs | Mokka `nvml-mock` 0.7.0: 2 × H100 (8 GPUs each), 2 × B200 (8 each), 2 × GB200 (4 each), 40 GPUs | Simulated (driver, `nvidia-smi`, NVLink, InfiniBand cards) |
| GPU software | NVIDIA GPU Operator v26.7.3: DCGM, device plugin, feature discovery, dcgm-exporter | Real, reading the mock driver |
| Fault handling | NVSentinel v1.33.0: health monitor, quarantine (cordon), drain | Real |
| Monitoring | Prometheus and Grafana | Real |
| Topology page | Read-only page plus a per-server collector that runs `nvidia-smi` and InfiniBand tools | Lab tool in [`lab/`](../../lab/README.md) |

Servers are grouped into three racks with node labels: rack A holds the H100 servers,
rack B the B200 servers and rack C the GB200 servers. The two GB200 servers share one
multi-server NVLink domain, as in a GB200 NVL72 rack.

## Racks, servers and GPUs

![Topology page: summary strip, then racks A, B and C with each server's GPUs, link summary and software status](images/gpu-lab-racks.png)

Each server card shows its GPU model, memory and driver, a tile per GPU (temperature
and power, coloured against that GPU type's slowdown temperature), a one-line link
summary, and the health of the software running on it. The summary strip counts GPUs,
servers in service, cordons and failing NVSentinel checks.

## Network and NVLink topology

![Topology page: declared InfiniBand spine and leaf switches, servers per rack, the GB200 NVLink domain, and a GB200 server's GPUs around its NVSwitch](images/gpu-lab-topology.png)

- **Discovered** (solid lines): each server's InfiniBand cards and their state, NVLink
  between GPUs, and the GB200 NVLink domain (cluster UUID and clique that the GPUs
  report). A collector on each server reads these with `nvidia-smi topo -m`,
  `nvidia-smi nvlink -s`, `ibstat` and `iblinkinfo`.
- **Declared** (dashed): the InfiniBand spine and leaf switches. Mokka does not
  simulate switches, cables or switch ports, so the switch layer comes from a design
  file and is labelled as such.
- The lower half shows one server in detail. Here a GB200 tray: 4 GPUs around its
  NVSwitch, 18 NVLink 5 links per GPU at 53 GB/s each, the NUMA halves, and one
  400 Gb/s InfiniBand card per GPU.

## How the parts are wired

![Topology page: control-plane services and three live chains for fault handling, metrics and scheduling](images/gpu-lab-wiring.png)

Three chains, each box showing how many of its pods or servers are healthy:

- **Fault handling:** mock driver → DCGM → NVSentinel health monitor → platform
  connector → MongoDB → fault-quarantine (cordon) → node-drainer (evict) → Kubernetes.
- **Metrics:** DCGM → dcgm-exporter → Prometheus → Grafana.
- **Scheduling:** mock driver → device plugin (`nvidia.com/gpu`) → Kubernetes.

## Grafana dashboard

![Grafana: GPUs reporting, servers in service, cordons, failing checks, hottest GPU, power; NVSentinel timelines; temperature, power and utilization per GPU](images/gpu-lab-grafana.png)

The same cluster over time: NVSentinel's per-server state as timelines, and
temperature, power and utilization for all 40 GPUs from DCGM.

## A fault, end to end

GPU 0 on `worker4` (B200) was pinned to 142 °C with Mokka's control tool. The B200
slows itself down at 90 °C, so its thermal margin went negative.

![Topology page during the fault: worker4 cordoned with state drain-succeeded, GPU 0 tile red at 95 °C, NVSentinel's GpuThermalMarginWatch reason, rack B one out of service](images/gpu-lab-fault-racks.png)

![Grafana during the fault: worker4 turns red in both NVSentinel timelines, the failing-checks table lists GpuThermalMarginWatch on worker4, GPU 0's temperature jumps above the slowdown line](images/gpu-lab-fault-grafana.png)

What happened, with no manual step in between:

1. NVSentinel's GPU health monitor saw the margin violation through DCGM and raised
   `GpuThermalMarginWatch` (`GPU_TEMP_HW_SLOWDOWN_VIOLATION` on GPU 0).
2. fault-quarantine cordoned `worker4`, about a minute after the GPU overheated.
3. node-drainer evicted the sample GPU workload, which Kubernetes restarted on a
   healthy GPU server.
4. When the GPU cooled, the next health check passed and NVSentinel uncordoned
   `worker4` about 25 seconds later. No restart was needed, because the thermal
   margin is a live reading, not a latched error.

## Limits of the simulation

- Mokka 0.7.0's B200 profile reports GPU-to-GPU links as PCIe (`PIX`), not NVLink. A
  real B200 server has NVLink; the page labels this as a gap in the mock.
- No InfiniBand switches are simulated. Each Mokka install (one per GPU type) runs its
  own mock InfiniBand fabric, so card-to-card links are only discovered within a
  fabric.
- The GPUs run no real work. Readings such as temperature, power and utilization are
  generated by the mock, so the lab tests detection and response logic, not
  performance.
