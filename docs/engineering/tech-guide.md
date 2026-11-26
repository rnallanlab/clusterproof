# ClusterProof tech guide: tools and terms

Nov 24, 2026

This is a quick-reference guide to every tool and term used across the ClusterProof docs. Start with the layer diagram to see where each piece fits, read the concept explainers for the big ideas, and use the glossary tables as a lookup. To learn these technologies hands-on, follow the [technical learning paths](../learning/technical-learning-paths.md) alongside the 12-week build plan. Each glossary entry says where the term shows up in ClusterProof, so you know why it matters.

## 1. How the pieces fit

Every technology in the project sits in one of seven layers. ClusterProof lives at the top and tests the layers below it.

![technology layers · real vs. faked in your lab](images/tech-layers.png)

technology layers · real vs. faked in your lab

Your two Macs run the top three layers for real. Mokka and your replay shims stand in for the three GPU layers, which is why you can build without GPUs. The facility layer is outside the lab; you learn it from reading (path 6).

## 2. Concept explainers

Short explanations of the ideas behind the main tools, written for an experienced engineer catching up. Each one covers what the thing is, the mental model that makes it click, and why it matters for ClusterProof.

### Containers, and why a Mac needs a Linux VM

A **container** is an ordinary Linux process that the kernel fences off so it sees only its own files, processes and network. Two Linux kernel features do the fencing: **namespaces** give the process its own isolated view of the system, and **cgroups** cap how much CPU and memory it can use. There's no separate operating system inside, which is why containers start in a second and are far lighter than virtual machines.

- An **image** is the packaged, read-only template: your app plus every library it needs. A **container** is a running instance of an image. A **registry** (Docker Hub, GitHub's ghcr.io) stores images.

- **macOS is not Linux.** It descends from BSD Unix, so the terminal feels the same, but its kernel has no namespaces or cgroups, and it can't run Linux programs directly. Every Mac container tool therefore runs a small hidden **Linux virtual machine**. **OrbStack**, Docker Desktop and Colima are three packagings of that VM plus the Docker engine.

- **On Linux** containers run natively with nothing extra. **On Windows**, WSL2 provides a built-in Linux kernel that plays OrbStack's role.

- **One catch:** Apple Silicon Macs run arm64 Linux, while most customer servers are x86 (amd64). That's why ClusterProof builds its agent image for both.

- **Why it matters:** the agent ships as a container image, and the whole lab (kind, Slurm, Mokka) runs in containers on the Mac mini.

### Kubernetes

Kubernetes runs containers across many machines and keeps them in the state you asked for. The mental model is a **thermostat**: you declare the desired state ("run 3 copies of this container"), and controllers keep comparing it with reality and fixing any difference. If a machine dies, its containers get restarted elsewhere without anyone intervening.

- **Control plane** (the brain): the **API server**, which every command goes through; **etcd**, the database holding desired state; the **scheduler**, which picks a node for each new container; and **controllers**, the thermostat loops.

- **Nodes** (the workers): each runs a **kubelet** agent that starts and watches containers on that machine.

- **The objects you'll use:** a **Pod** is one or more containers scheduled together; a **Job** runs pods to completion, which is how ClusterProof runs a test; a **DaemonSet** runs one pod on every node, a natural fit for a per-node agent; a **Namespace** is a folder for grouping things.

- **How you drive it:** write YAML manifests, then kubectl apply -f. **Helm** packages many manifests into one installable chart.

- **Operators** are custom controllers that teach Kubernetes new kinds of objects. NVIDIA's GPU Operator and Cluster Readiness Engine are both operators.

- **GPUs:** a **device plugin** tells Kubernetes how many GPUs each node has, so a pod can request nvidia.com/gpu: 8 and the scheduler places it on a node with 8 free GPUs.

- **Why it matters:** many customers run their GPU clusters on Kubernetes, so ClusterProof must be able to dispatch its tests as Kubernetes Jobs.

### kind

Kubernetes is software that needs machines to run on. A real cluster spans many servers, but your Mac is one machine. **kind** ("Kubernetes in Docker") makes each Kubernetes node a Docker container, so one Mac can host a control plane plus several workers that behave like separate machines.

- Same idea as minikube, which you've used, but kind does multi-node clusters cleanly. The Kubernetes project uses it to test Kubernetes itself, and Mokka's guides use it.

- Clusters take about a minute to create and seconds to delete, so break things freely and recreate them.

- **The stack on your Mac mini:** macOS, then OrbStack's Linux VM and Docker engine, then kind's node containers, then Kubernetes, then your pods.

- **Limits:** it's for testing logic, not performance, and by default its API is reachable only from the Mac mini itself (see the Build plan's notes on remote access).

### Slurm

Slurm is the job scheduler of the supercomputing world: a queue that decides who gets which machines, when, and for how long. Most supercomputers and many AI training clusters use it.

- **The workflow:** write a short job script saying what you need ("4 nodes, 8 GPUs each, 12 hours") and what to run; submit it with sbatch; Slurm queues it, reserves all the machines at the same moment when they're free, runs the job, then releases them.

- **Parts:** slurmctld is the central controller; slurmd runs on every compute node; slurmdbd keeps accounting records. **Partitions** are named groups of nodes, like separate queues.

- **Everyday commands:** sbatch (submit a script), srun (run a job step), squeue (see the queue), sinfo (see nodes), scancel (cancel a job).

- **GPUs** are requested as generic resources, for example --gpus-per-node=8.

A minimal job script:

\#!/bin/bash  
\#SBATCH --nodes=4  
\#SBATCH --gpus-per-node=8  
\#SBATCH --time=12:00:00  
srun python train.py

**Slurm vs. Kubernetes:**

|                | Slurm                                                                | Kubernetes                                      |
|----------------|----------------------------------------------------------------------|-------------------------------------------------|
| Built for      | Batch jobs that start, run hard and finish                           | Long-running services that should stay up       |
| Unit of work   | A job, usually whole machines                                        | A pod of containers                             |
| Strength       | Reserving many machines at the same moment, fair sharing among users | Self-healing, rolling updates, a huge ecosystem |
| Typical AI use | Large training runs                                                  | Serving models, mixed workloads                 |

Many AI companies run Slurm for training and Kubernetes for serving, and some run both. That's why ClusterProof dispatches through either one, or plain SSH.

### NVML, nvidia-smi and DCGM: how GPU health is read

Three layers stack on top of the NVIDIA driver, each building on the one below.

1.  **NVML** (NVIDIA Management Library) is a C library that ships with the driver. Any program can call it to read a GPU's state: temperature, power draw, memory in use, clock speeds, error counts, throttling reasons. Think of it as the GPU's instrument panel, exposed as an API.

2.  **nvidia-smi** is NVIDIA's command-line tool built on NVML. nvidia-smi gives a one-screen summary; nvidia-smi -q dumps every detail, and adding -x makes it XML that scripts can parse.

3.  **DCGM** (Data Center GPU Manager) is a background service built for fleets. It watches many GPUs continuously, runs **health checks**, sets alerts, and runs **active diagnostics** (dcgmi diag) that put real load on a GPU, at levels 1 (seconds) to 4 (long, including a full memory test). **dcgm-exporter** publishes DCGM's readings for Prometheus.

**The key distinction:** reading NVML is *passive*, like checking a car's dashboard. Running dcgmi diag is *active*, like a test drive. ClusterProof does both: passive checks for inventory and health, active diagnostics for burn-in.

**Why it matters:** because nvidia-smi and DCGM both sit on top of NVML, faking NVML (which Mokka does) makes the whole stack above it report simulated GPUs.

### How GPUs fail: the signals to look for

GPUs rarely just stop. They usually announce trouble through a handful of signals, and recognizing them is most of the job.

- **Xid errors:** numbered error codes the NVIDIA driver writes to the system log when something goes wrong. A few matter most: **Xid 79**, the GPU has fallen off the bus (it stopped responding); **Xid 48**, an uncorrectable memory error; **Xid 74**, an NVLink error. NVIDIA's Xid reference lists them all, with the recommended action for each.

- **ECC memory errors:** GPU memory automatically fixes single flipped bits (*correctable* errors). A steady rise in correctable errors is an early warning. An *uncorrectable* error means data was lost; the GPU needs attention and often an RMA (return to the vendor).

- **Memory retirement and row remapping:** after errors, the GPU can permanently fence off bad memory rows. A few are normal; many, or a remapping "pending" or "failed" state, means the GPU should be pulled.

- **Throttle reasons:** the GPU reports *why* it's running slower than its maximum speed: too hot, power-capped, or a hardware slowdown signal. Throttling under load usually points to cooling or power problems.

- **Link degradation:** a PCIe or network link running at lower speed or width than it should, often from a loose cable or a bad port.

**Why it matters:** each signal maps to a fault in the ClusterProof fault library and to a specific fix in the report.

### Distributed training and all-reduce: why one slow link hurts everyone

A large model is trained on many GPUs at once. In the most common setup (**data parallelism**), every GPU holds a copy of the model and processes a different slice of the data. After each step, all GPUs must combine what they learned (their *gradients*) so that every copy stays identical. That combining operation is called **all-reduce**: every GPU contributes its numbers, and every GPU ends up with the combined result.

- **It's synchronous.** No GPU can start the next step until the all-reduce finishes, so the whole cluster moves at the speed of its *slowest* GPU or link. One degraded cable can slow thousands of GPUs.

- **It's also fragile.** If any one GPU fails, the whole job typically stops and restarts from its last saved checkpoint. That's why Meta's Llama 3 training run counted hundreds of interruptions, most caused by hardware.

- **NCCL** is NVIDIA's library that performs all-reduce and other collective operations efficiently, choosing patterns such as passing data around a **ring** or up and down a **tree**.

- **nccl-tests** benchmarks these operations and reports two numbers. **Algorithm bandwidth** is data size divided by time. **Bus bandwidth** adjusts that for the communication pattern, so it can be compared directly with the hardware's link speed. Bus bandwidth is the one to watch.

**Why it matters:** this is exactly why acceptance testing pays for itself. A single bad node or link found before a long training run saves the whole run.

### NVLink, InfiniBand, RoCE and RDMA: how GPUs talk to each other

There are two networks in an AI cluster, and it helps to keep them apart.

- **Scale-up, inside a server: NVLink.** NVIDIA's direct GPU-to-GPU links, much faster than PCIe. **NVSwitch** chips connect all 8 GPUs in a server to each other at full speed. An H100 has 900 GB/s of total NVLink bandwidth.

- **Scale-out, between servers: InfiniBand or RoCE.** A separate high-speed network connects the servers. Typically each GPU gets its own network card, and all GPU-0s across servers share one network, all GPU-1s another, and so on. These are called **rails**. InfiniBand is the traditional choice; **RoCE** delivers similar capability over Ethernet. Current links run at 400 Gb/s per port.

- **RDMA** (remote direct memory access) is the trick both use: one server reads or writes another's memory directly, without involving either operating system or CPU in the data path. **GPUDirect RDMA** goes further, moving data straight between a GPU and the network card.

- **Units trap:** network speeds are quoted in **gigabits** per second (Gb/s) and GPU links often in **gigabytes** per second (GB/s). A byte is 8 bits, so 400 Gb/s is 50 GB/s.

**Why it matters:** ClusterProof tests both networks. NVLink tests check inside each node; per-link fabric tests (ib_write_bw) and nccl-tests check between nodes, rail by rail.

### Mokka: faking a GPU convincingly

Mokka works like a flight simulator's instrument panel: the dials are real, the plane isn't. It swaps the driver's NVML library (libnvidia-ml.so) for a fake one that reads its GPU descriptions from a YAML file. Because the real nvidia-smi, DCGM and Kubernetes device plugins all read GPUs through NVML, they all report the simulated GPUs without knowing anything changed.

- **Profiles** describe a GPU model: its name, memory, clocks, NVLink layout and so on.

- **nvml-mock-ctl** changes the simulated state while it runs: raise a temperature, inject an Xid or ECC error, make a GPU disappear. That's how you plant faults.

- **On Kubernetes**, a Helm chart installs it on every node, so pods see simulated GPUs.

- **Limits:** nothing computes. CUDA programs, NCCL traffic and benchmarks can't run, and no performance numbers are real.

**Why it matters:** it lets you build and test the inventory, health and telemetry parts of ClusterProof with no GPU at all.

### KWOK and the fake GPU operator: faking scale

Mokka fakes what's *on* a node; KWOK fakes the nodes themselves. **KWOK** (Kubernetes WithOut Kubelet) creates node and pod records in Kubernetes that look real to the control plane, but no machine or container behind them actually runs anything. A Mac mini can pretend to have hundreds or thousands of nodes. The **fake GPU operator** then makes those pretend nodes advertise GPUs to the scheduler.

**Why it matters:** use it to check that ClusterProof can plan and track a run across 500 nodes, such as batching, timeouts and progress reporting, not to run actual tests.

### Record and replay: faking what can't be simulated

Some tools can't be faked by Mokka because they need real GPUs to compute or communicate: nccl-tests, ib_write_bw, gpu-burn and dcgmi diag. For these you use **replay shims**.

1.  **Record:** on a real machine, run the tool once and save its exact output as a **fixture** file.

2.  **Shim:** write a tiny script with the *same name* as the real tool (for example all_reduce_perf) that prints a fixture instead of running anything.

3.  **Swap:** put the shim's folder first on the PATH in your lab, so ClusterProof runs the shim without knowing. On a real cluster, the real tool is found instead.

4.  **Plant faults:** copy a fixture and edit it, for example lowering one link's bandwidth by half, so the shim can replay a broken cluster on demand.

**Why it matters:** your parsing and pass/fail logic get fully tested, and the code path is identical to the real one.

### Prometheus and Grafana: watching a cluster live

**Prometheus** is a database built for numbers that change over time, called *time series*. It works by **pulling**: every few seconds it visits each **exporter**, a small service that publishes current readings at a /metrics web address, and stores what it finds. Each reading carries **labels** (node, GPU number, model), so you can slice the data any way. You query it with a language called **PromQL**, for example "average GPU temperature per node over the last 10 minutes."

**Grafana** sits on top and turns those queries into dashboards and alerts.

**Why it matters:** customers already run this stack. dcgm-exporter feeds GPU readings into it, ClusterProof can publish its own test metrics the same way, and a Grafana dashboard makes a burn-in run easy to watch and to demo.

## 3. Glossary: GPU hardware and interconnects

| Term                   | What it is                                                                                                                                    | Where it shows up in ClusterProof              |
|------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------|
| GPU                    | A chip with thousands of small cores built for parallel math; does the actual AI work                                                         | The thing being tested                         |
| H100, H200, B200, B300 | NVIDIA data center GPU generations (Hopper, then Blackwell)                                                                                   | Hardware models in the baseline profiles       |
| MI300X                 | AMD's competing data center GPU                                                                                                               | The second vendor for the vendor-neutral claim |
| HBM                    | High-bandwidth memory stacked right next to the GPU                                                                                           | Memory tests; where ECC errors come from       |
| ECC                    | Error-correcting code: detects and fixes flipped memory bits. Uncorrectable errors mean a bad GPU                                             | Fault F4                                       |
| Xid error              | An error code the NVIDIA driver logs when a GPU misbehaves. Xid 79 means the GPU fell off the bus; Xid 48 means an uncorrectable memory error | Faults F3 and F4                               |
| PCIe                   | The standard bus connecting GPUs and network cards to the CPU                                                                                 | Bandwidth tests inside each node               |
| NVLink, NVSwitch       | NVIDIA's fast GPU-to-GPU links inside a server; NVSwitch connects all GPUs to each other                                                      | NVLink plugin; fault F7                        |
| InfiniBand (IB)        | A very fast, low-latency network between servers; the standard for AI training clusters                                                       | Fabric plugin; fault F8                        |
| RoCE                   | RDMA over Converged Ethernet: the same direct-memory networking, run over Ethernet                                                            | Fabric alternative to InfiniBand               |
| RDMA                   | Remote direct memory access: one server reads or writes another's memory without involving its CPU                                            | Why fabric tests measure what they measure     |
| HCA, NIC               | The network card in each server; InfiniBand calls it a host channel adapter                                                                   | Mokka simulates a synthetic one                |
| Fabric, rail           | The switches and links connecting all the GPUs. A "rail" is a separate network for each GPU position across servers                           | Per-link fabric tests                          |
| Thermal throttling     | A GPU slowing itself down to avoid overheating                                                                                                | Fault F5                                       |
| Power capping          | A configured limit on how much power a GPU may draw                                                                                           | Fault F6                                       |

## 4. Glossary: GPU software from NVIDIA and AMD

| Term                             | What it is                                                                                                                       | Where it shows up in ClusterProof                          |
|----------------------------------|----------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------|
| NVIDIA driver                    | The low-level software that runs the GPU; version mismatches across nodes are a common silent fault                              | Fault F1                                                   |
| NVML                             | NVIDIA Management Library: the driver's programming interface for reading GPU state (temperature, memory, errors, clocks, power) | The core data source; Mokka fakes it                       |
| nvidia-smi                       | The command-line tool built on NVML that prints GPU status                                                                       | Inventory plugin                                           |
| DCGM                             | Data Center GPU Manager: NVIDIA's suite for monitoring, health checks and diagnostics across many GPUs                           | GPU health plugin                                          |
| dcgmi diag                       | DCGM's active diagnostic test, run at levels 1 to 4; level 4 adds a memory test                                                  | Replayed in the lab; real on the rented machine in month 2 |
| dcgm-exporter                    | Publishes DCGM metrics for Prometheus to collect                                                                                 | Telemetry plugin and Grafana dashboards                    |
| CUDA                             | NVIDIA's platform for programming GPUs                                                                                           | The workload layer; not simulated                          |
| NCCL ("nickel")                  | NVIDIA Collective Communications Library: how GPUs exchange data during training                                                 | Fabric and workload tests                                  |
| All-reduce                       | The collective step where every GPU combines and shares its results; the heart of distributed training                           | What nccl-tests measures                                   |
| nccl-tests                       | NVIDIA's benchmarks for NCCL; they report "bus bandwidth"                                                                        | Fault F9                                                   |
| perftest (ib_write_bw)           | Tools that measure raw InfiniBand or RoCE bandwidth and latency per link                                                         | Fault F8                                                   |
| gpu-burn                         | An open-source stress test that runs GPUs at full load for hours                                                                 | Fault F10                                                  |
| NVIDIA GPU Operator              | A Kubernetes add-on that installs drivers and GPU tools on cluster nodes                                                         | How customers' Kubernetes clusters are set up              |
| Cluster Readiness Engine (NVCRE) | NVIDIA's open-source Kubernetes controller for GPU burn-in and readiness                                                         | The main competitor; build on it, not against it           |
| NVSentinel, Fleet Intelligence   | NVIDIA's tools for GPU health monitoring and self-healing                                                                        | What not to rebuild                                        |
| ROCm                             | AMD's GPU software platform; CUDA's counterpart                                                                                  | AMD support                                                |
| amd-smi, RCCL                    | AMD's equivalents of nvidia-smi and NCCL                                                                                         | AMD adapters                                               |
| ROCm Validation Suite (RVS), CVF | AMD's diagnostics and its cluster validation framework                                                                           | AMD equivalents of dcgmi diag and NVCRE                    |
| vLLM                             | An open-source engine for serving large language models                                                                          | A learning project, not part of ClusterProof               |

**Network fabric and bandwidth tools** (added after the strategy review: fault isolation needs the network's own data, not just GPU data)

| Term                 | What it is                                                                                                         | Where it shows up in ClusterProof                                                                       |
|----------------------|--------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| nvbandwidth          | NVIDIA's open-source tool that measures memory copy bandwidth between GPUs, and between GPU and CPU                | Health check: confirms each node's NVLink and PCIe paths hit expected speed                             |
| ibdiagnet            | NVIDIA's InfiniBand fabric scanner: walks every switch and link, reporting errors, degraded links and wrong speeds | Fabric plugin: points a slow-training finding at a specific cable or port                               |
| UFM                  | NVIDIA's Unified Fabric Manager, the management and monitoring software for InfiniBand fabrics                     | Fabric plugin: read-only source of link health and congestion history, where the customer grants access |
| Switch port counters | Per-port error and traffic counters kept by every network switch (symbol errors, link downs, discards)             | Evidence for or against a network cause in the report                                                   |
| Netdata              | Open-source, real-time monitoring agent with low setup effort                                                      | Optional: quick per-node view during an investigation                                                   |
| rntop                | Small open-source tool that shows live RDMA network traffic per interface                                          | Optional: watch fabric traffic while nccl-tests run                                                     |

## 5. Glossary: clusters, containers and orchestration

| Term                            | What it is                                                                                                  | Where it shows up in ClusterProof           |
|---------------------------------|-------------------------------------------------------------------------------------------------------------|---------------------------------------------|
| Linux                           | The operating system on nearly every GPU server                                                             | Everything runs on it                       |
| Container, Docker               | An app packaged with everything it needs, running isolated from the rest of the machine                     | The agent ships as a container image        |
| OrbStack                        | A lightweight way to run Docker and Linux on a Mac                                                          | Runs your lab                               |
| Kubernetes (K8s)                | The system that runs containers across many machines                                                        | One of three ways to dispatch tests         |
| Pod, Job, node                  | Kubernetes units: a pod is one or more running containers, a Job runs until finished, a node is one machine | The agent runs as a Job on each node        |
| kubectl, Helm, k9s              | The Kubernetes command line, its package manager, and a live terminal view of a cluster                     | Daily lab tools                             |
| kind                            | Kubernetes in Docker: a full Kubernetes cluster running inside containers                                   | Your lab cluster                            |
| Device plugin                   | A Kubernetes add-on that tells the scheduler which nodes have GPUs                                          | Mokka and the fake GPU operator provide one |
| Slurm                           | The job scheduler used by most supercomputers and many AI training clusters                                 | The second dispatch target                  |
| sbatch, srun, slurmctld, slurmd | Submit a batch job, run a job step, the controller service, and the service on each node                    | Slurm dispatch                              |
| SSH, bare metal                 | Logging straight into servers with no orchestrator in between                                               | The third dispatch target                   |
| Burn-in, acceptance testing     | Running stress tests on new hardware before it's handed over or paid for                                    | What ClusterProof automates                 |

## 6. Glossary: the simulation lab

| Term                     | What it is                                                                                                                                                  | Where it shows up in ClusterProof             |
|--------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------|
| Mokka                    | NVIDIA's open-source simulator of GPU software interfaces (NVML, nvidia-smi, DCGM, NVLink, InfiniBand cards) on machines with no GPUs, with fault injection | The core of the lab                           |
| nvml-mock, nvml-mock-ctl | Mokka's fake NVML library, and its command for changing simulated GPU state while running                                                                   | Planting faults F1 to F7                      |
| KWOK                     | Kubernetes WithOut Kubelet: simulates thousands of Kubernetes nodes without running them                                                                    | Scale tests                                   |
| Fake GPU operator        | Run:ai's tool that makes simulated nodes advertise GPUs to the Kubernetes scheduler                                                                         | Scale tests, with KWOK                        |
| slurm-docker-cluster     | A real Slurm cluster running in Docker containers                                                                                                           | Slurm dispatch tests                          |
| Replay shim              | Your own small script, named like a real tool (for example all_reduce_perf), that prints recorded output                                                    | Faults F8 to F10                              |
| Fixture, golden file     | Saved output used as test input or as the expected result                                                                                                   | The automated test suite                      |
| Fault injection          | Deliberately creating a failure to prove your tool detects it                                                                                               | The fault library                             |
| fio                      | Flexible I/O tester: measures storage throughput and latency, for real                                                                                      | Storage plugin; fault F11                     |
| ASTRA-sim, SimAI         | Research simulators that estimate distributed training performance                                                                                          | Optional source of expected bandwidth numbers |

## 7. Glossary: your software stack and everyday tools

| Term                            | What it is                                                                                        | Where it shows up in ClusterProof                     |
|---------------------------------|---------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| Python 3.12, uv                 | The main language, and a fast tool that manages Python versions and packages                      | Everything you write                                  |
| Typer, Rich                     | A library for building command-line tools, and one for readable terminal output                   | The clusterproof command                              |
| Pydantic                        | Defines data models and validates data; exports JSON Schema                                       | The structured result every test emits                |
| asyncssh                        | A Python library for running commands on many servers at once over SSH                            | Bare-metal dispatch                                   |
| YAML                            | A human-readable configuration format                                                             | Baseline profiles per hardware model                  |
| DuckDB                          | A fast analytics database that runs inside your program, like SQLite for analysis                 | Results store                                         |
| Jinja2, WeasyPrint              | HTML templates, and a converter from HTML to PDF                                                  | The report and certificate                            |
| Ed25519, cryptography, Sigstore | A digital-signature algorithm, the Python library that implements it, and an open signing service | Tamper-evident certificates                           |
| Prometheus, Grafana             | A database for time-series metrics, and dashboards on top of it                                   | Live monitoring                                       |
| pytest, Hypothesis              | Python's main test framework, and a tool that generates test cases automatically                  | Fault-library tests                                   |
| ruff, mypy, pre-commit          | A fast linter and formatter, a type checker, and hooks that run them before each commit           | Code quality                                          |
| Git, GitHub, gh, GitHub Actions | Version control, code hosting, its command line, and its automation service                       | Repo and CI                                           |
| Self-hosted runner              | Your own machine running GitHub Actions jobs                                                      | The Mac mini runs nightly cluster tests               |
| docker buildx                   | Builds container images for several processor types at once (amd64 and arm64)                     | Agent images for customers' x86 servers and your Macs |
| Homebrew                        | The standard package manager for Macs                                                             | Installing everything                                 |
| Tailscale, WireGuard            | A private network linking your devices anywhere, built on the WireGuard encryption protocol       | Reaching the Mac mini from outside home               |
| SSH keys                        | Key pairs for passwordless, secure login                                                          | Laptop to Mac mini, controller to agents              |
| Claude Code                     | An AI coding assistant that works in your terminal                                                | Writing code, git and GitHub tasks                    |

## 8. Glossary: data center and facility terms

| Term                            | What it is                                                                                                                        | Where it shows up                                    |
|---------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------|
| Hyperscaler, neocloud, colo     | The giant clouds (AWS, Microsoft, Google), GPU-focused clouds (CoreWeave, Lambda), and colocation sites that rent space and power | The kinds of operators in the Landscape research tab |
| MW, GW                          | Megawatts and gigawatts: how data center size is measured                                                                         | Market research                                      |
| PUE                             | Power usage effectiveness: total facility power divided by IT power; 1.0 is perfect                                               | Facility efficiency                                  |
| UPS                             | Uninterruptible power supply: batteries that bridge power outages                                                                 | Facility basics                                      |
| Tier I to IV                    | Uptime Institute's classes of data center redundancy                                                                              | Facility basics                                      |
| DCIM                            | Data center infrastructure management: software monitoring power, cooling and space                                               | The market map in the Research & Plan tab            |
| Liquid cooling, cold plate, CDU | Cooling with liquid instead of air: plates on the chips, and a coolant distribution unit feeding them                             | Facility-side context for GPU throttling             |
| Rack density                    | Power per rack in kilowatts; AI racks draw far more than traditional ones                                                         | Why cooling is changing                              |
| Interconnection queue           | The waiting line to connect a new site to the electric grid                                                                       | The power bottleneck                                 |
| RMA                             | Return merchandise authorization: sending faulty hardware back to the vendor                                                      | Report recommendations                               |

## 9. Communities and ongoing reading

Join two or three of these early: they double as learning resources and as places to meet future customers.

| Where                                     | Why                                                           |
|-------------------------------------------|---------------------------------------------------------------|
| GPU MODE (Discord and YouTube lectures)   | Active community for GPU programming and performance          |
| MLOps Community (Slack)                   | ML platform and infrastructure engineers; good for interviews |
| Kubernetes community Slack                | Help with Kubernetes, device plugins and GPU scheduling       |
| NVIDIA Developer Forums                   | Direct answers on DCGM, drivers and networking                |
| Slurm users mailing list                  | Where Slurm administrators discuss real problems              |
| SemiAnalysis newsletter                   | Neocloud ratings (ClusterMAX) and AI infrastructure economics |
| Data Center Dynamics, Utility Dive        | Industry news on the buildout, power and cooling              |
| KubeCon and SC conference talks (YouTube) | Free recordings of how large operators run GPU clusters       |
