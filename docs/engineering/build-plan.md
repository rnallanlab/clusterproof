# ClusterProof build plan: simulation lab and software

Nov 24, 2026

**Bottom line:** you can build most of ClusterProof on your Mac and Mac mini, with no GPUs and almost no spending. Two things make that possible. NVIDIA's own open-source GPU simulator, [Mokka](https://nvidia.github.io/k8s-test-infra/), fakes the GPU software interfaces your tool reads, including injected faults. For tests it can't fake, you record real tool output once and replay it. Write the code in Python, run the lab on the Mac mini, and spend your first real GPU money in month 2: about $100–$300 for a few hours on a rented 8-GPU machine.

## 1. Strategy

Six principles keep the simulation honest, so the code you write on Macs works unchanged on real clusters.

1.  **Simulate the interfaces, not the hardware.** Your tool never touches a GPU directly. It runs commands and reads the driver's management interface (NVML) and NVIDIA's monitoring service (DCGM). Mokka simulates exactly those interfaces; it does not run GPU computation or measure real performance.

2.  **One code path, two backends.** Every test plugin runs the same commands. Only the backend changes: real tools on a real cluster, simulated tools in your lab. If the simulated path is special-cased, real runs will surprise you.

3.  **Record and replay what can't be simulated.** Network benchmarks (NCCL tests, InfiniBand bandwidth), DCGM's active diagnostics and GPU stress tests need real GPUs. Record their output once, replay it, and edit copies to plant faults.

4.  **The fault library is the core asset.** Every failure you can plant and catch is a test case and a demo. Add each real-world failure you read about or hear about in conversations.

5.  **Use real software wherever it's free.** Kubernetes and Slurm run for real in containers, storage tests (fio) run on real disks, and SSH runs between two real machines.

6.  **Design for vendor neutrality, ship NVIDIA first.** Keep NVIDIA-specific parsing behind adapters, so AMD's equivalents (amd-smi, RCCL, the ROCm validation suite) slot in later.

## 2. Your lab: two Macs, two roles

Use the MacBook to write code and the Mac mini as an always-on lab server. Together they also make a real two-machine network for testing.

| Machine       | Role                       | What runs on it                                                                                                                                                                               |
|---------------|----------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| MacBook       | Development                | Code editor and Claude Code, Python, unit tests, a small Kubernetes cluster for quick checks                                                                                                  |
| Mac mini      | Always-on lab server       | Kubernetes cluster with Mokka (4–8 simulated nodes of 8 GPUs each), KWOK for hundreds of fake nodes, Slurm in Docker, Prometheus and Grafana, a GitHub Actions runner for nightly fault tests |
| Both together | A real two-machine network | An agent on each Mac and the controller on one. Tests real remote dispatch, timeouts and a node going offline (turn off one Mac's Wi-Fi mid-run)                                              |

**Assumptions:** both Macs have Apple Silicon. Linux-only tools run inside Linux containers through OrbStack, a lightweight Docker replacement for Macs. Aim for 16 GB or more of memory on the Mac mini; a few-node Kubernetes cluster in containers uses roughly 2–4 GB (my estimate). Install Tailscale on both Macs so you can reach the Mac mini from anywhere.

## 3. Architecture

A controller sends tests to an agent on every node, and the agent's plugins run the same commands whether the backend is real or simulated.

![ClusterProof architecture · real and simulated backends](images/architecture.png)

ClusterProof architecture · real and simulated backends

Results flow to one store, an evaluator compares them with baselines for that hardware model, and the report turns the comparison into a pass/fail certificate and a fix list.

**The report promises fault isolation, not root cause.** Each finding is labeled a *confirmed fault*, a *likely cause* or an *open hypothesis*, and carries its supporting evidence, contradicting evidence, the recommended next test, and a confidence level. Rules and baselines decide findings; an LLM may only help explain them.

**Network fabric data is a first-class source.** GPU tools can show that the problem lies *between* nodes, but not which switch, cable or port. That needs the network's own tools: for InfiniBand, NVIDIA's **ibdiagnet** (a fabric-wide scan for bad links and errors) and **UFM** (its fabric management software), plus switch port counters. Plan a fabric plugin that reads them, and ask for this access in every pilot.

**First scope:** NVIDIA GPUs, Linux, NCCL, and one problem class: slow multi-node training. AMD adapters come later.

## 4. Simulation stack

Mokka does the heavy lifting; your own replay shims cover the network and stress tests it can't simulate. Every tool below is free.

| Layer                             | What it simulates                                                                                                                                                                                                                                                              | Tool                                                                                                                                 | On Apple Silicon                                                                                                                             | How realistic                                    |
|-----------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------|
| Linux on the Mac                  | Container runtime                                                                                                                                                                                                                                                              | [OrbStack](https://orbstack.dev) (or Docker Desktop, Colima)                                                                         | Yes                                                                                                                                          | Real Linux                                       |
| Kubernetes                        | A multi-node cluster in containers                                                                                                                                                                                                                                             | [kind](https://kind.sigs.k8s.io)                                                                                                     | Yes                                                                                                                                          | Real Kubernetes                                  |
| GPU driver and monitoring         | NVML, nvidia-smi, DCGM and dcgm-exporter, NVLink state and counters, NVSwitch and Fabric Manager state, synthetic InfiniBand cards and fabric; faults: device loss, Xid errors, ECC errors, temperature, power, utilization, clocks, GPU-side NVLink errors (per Mokka's docs) | [NVIDIA Mokka](https://nvidia.github.io/k8s-test-infra/) (nvml-mock)                                                                 | Not stated in [Mokka's docs](https://nvidia.github.io/k8s-test-infra/); confirm its images run on arm64 (Apple Silicon) before relying on it | High for state and telemetry; no GPU computation |
| Scale                             | Hundreds of fake GPU nodes for scheduling and dispatch tests                                                                                                                                                                                                                   | [KWOK](https://kwok.sigs.k8s.io) plus Run:ai's [fake GPU operator](https://docs.nvidia.com/nvcf/dev/compute-plane/fake-gpu-operator) | KWOK yes; check the operator's images                                                                                                        | Scheduling only                                  |
| Slurm                             | A controller and compute nodes                                                                                                                                                                                                                                                 | [slurm-docker-cluster](https://github.com/giovtorres/slurm-docker-cluster)                                                           | Yes: prebuilt amd64 and arm64 images ([Docker Hub](https://hub.docker.com/r/giovtorres/slurm-docker-cluster))                                | Real Slurm                                       |
| GPU stress and network benchmarks | dcgmi diag, gpu-burn, nccl-tests, ib_write_bw                                                                                                                                                                                                                                  | Your own replay shims: small scripts with the real tools' names that print recorded output, plus fault variants                      | Yes                                                                                                                                          | As good as your recordings                       |
| Storage                           | Shared filesystem throughput and latency                                                                                                                                                                                                                                       | fio on real container volumes; add latency with Linux traffic and I/O limits                                                         | Yes                                                                                                                                          | Real                                             |
| Expected network performance      | What bandwidth a healthy cluster should reach                                                                                                                                                                                                                                  | [ASTRA-sim](https://github.com/astra-sim/astra-sim), [SimAI](https://github.com/aliyun/SimAI)                                        | Inside a Linux VM; optional, later                                                                                                           | Estimates only                                   |
| Multi-machine                     | Remote dispatch, timeouts, offline nodes                                                                                                                                                                                                                                       | Your two Macs plus Tailscale                                                                                                         | Yes                                                                                                                                          | Real                                             |

**One limitation to plan around:** nothing here measures real GPU or network *performance*. Pass/fail thresholds come from vendor specifications at first, then from the real outputs you record on the rented machine in month 2.

## 5. Software stack

Python for everything at first, because you can move fast in it and the AI infrastructure world reads it. Consider Go later only if you build a native Kubernetes operator.

| Purpose                | Choice                                                                                 | Why                                                                       |
|------------------------|----------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| Language and packaging | Python 3.12 with [uv](https://docs.astral.sh/uv/)                                      | One fast tool for Python versions, dependencies and builds                |
| Command-line interface | Typer and Rich                                                                         | Clean commands (clusterproof run --suite acceptance) with readable output |
| Result format          | Pydantic models, exported as JSON Schema                                               | Every test emits the same structured result, whatever backend ran it      |
| Remote execution       | asyncssh (bare metal), the Kubernetes Python client (Jobs), Slurm's sbatch or REST API | Covers the three ways customers run clusters                              |
| Baselines              | YAML profiles per hardware model (for example H100 SXM, 8 GPUs, InfiniBand)            | Thresholds live in data, not code, so they're easy to review and update   |
| Storage                | DuckDB locally; Postgres later                                                         | Fast analysis of results across many runs with zero setup                 |
| Report                 | Jinja2 HTML templates converted to PDF with WeasyPrint                                 | One template gives a web view and a printable certificate                 |
| Signing                | Ed25519 signatures via Python's cryptography library; Sigstore later                   | Makes the certificate tamper-evident, which matters to buyers             |
| Live metrics           | prometheus-client, Prometheus, Grafana                                                 | Same monitoring stack customers already run                               |
| Agent packaging        | Container images built for both amd64 and arm64 with docker buildx                     | Runs on customer x86 servers and on your Macs                             |
| Tests and quality      | pytest, Hypothesis, golden-file fixtures; ruff, mypy, pre-commit                       | Each planted fault becomes an automated test                              |
| CI                     | GitHub Actions, with a self-hosted arm64 runner on the Mac mini for the cluster tests  | Cloud runners for unit tests; your lab for integration tests              |
| Everyday tools         | VS Code or Cursor, Claude Code, k9s, kubectl, helm, jq, yq, git, gh                    | k9s gives a live terminal view of the Kubernetes cluster                  |

## 6. Fault library: the first 12 planted faults

Each row becomes an automated test: plant the fault, run ClusterProof, and check that the report names the right node, the right part and the right fix. Mokka covers 7 of the 12; the rest use replay shims or real tools.

| \#  | Fault                                          | How to plant it                                            | What the report must say                                       |
|-----|------------------------------------------------|------------------------------------------------------------|----------------------------------------------------------------|
| F1  | One node has a different driver version        | Mokka profile override on one node                         | Inventory mismatch: node and expected vs. actual version       |
| F2  | One GPU is missing (7 of 8 visible)            | Mokka device loss                                          | Node fails: GPU count 7, expected 8                            |
| F3  | GPU fell off the bus (Xid 79)                  | Mokka Xid injection                                        | GPU failed: replace or reseat                                  |
| F4  | Uncorrectable memory error (Xid 48)            | Mokka ECC error injection                                  | GPU failed: memory error, send for RMA (return to vendor)      |
| F5  | GPU overheating and throttling under load      | Mokka temperature and clock injection (nvml-mock-ctl)      | GPU degraded: thermal throttling, check cooling                |
| F6  | Power limit set too low                        | Mokka power override                                       | Node misconfigured: power cap below spec                       |
| F7  | NVLink errors between two GPUs                 | Mokka NVLink error fault                                   | Link degraded: GPU pair and error count                        |
| F8  | One InfiniBand link at half speed              | Replay shim: edited ib_write_bw output                     | Fabric degraded: node, port, measured vs. expected bandwidth   |
| F9  | Cluster-wide NCCL bandwidth 30% below baseline | Replay shim: edited nccl-tests output                      | Cluster below baseline; run per-link tests to find the cause   |
| F10 | GPU fails the stress test after 2 hours        | Replay shim: gpu-burn output with errors partway through   | GPU failed under sustained load                                |
| F11 | Shared storage latency spike                   | Real fio against a deliberately throttled container volume | Storage below baseline: latency and throughput numbers         |
| F12 | A node goes offline mid-run                    | Real: stop a container, or turn off the Mac mini's Wi-Fi   | Run incomplete: node unreachable; other results still reported |

## 7. 12-week build plan

Learning and evidence come first, the prototype stays minimal, and real GPUs arrive in month 2. The goal by week 12 is evidence for or against hypotheses H1–H3 in the Landscape research tab, from the lab and from conversations, not a polished tool.

![12-week build plan · 4 phases, 3 gates](images/build-plan.png)

12-week build plan · 4 phases, 3 gates

Hold conversations with operators and renters alongside the build from week 1, using the tests listed for H1–H3, so the lab work answers questions people actually have.

**Learn on NVIDIA's own tools first** (added Nov 25, 2026; see the Landscape research tab). NVSentinel and NVCRE already cover much of what ClusterProof planned, so they come into the plan as learning steps and as building blocks ClusterProof calls, not as things to rebuild.

| When      | Step                                                                                                                                                                                   | What you learn                                                                                       | Done when                                                                             |
|-----------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| Weeks 1–2 | Install OrbStack and kind, then run NVSentinel's local fault-injection demo (it runs in a kind cluster with no GPU)                                                                    | Kubernetes operators, Helm, DCGM health events, the detect → quarantine → drain → remediate pipeline | You inject a fault and watch NVSentinel cordon the node                               |
| Weeks 2–4 | Read NVSentinel's architecture docs and source; try enabling quarantine and drain in the demo                                                                                          | How a production GPU-health system is structured; where it stops                                     | You can explain what it does and doesn't cover                                        |
| Weeks 3–4 | Read NVCRE's docs: certifications, workload runs, the report                                                                                                                           | Workload-driven readiness testing and node narrowing                                                 | You know what NVCRE's report contains                                                 |
| Month 2   | On the rented 8-GPU machine: run DCGM, nccl-tests and an NVCRE certification (if a small Kubernetes setup is practical), plus the ClusterProof prototype; save all outputs as fixtures | Real outputs from every tool, side by side                                                           | Fixtures recorded; you see first-hand where the tools agree and where they leave gaps |
| Ongoing   | Look for a first contribution to NVSentinel or Mokka (docs, the demo, a small fix)                                                                                                     | Open-source collaboration with NVIDIA's GPU-reliability teams                                        | One merged pull request                                                               |

## 8. Setup steps

About one afternoon per Mac. Install [Homebrew](https://brew.sh) first, and check each project's README for current versions before running these.

1.  **Base tools (both Macs):**

> brew install --cask orbstack visual-studio-code  
> brew install git gh uv kind kubectl helm k9s jq yq pango  
> brew install --cask tailscale  
> uv python install 3.12

pango is needed later for PDF reports.

2.  **Project skeleton (MacBook):**

> cd ~/lab/clusterproof  
> uv init --package .  
> uv add typer rich pydantic pyyaml jinja2 weasyprint duckdb asyncssh kubernetes prometheus-client cryptography  
> uv add --dev pytest pytest-cov hypothesis ruff mypy pre-commit

3.  **Kubernetes lab cluster (Mac mini):** create a kind cluster with one control-plane node and three workers.

> kind create cluster --name clusterproof-demo-cluster --config kind-4node.yaml

4.  **Simulated GPUs with Mokka (Mac mini):** follow the [Mokka quickstart](https://nvidia.github.io/k8s-test-infra/quickstart/). Its Helm install looks like this:

> helm install nvml-mock oci://ghcr.io/nvidia/k8s-test-infra/chart/nvml-mock \\  
> --namespace mokka --create-namespace --set gpu.profile=\<profile\>

Pick a GPU profile from its docs, then check that nvidia-smi inside a pod lists 8 GPUs.

5.  **Scale testing with KWOK (Mac mini, later):** install KWOK and the fake GPU operator using the [steps in NVIDIA's docs](https://docs.nvidia.com/nvcf/dev/compute-plane/fake-gpu-operator), to simulate hundreds of nodes.

6.  **Slurm (Mac mini):**

> git clone https://github.com/giovtorres/slurm-docker-cluster.git  
> cd slurm-docker-cluster && cp .env.example .env && docker compose up -d

7.  **Monitoring (Mac mini):** install Prometheus and Grafana with the kube-prometheus-stack Helm chart.

8.  **Nightly tests (Mac mini):** register it as a self-hosted GitHub Actions runner on your private repo, and schedule the fault-library tests every night.

9.  **Remote access:** sign both Macs into Tailscale and turn on Remote Login (SSH) on the Mac mini in System Settings, under General \> Sharing.

## 9. Going real: the first rented-GPU session (month 2)

One focused session of about 4 hours on one 8-GPU H100 machine costs roughly $130 at the November 2026 median of about $3.92 per GPU-hour ([AIMultiple](https://aimultiple.com/gpu-index)). Prepare everything in advance so no paid time is wasted.

- [ ] Before renting: one script that installs the agent, runs the full suite and saves every raw tool output

- [ ] Rent from a GPU cloud with per-minute or per-hour billing; prefer a machine with InfiniBand or fast networking

- [ ] Run the suite three times to see how much results vary between runs

- [ ] Save every raw output as new replay fixtures, labeled with the hardware model, driver and date

- [ ] Compare real outputs with your simulated assumptions and fix the parsers that broke

- [ ] Shut the machine down and confirm billing stopped

- [ ] Publish the "simulated vs. real: what my tool missed" write-up

Repeat later on an AMD MI300X machine to prove the vendor-neutral claim.

## 10. Decisions and to-dos

Technical decisions made so far, and what to revisit later. Product, naming and licensing
decisions live in the separate `clusterproof-business` repository.

| Decision                                                                                                                                                                                                                                                                       | Date         | Revisit when                                                                                                                    |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------|---------------------------------------------------------------------------------------------------------------------------------|
| **Build on NVIDIA's tools, don't rebuild them:** learn NVSentinel and NVCRE first; ClusterProof calls them and focuses on investigation logic and the report                                                                                                                   | Nov 25, 2026 | If NVIDIA's tools add fabric data and slow-cluster investigation, narrow ClusterProof further or shift to contributing upstream |
| Container runtime: **OrbStack**, free personal tier, for the quickest setup with the fewest surprises                                                                                                                                                                          | Nov 24, 2026 | Before the first paid work or forming a company; personal use is free, commercial use is not                                    |
| Kubernetes in the lab: **kind**, not OrbStack's built-in Kubernetes                                                                                                                                                                                                            | Nov 24, 2026 | Only if kind causes problems; kind gives multi-node clusters and matches Mokka's and NVSentinel's demos                         |

**To-dos:**

- [x] Create the private GitHub repo with Claude Code

- [x] Note the Mac mini's chip and memory, and size the lab to fit (lab sized at 7 nodes, 40 mock GPUs; see lab/README.md)

- [x] Turn on Remote Login on the Mac mini

- [ ] Add the laptop's SSH key to the Mac mini
