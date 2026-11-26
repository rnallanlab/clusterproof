# ClusterProof

ClusterProof checks that a GPU cluster is healthy before real work runs on it.

New and rented GPU clusters often arrive with problems that don't show up until a
training job slows down or fails hours in: a GPU that has dropped off the bus, memory
errors, a card throttling from heat, a power cap set too low, or one node on a different
driver. ClusterProof runs a set of checks against each node, compares the results with
a hardware profile, and produces a clear pass/fail report: what is wrong, on which node
and GPU, the evidence, and what to do next.

## What it does today

`clusterproof check` inspects a node's GPUs, or every node in a cluster, and writes a
self-contained HTML report.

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

- **confirmed**: measured directly and outside the profile's limits; fix before use
- **likely**: an indirect signal that points at a problem; investigate
- **open**: the GPU didn't report the value, so it couldn't be checked

The node's verdict is **FAIL** if anything is confirmed, **REVIEW** if there are only
likely or open findings, and **PASS** otherwise.

## How it works

![ClusterProof architecture: a controller CLI dispatches test plugins to every node over SSH, Kubernetes Jobs or Slurm; plugins run against real hardware or the simulation lab; results are stored, evaluated against baselines and turned into a report and certificate](docs/engineering/images/architecture.png)

One code path, two backends: the test plugins run the same commands whether they talk
to real GPUs or to the simulation lab, and every result flows through the same store,
evaluator and report. Today the CLI checks the local node directly (no dispatcher yet);
see the [roadmap](#roadmap) for the rest.

- **Backends** supply GPU data behind one interface: GPU readings and the kernel log. The
  real backend runs `nvidia-smi` and `dmesg` (or `journalctl`); the fake backend replays
  recorded output from `src/clusterproof/fixtures/`, so the whole tool runs on a laptop
  with no GPU. Both go through the same parsers.
- **Plugins** hold the checks and know nothing about where the data came from.
- **Profiles** (`src/clusterproof/profiles/*.yaml`) hold expected values and thresholds
  as data, and `src/clusterproof/catalog/xid.yaml` holds what each Xid code means, so both
  are reviewed and changed without touching code.
- **Results** are Pydantic models, so the HTML report and `--json` output share one shape.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Without `nvidia-smi` on the machine, it uses
simulated data and labels the report as simulated.

```bash
uv sync                                          # create .venv and install dependencies
uv run clusterproof check                        # healthy simulated node, opens the report
uv run clusterproof check --scenario demo        # several faults at once
uv run clusterproof check --scenario demo --json # machine-readable output
uv run clusterproof check --cluster lab4_faults  # a simulated 4-node cluster with planted faults
uv run clusterproof check --help                 # all options
```

Simulated node scenarios: `healthy`, `missing_gpu`, `driver_mismatch`, `ecc_error`,
`thermal_throttle`, `low_power_cap`, `xid_fell_off_bus`, `unsupported_fields`, `demo`.
Simulated clusters: `lab4` (four healthy nodes) and `lab4_faults`. Real multi-node runs
arrive with the SSH dispatcher.

Reports are written to `reports/` (not committed). Exit codes: `0` pass or review,
`1` confirmed problem, `2` bad input.

## Develop

```bash
uv run pytest                                        # tests (each scenario plants a known fault)
uv run ruff check . && uv run ruff format --check .  # lint and format
uv run mypy                                          # strict type checks
```

| Path | Contents |
| --- | --- |
| `src/clusterproof/cli.py` | Command-line interface |
| `src/clusterproof/backends/` | Real (`nvidia-smi`) and fake (fixture) GPU backends |
| `src/clusterproof/plugins/` | Checks; `gpu_health.py` today |
| `src/clusterproof/profiles/` | Hardware profiles (YAML) |
| `src/clusterproof/templates/` | HTML report template |
| `tests/` | pytest suite |
| `docs/` | [Design docs](docs/README.md); start with the [build plan](docs/engineering/build-plan.md) and [tech guide](docs/engineering/tech-guide.md) |

## Roadmap

- Remote nodes over SSH, then Kubernetes Jobs and Slurm
- More checks: NVLink, InfiniBand bandwidth, NCCL collective performance, storage, sustained-load stress
- Baselines per hardware model and results stored in DuckDB for comparison across runs
- PDF report and a signed pass/fail certificate
- A simulation lab (Mokka, kind, KWOK) for realistic multi-node testing without GPUs
