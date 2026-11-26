# Technical decisions

A short record of technical choices: what was decided, why, and what would make us revisit it.
Newest first.

---

## TD-4: Simulation lab in the repo: kind + Mokka + NVIDIA's own stack, with a view-only topology page

**Date:** 2026-11-25 · **Status:** accepted

### Decision

The simulation lab lives in this repository under `lab/` and is rebuilt with one script. It is a
kind cluster whose GPU servers are made to look real by Mokka (`nvml-mock`), with NVIDIA's own
GPU Operator (DCGM), NVSentinel and Prometheus/Grafana running on top unmodified. Three racks
hold three GPU types: H100, B200 and GB200 (a two-server NVLink domain). A view-only topology
page shows racks, servers, GPUs, InfiniBand, NVLink and software status.

### Why

- TD-3 makes NVIDIA's tools ClusterProof's inputs, so the lab must run those tools for real.
  Mokka fakes what software sees of the hardware (NVML, `nvidia-smi`, NVLink, InfiniBand cards),
  which is the level ClusterProof reads.
- Three GPU types give the consistency and inventory checks real differences to find, and
  GB200 exercises rack-scale NVLink.
- Keeping the lab in the repo means it is versioned, reviewed with the code it tests, and
  reproducible on another machine.
- The page is view-only by construction: its ServiceAccount can only read nodes, pods and
  events; per-server collectors have no Kubernetes credentials. A page that could change the
  cluster would need its own safeguards.

### Trade-offs accepted

- A full rebuild takes about 25 minutes and about 6 GB of memory, because every image is
  downloaded again into fresh kind nodes.
- The lab inherits the mock's limits: no InfiniBand switches (the switch layer is declared in
  `lab/topology/fabric.json`), no NVLink on Mokka 0.7.0's B200 profile, and generated readings,
  so it tests detection and response logic, not performance.
- Versions are pinned (Mokka 0.7.0, GPU Operator v26.7.3, NVSentinel v1.33.0, kind node
  v1.35.0) and one local fix is carried: the MongoDB image tag for newer Linux kernels.
- Lab Python is linted and formatted with the repo rules but not type-checked (mypy covers
  `src` and `tests`).

### Revisit when

- Mokka simulates InfiniBand switches or B200 NVLink: drop the declared layer or the note.
- NVSentinel ships a MongoDB image that runs on kernel 6.19 or later: drop the override.
- The topology page becomes ClusterProof's own UI: move it into `src/` under the full checks.

---

## TD-3: Build on NVIDIA's GPU-health tools; don't rebuild hard-fault detection

**Date:** 2026-11-25 · **Status:** accepted

### Decision

ClusterProof uses NVIDIA's existing tools as inputs instead of competing with them. It reads
NVSentinel's health events and runs or reads DCGM, NVCRE, ibdiagnet and (for AMD) CVS, then
spends its own effort on what they don't do: **investigating slow multi-node clusters, using
network-fabric data, and the fault-isolation report** (confirmed / likely / open, with evidence
and a next step). Learning these tools comes first in the build plan.

### Context

A closer look on Nov 25 (Landscape research, in the separate `clusterproof-business` repository) compared ClusterProof's planned
capabilities with NVIDIA's and AMD's tools and the network vendor's tools:

- **Hard faults are solved.** Finding a broken GPU and taking it out of service is covered by
  NVSentinel (detect → quarantine → drain → remediate on Kubernetes), Mission Control and Fleet
  Intelligence, free or bundled.
- **Readiness testing exists.** NVCRE runs workload-based certifications and narrows failures
  down to nodes.
- **The gaps** are fabric-level evidence (which switch, cable or port) and investigating why a
  healthy-looking cluster trains slowly.
- **Update, Nov 25:** deeper research found NVCRE's diagnose mode, Google's and CoreWeave's
  straggler detection, and Clockwork.io's FleetIQ already address parts of these gaps. They
  are now treated as an unvalidated hypothesis (H3 in Landscape research), to be tested in
  the lab and in conversations before more code is written for them.

### What it means for the code

- **Keep** the backend interface, fixtures, findings format, cluster runner and report. They
  carry over unchanged.
- **Keep, but stop extending,** the hard-fault checks (`gpu-count`, `ecc`, `xid`, `thermal`,
  `power-cap`). They stay as the quick health check that opens an engagement and as a fallback
  where NVIDIA's tools aren't installed. No new hard-fault checks.
- **Next work** goes into:
  - adapters that read NVSentinel health events and DCGM / NVCRE results as evidence;
  - a fabric plugin (ibdiagnet, UFM, switch port counters);
  - the slow-cluster investigation logic that combines these into findings.

### Trade-offs accepted

- ClusterProof depends on tools NVIDIA controls and may change. Adapters stay behind the
  backend interface, so a changed format touches one module.
- Customers without NVSentinel or NVCRE installed get less depth until the built-in checks or
  a setup step fill the gap.
- Learning first delays new ClusterProof features by a few weeks.

### Revisit when

- NVIDIA's tools add fabric data and slow-cluster investigation: narrow ClusterProof further,
  or shift effort to contributing upstream.
- Customer interviews show buyers want hard-fault coverage from an independent tool rather
  than NVIDIA's own.

---

## TD-2: No Omniverse in the simulation lab; simulate what the software sees, not the facility

**Date:** 2026-11-25 · **Status:** accepted

### Decision

The lab simulates GPUs at their software interfaces only: the fake backend's recorded
`nvidia-smi` output today, Mokka (mock NVML, `nvidia-smi` and DCGM) next. We do not add
NVIDIA Omniverse or any physics-based facility simulation to generate readings.

### Context

The two tools simulate different layers:

| | Mokka / fake backend | Omniverse |
| --- | --- | --- |
| Fakes | The data GPUs report through their software interfaces | The physical facility: racks, airflow, heat, power |
| Numbers come from | A profile, fixture or injected fault | A physics model |
| Used for | Testing software that reads GPU data | Designing and planning data centers |

A combination is possible in principle: a facility simulation produces temperature and
power readings, Mokka reports them through `nvidia-smi` and DCGM, and ClusterProof checks them.

### Why not now

- **The checks can't tell the difference.** A thermal check asks whether a GPU is over its
  limit and throttling. A reading from a physics model and one from a fixture produce the
  same finding and the same test.
- **It doesn't run in the lab.** Omniverse needs NVIDIA RTX GPUs on Windows or Linux; the lab
  is two Macs, built to work without GPUs.
- **The physics is in partner tools.** Data center thermal and airflow modelling comes from
  commercial engineering tools aimed at facility designers, not core Omniverse.
- **High learning cost, side benefit.** OpenUSD, Omniverse Kit and partner tools are a large
  detour from the 12-week build plan.

### Cheaper alternative when realism is needed

A small Python scenario generator that produces readings over time (inlet temperature rises,
GPU temperatures follow, throttling starts past a threshold), replayed by the fake backend or
Mokka. This gives time-based faults for testing trend detection with no new platform.

### Revisit when

- ClusterProof takes on linking GPU throttling to power and cooling. That work should start
  from **real** facility telemetry (DCIM software, BMC/Redfish) alongside GPU data.
  A facility digital twin could then be a partner integration that compares measured against
  designed behaviour, not a testing tool.
- A customer or partner already has a digital twin of the site and wants results checked against it.

---

## TD-1: Python for the controller, checks and reports; Go only if the node agent needs it

**Date:** 2026-11-24 · **Status:** accepted

### Decision

Write ClusterProof in Python 3.12 (managed with uv, typed with strict mypy and Pydantic).
Keep the node agent behind the backend interface and the JSON result format, so it can be
rewritten in Go later without touching the rest.

### Why

- **Ecosystem.** NVIDIA ships Python bindings for its GPU libraries (`nvidia-ml-py` for NVML,
  DCGM's Python bindings). There are also the official Kubernetes client, `asyncssh`, Slurm REST
  clients, and DuckDB, Jinja2 and WeasyPrint for results and reports.
- **The work waits more than it computes.** ClusterProof runs commands on nodes, waits for
  them and parses their output. Language speed is not the bottleneck; `nvidia-smi`, NCCL tests
  and the network are.
- **Users can read it.** ML and infrastructure engineers know Python. That matters if the tool
  is open source, if customers write their own checks, or if a buyer wants to read the code
  behind a pass/fail verdict.
- **Speed of iteration.** One person proving an idea gains more from fast changes than from
  raw performance. Strict mypy and Pydantic cover most of Python's looseness.

### Trade-offs accepted

- **Shipping an agent to every node is harder than with Go.** Customer GPU servers have
  different Python versions, locked-down images and often no internet. Go builds one static
  binary. Mitigation: container images for the agent (already in the build plan), or packaging
  with PyInstaller or `pex`.
- **Kubernetes-native work favours Go.** An operator that runs inside the cluster would
  naturally be Go (`client-go`, `go-nvml`, `go-dcgm`).
- **Very large fan-out is simpler in Go.** asyncio handles thousands of nodes, but Go's
  concurrency is lighter.

### Revisit when

- Customers or pilots report that installing the agent on their nodes is a problem.
  Then rewrite **only the agent** in Go, speaking the same JSON result format.
- ClusterProof needs to run as a Kubernetes operator.
- A single run has to cover thousands of nodes and asyncio becomes the bottleneck.

### Keeping the option open

- Plugins depend on the backend interface, not on how data is collected.
- Results are Pydantic models that can be exported as JSON Schema, so an agent in any
  language can produce them.
- Today the real backend calls `nvidia-smi` as a command; nothing ties data collection to Python.
