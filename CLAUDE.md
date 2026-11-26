# ClusterProof

Proves a GPU cluster is healthy before real work runs on it: checks nodes against a hardware
profile and writes a pass/fail report with evidence and next steps. See `README.md` for usage
and `docs/README.md` for design docs.

## Working rules

- **Never commit or push unless asked in the current session.** Finishing a task is not
  permission. Show the diff and wait. "Commit" alone does not mean push.
- **No personal names, emails or private links in tracked files.** That includes bylines,
  `pyproject.toml` authors (`uv init` adds them; remove them), and links to private Claude docs.
- Explain each step briefly as you go; the owner is catching up on modern Python tooling.
- Record technical choices in `docs/engineering/technical-decisions.md` (TD-n, newest first:
  decision, why, trade-offs, revisit when).

## Stack and commands

Python 3.12, managed with uv. Typer + Rich CLI, Pydantic models, Jinja2 reports, PyYAML profiles.

```bash
uv sync                                    # install
uv run clusterproof check --scenario demo  # run end to end on simulated data
uv run pytest                              # tests
uv run ruff check . && uv run ruff format --check .
uv run mypy                                # strict
```

All four checks must pass before work is considered done.

## Architecture rules

- **Fake first.** Every feature runs end to end on the fake backend before touching real
  hardware or Mokka. The owner's machines have no NVIDIA GPU.
- **Backends** (`src/clusterproof/backends/`) are the only code that collects data. Real and
  fake backends share one parser; fixtures are verbatim `nvidia-smi` output.
- **Plugins** (`src/clusterproof/plugins/`) hold checks, take data through the backend
  interface and never know where it came from.
- **Thresholds live in YAML profiles** (`src/clusterproof/profiles/`), never in code.
- **Results are Pydantic models**; HTML and `--json` share one shape. Keep them exportable as
  JSON Schema so a non-Python node agent stays possible (TD-1).
- **Findings** carry a status: `confirmed` (measured outside limits), `likely` (indirect
  signal), `open` (could not check); plus evidence and a next step. Verdict: FAIL if any
  confirmed, REVIEW if only likely/open, PASS otherwise. Exit codes 0 / 1 / 2.
- The CLI stays thin: parse options, pick a backend, call the runner, print, write the report.
- **Build on NVIDIA's tools (TD-3).** No new hard-fault checks; NVSentinel, DCGM and NVCRE
  cover those. New work reads their output as evidence and focuses on fabric data,
  slow-cluster investigation and the report.

## Tests

- Each fake scenario plants a fault from the build plan's fault library (F1–F12) and asserts
  the exact (check, status, GPU) findings. New checks need a fixture scenario and a test.
- Stub subprocess calls for the real backend; never require a GPU in tests.

## Docs

- `docs/engineering/` and `docs/learning/`, each with an `images/` folder. Business and product
  research lives in the separate `clusterproof-business` repository.
  Markdown is the source of truth in the repo; PDF/Word exports are not tracked (`exports/`).
- Docs are exported from a Claude doc. After a fresh export: remove the byline mention, point
  images at `images/<name>.png` (exports use bare `diagram-<name>.png`), and keep the learning
  paths in `docs/learning/technical-learning-paths.md`, not in the tech guide.
