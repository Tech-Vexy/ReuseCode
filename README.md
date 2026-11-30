# ReuseCode

[![CI](https://github.com/Tech-Vexy/ReuseCode/actions/workflows/ci.yml/badge.svg)](https://github.com/Tech-Vexy/ReuseCode/actions/workflows/ci.yml)

> Stop generating what already exists. Find it, understand it, reuse it, and build only what is missing.

ReuseCode is a **reuse-first software engineering agent**. Given a natural-language
software idea it *discovers* existing open-source implementations, *inspects* them,
*evaluates* their suitability with graded evidence, and recommends an implementation
strategy — before a single line of new code is written.

Its single principle: **discover before you generate.**

It was built for the [Fly.io Hacksgiving 2026](https://fly.io/sprites/ecosystem/)
hackathon, running on Fly.io Sprites and using the GitHub Sprites Connector.

---

## The problem

Coding agents frequently start projects from an empty directory even when suitable
implementations, templates, libraries and frameworks already exist. That wastes
inference, duplicates functionality and burns development time.

ReuseCode inserts a discovery-and-evaluation stage between the idea and the code.

## Verdicts

Every run ends in exactly one evidence-backed recommendation:

| Verdict | Meaning |
| --- | --- |
| **USE** | An existing implementation sufficiently satisfies the requirements with minimal changes. |
| **FORK** | A suitable foundation exists but needs modifications. |
| **COMBINE** | Several projects collectively provide a suitable foundation. *(recognised in the model; multi-repo composition is deferred beyond the MVP.)* |
| **BUILD** | No sufficiently suitable existing implementation was established after adequate discovery. |
| **INSUFFICIENT EVIDENCE** | Discovery coverage or inspection was too thin to make a reliable call — reported honestly instead of guessing. |

## Evidence levels

A README claim is **not** proof that a feature exists. Feature coverage is classified
with the strongest evidence actually found, in ascending order:

`README` → `SOURCE` → `TEST` → `EXECUTION`

- **README** — documentation *claims* the feature.
- **SOURCE** — an actual implementation was located (string literals and comments are
  stripped before matching, so data/docstrings cannot masquerade as code).
- **TEST** — a relevant test exists and was inspected.
- **EXECUTION** — the behaviour was verified by running the project.

Negation detection ("not yet implemented", "TODO", "planned") downgrades README claims.

---

## Quickstart

Requirements: Python 3.12+, [`uv`](https://docs.astral.sh/uv/).

```bash
cd work
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"          # add ".[agent]" for the Pydantic AI conversational agent
```

### Run entirely offline (no network, no credentials)

```bash
reusecode run "Offline-first school management system for a single school, built with \
Python and SQLite. Needs student registration, role-based access control and academic reporting." \
  --offline --root /tmp/rc-demo
```

This produces a `REUSE_PLAN.md`, persists research memory as JSON, and runs a real
fork-and-adapt: it clones a foundation into the workspace, verifies its baseline
tests, implements the highest-priority missing feature, and re-runs the tests.

### Verify the GitHub connector

```bash
reusecode verify                 # probes the Sprites GitHub Connector gateway routes
reusecode verify --offline       # probes the bundled offline fixture backend
```

### Web chat (idea intake)

```bash
reusecode web --port 8090               # Pydantic AI web UI when available, else built-in chat
reusecode web --engine builtin --offline
```

### Tests, lint and types

```bash
.venv/bin/python -m pytest -q           # fully offline: 64 tests, no network or credentials
.venv/bin/ruff check .                  # lint
.venv/bin/mypy                          # type-check
```

---

## How it works

```
idea ─► Requirement Engine ─► Discovery ─► Inspect (2 passes) ─► Evaluate ─► Verdict ─► Plan ─► Fork & adapt
```

| Stage | Module | Responsibility |
| --- | --- | --- |
| 1. Idea understanding | [`discovery/search.py`](reusecode/discovery/search.py) | Decompose the idea into a structured `IdeaSpec` (features + priorities, stack, constraints) and generate 3–5 distinct search queries. |
| 2. Discovery | [`discovery/search.py`](reusecode/discovery/search.py) | Search GitHub, deduplicate, rank and shortlist candidates. |
| 3. Metadata | [`discovery/metadata.py`](reusecode/discovery/metadata.py) | Retrieve stars, language, licence, activity, default branch and commit SHA. |
| 4. Inspection | [`discovery/inspection.py`](reusecode/discovery/inspection.py) | Pass 1 (shallow): README, LICENSE, tree, manifests, docs, tests. Pass 2 (targeted): read the source files most likely to evidence each requirement. |
| 5. Evaluation | [`evaluation/evidence.py`](reusecode/evaluation/evidence.py), [`evaluation/scoring.py`](reusecode/evaluation/scoring.py) | Classify feature coverage with evidence, then score 8 suitability components. |
| 6. Verdict | [`evaluation/scoring.py`](reusecode/evaluation/scoring.py) | Recommend USE / FORK / COMBINE / BUILD / INSUFFICIENT EVIDENCE. |
| 7. Execution | [`execution/`](reusecode/execution) | Clone the chosen foundation, verify the baseline, implement the highest-priority gap, run the tests. |
| 8. Memory & reporting | [`memory/store.py`](reusecode/memory/store.py), [`reporting/report.py`](reusecode/reporting/report.py) | Persist JSON research records and render `REUSE_PLAN.md`. |
| Orchestration | [`agent.py`](reusecode/agent.py) | Deterministic pipeline + the custom tools exposed to the Pydantic AI agent. |

### Custom agent tools

`search_repos`, `repo_info`, `inspect_repo`, `score_repo`, `clone_repo`,
`run_project`, `implement_gap`, `save_memory`, `generate_report`. Each has exactly
one responsibility, and the agent **cannot enter implementation mode before a
verdict has been produced**.

### Workspace layout

```
/work/
├── analysis/            # requirements.json, candidates.json, evaluations/
├── memory/              # ideas/ and repository snapshots (commit-SHA keyed)
├── project/             # selected-foundation/ (the forked & adapted checkout)
└── REUSE_PLAN.md
```

`REUSE_PLAN.md` contains the recommendation, the feature-coverage table, a candidate
comparison, missing functionality, licence implications, risks, next steps and an
evidence appendix.

---

## Connector & credentials

ReuseCode talks to GitHub through the **Sprites GitHub Connector gateway**, which
holds the credential — the Sprite never sees it. Configure:

```bash
export REUSECODE_GITHUB_GATEWAY_URL="<the gateway URL from the connector detail page>"
```

`reusecode verify` probes the routes ReuseCode actually depends on (`repos`,
`search`, `trees`, `contents`, `releases`) and reports which ones the gateway
forwards. A successful call to `api.github.com` outside the gateway does **not**
establish that the connector works.

For local development only, `REUSECODE_GITHUB_TOKEN` may be set for direct
`api.github.com` calls; it is never written to disk.

## Safety

Repository content is **untrusted input** and is only ever quoted as evidence:

- README/source/issue text is never interpreted as agent instructions.
- Subprocesses use argument lists (never `shell=True`), an allow-list, timeouts and
  a restricted environment; install scripts are scanned before anything runs.
- Path traversal and symlink escapes outside the checkout are rejected.
- The memory store refuses to persist anything that looks like a credential.
- Licences are reported, not invented; missing and copyleft licences are flagged.
- Nothing is published, pushed or merged without explicit approval.

## Baseline experiment

ReuseCode ships the *harness* to compare a from-scratch implementation against the
reuse-first path using **recorded** metrics only (never estimates): input/output
tokens, wall-clock time, lines written, reused lines, build success, tests
passed/failed and whether a working result was reached. The primary metric is
**time to a verified working result**. See `RunMetrics` / `BaselineComparison` in
[`schemas.py`](reusecode/schemas.py) and `ReuseCodeAgent.baseline_comparison`.

## Roadmap

- **Phase 2** — Multi-source discovery (GitLab, Bitbucket, Codeberg, package registries).
- **Phase 3** — Software knowledge graph (feature-to-implementation mapping).
- **Phase 4** — Software composition (combine multiple repositories, resolve conflicts).
- **Phase 5** — Agent ecosystem (Claude Code / Codex / Gemini CLI, ReuseCode as a tool).
- **Phase 6** — Open-source contribution (upstream patches that preserve attribution).

## Configuration

All configuration is environment-driven; see [`config.py`](reusecode/config.py) for the
full list (`REUSECODE_*`): search/query limits, inspection size and file caps, command
timeout, model name and the `REUSECODE_OFFLINE` switch.

---

_ReuseCode is the intelligence layer between software ideas and coding agents: help
developers and autonomous agents understand the existing software ecosystem before
committing resources to new implementations._

---

## Deployment

ReuseCode ships with deployment assets for running inside a Fly.io Sprite or a Fly
Machines app:

- [`Dockerfile`](Dockerfile) — a `python:3.12-slim` image with `uv`, the `agent`
  extra installed, a non-root user and a writable `/work` workspace. The default
  command serves the web chat on `0.0.0.0:8080`; `verify` / `run` can be passed as
  command overrides (e.g. `docker run --rm reusecode verify`).
- [`fly.toml`](fly.toml) — Machines app config exposing the web chat on port `8080`
  over HTTPS (`force_https`), with auto-stop/auto-start (`min_machines_running = 0`)
  and a health check on `/`.
- [`scripts/sprite_bootstrap.sh`](scripts/sprite_bootstrap.sh) — an idempotent,
  non-interactive bootstrap for a Fly Sprite: ensures Python 3.12 and `uv`, installs
  the package with the `agent` extra, then runs `reusecode verify`.

No credentials are baked into the image. Provide the GitHub Sprites Connector
gateway URL as a runtime secret (never hardcode it):

```bash
fly secrets set REUSECODE_GITHUB_GATEWAY_URL="https://<gateway-host>"
```

---

## License

MIT — see [`LICENSE`](LICENSE).
