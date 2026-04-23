# MYTHOS Bootstrap v1

MYTHOS is a local-first experimental cognitive architecture built around eight cooperating systems:

- **AION-Ω** — orchestration and routing
- **LATTICE-Ω** — reasoning and response assembly
- **GLYPH-Ω** — semantic chunking and compression
- **RIFT-Ω** — living memory and retrieval
- **ECHO-Ω** — continual learning policy
- **HABIT-Ω** — repeated-pattern compilation
- **PRISM-Ω** — evaluation and regression scoring
- **ATLAS-Ω** — hardware-aware placement and budgeting

This bootstrap is intentionally lightweight and runnable on modest hardware. It is **not** a giant language model. It is the initial working scaffold for the architecture described in the whitepaper and spec.

## What works in this bootstrap

- Local CLI
- Text ingestion into compressed semantic shards
- Memory storage and retrieval
- Routing based on complexity and novelty signals
- Structured response assembly
- Basic continual-learning decisions
- Habit detection and compilation
- Benchmarks and unit tests

## Quick start

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
python -m apps.cli.main hardware
python -m apps.cli.main ingest --text "AES is a block cipher. It uses secret-key encryption."
python -m apps.cli.main ask --text "Explain AES step by step"
python -m apps.cli.main benchmark
```

For isolated smoke runs or tests, set `MYTHOS_ROOT` to a temporary directory before invoking the CLI. The runtime stores memory, replay, habits, glyph shards, and patches under that root.

## Main commands

```bash
python -m apps.cli.main ask --text "What is stream cipher?"
python -m apps.cli.main ingest --file docs/spec_v1.md
python -m apps.cli.main consolidate-habits
python -m apps.cli.main list-habits
python -m apps.cli.main benchmark
python -m apps.cli.main hardware
```

## Tests

`unittest` is the official test runner for this bootstrap:

```bash
python -m unittest discover
```

`pytest` can still run the suite if installed locally, but it is not required by the project.

## Data policy

Runtime state is generated locally and should not be committed by default:

- ignored: `data/runtime`, `data/replay`, generated RIFT items, GLYPH shards/manifests, HABIT files, benchmark outputs, and raw local inputs
- versioned: `.gitkeep` placeholders and intentional fixtures under `data/fixtures`

This keeps useful local MYTHOS memory on disk while preventing accidental commits of machine-specific state.

## Suggested next evolution

1. Replace heuristic signatures with better semantic encoders
2. Turn LATTICE microcircuits into trainable local modules
3. Add stronger contradiction handling in RIFT
4. Add reversible consolidation into the core
5. Expand PRISM regression suites


## Phase 5 additions

- Habit signatures now follow query intent, not just raw keywords.
- Consolidated habits are deduplicated and reused across future answers.
- Mechanism/definition/comparison answers can be stabilized by validated habits.
- New CLI command: `python -m apps.cli.main list-habits`
