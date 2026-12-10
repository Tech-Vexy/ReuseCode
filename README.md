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
It treats every software idea as a search for *similar existing projects* first:
decompose the idea into domain-specific requirements, find candidates on GitHub,
decide whether to use, fork or build — then only generate what is missing.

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

Requirements: Python 3.12+, Git, and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Tech-Vexy/ReuseCode.git
cd ReuseCode
uv venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
source .venv/bin/activate
```

The activation puts the `reusecode` command on your `PATH`. The `.[agent]` extra
installs Pydantic AI and the OpenAI client used to reach the model endpoint.

### Start the web service (recommended)

Open <http://localhost:8090> for a multi-turn coding-agent workspace. When the
frontend bundle is built (`frontend/` → `reusecode/static/`, or the Docker
image), the page is a full IDE: chat panel, Sprite workspace file tree with
read/write editor (`GET /api/workspace/files`, `GET /api/workspace/read`,
`POST /api/workspace/write`),
and a browser terminal bridged to a Sprite shell over `/api/terminal`
(WebSocket). Without the bundle it falls back to the simpler chat page. The
model and its research and coding tools run inside the Sprite. The browser
does not handle provider or Sprite API tokens. The agent talks to an
OpenAI-compatible endpoint — NVIDIA NIM (`https://integrate.api.nvidia.com/v1`)
by default — so for a local web session configure the model and Sprite
credentials in the server environment:

```bash
export SPRITE_TOKEN="<your Sprites API token>"
export NVIDIA_API_KEY="<your NVIDIA NIM API key>"   # or OPENAI_API_KEY / REUSECODE_LLM_API_KEY
reusecode web --engine builtin --host 0.0.0.0 --port 8090
```

The chat agent researches GitHub before implementation and keeps the complete
conversation in the browser session. Ask it to compare or plan first; tell it
when you want it to clone a selected foundation and change code.

The page has two actions:

* **Send** runs a multi-turn Gemini turn through the Sprite (`POST /api/chat`,
  streamed as Server-Sent Events). Replies render lightweight Markdown, with
  fenced code blocks that have a copy button, and the Sprite tools used appear
  as chips under the message.
* **Research plan** runs the full discovery-and-evaluation pipeline and renders
  the resulting report card — verdict, recommended foundation, per-candidate
  scores with license and per-feature evidence, risks and next steps
  (`POST /api/run`, the deterministic report as JSON).

From a coding agent or another service, send:

```bash
curl http://localhost:8090/api/run \
  -H "Content-Type: application/json" \
  -d '{"idea":"A Python package for parsing CSV files","implement":false}'
```

`GET /healthz` is a simple health check. `POST /api/run` is currently unauthenticated
and returns the deterministic research report. Browser chat uses
same-origin requests and never receives server secrets. The chat response
streams its tool activity over Server-Sent Events. Workspace file endpoints
scope every path under the session's Sprite project root and reject `.env`,
`.git`, `node_modules` and paths outside the workspace; editor writes are
capped at 500 KB and go through a temp-file rename inside the Sprite.

The optional Pydantic AI web UI is available with
`reusecode web --engine pydantic-ai` when the `.[agent]` extra is installed.

### Tests, lint and types

```bash
.venv/bin/python -m pytest -q           # fully offline: 100+ tests, no network or credentials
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
| 1. Idea understanding | [`discovery/search.py`](reusecode/discovery/search.py) | Decompose any idea into a structured `IdeaSpec` (domain features + priorities, stack, constraints) via need-list extraction and a cross-domain capability lexicon, then generate 3–5 distinct *similar-project* search queries. The chat agent can refine this with `define_requirements`. |
| 2. Discovery | [`discovery/search.py`](reusecode/discovery/search.py) | Search GitHub, deduplicate, rank by lexical relevance (demoting awesome-lists) and shortlist candidates. |
| 3. Metadata | [`discovery/metadata.py`](reusecode/discovery/metadata.py) | Retrieve stars, language, licence, activity, default branch and commit SHA. |
| 4. Inspection | [`discovery/inspection.py`](reusecode/discovery/inspection.py) | Pass 1 (shallow): README, LICENSE, tree, manifests, docs, tests. Pass 2 (targeted): read the source files most likely to evidence each requirement. |
| 5. Evaluation | [`evaluation/evidence.py`](reusecode/evaluation/evidence.py), [`evaluation/scoring.py`](reusecode/evaluation/scoring.py) | Classify feature coverage with evidence, then score 8 suitability components. |
| 6. Verdict | [`evaluation/scoring.py`](reusecode/evaluation/scoring.py) | Recommend USE / FORK / COMBINE / BUILD / INSUFFICIENT EVIDENCE. |
| 7. Execution | [`execution/`](reusecode/execution) | Clone the chosen foundation, verify the baseline, implement the highest-priority gap, run the tests. |
| 8. Memory & reporting | [`memory/store.py`](reusecode/memory/store.py), [`reporting/report.py`](reusecode/reporting/report.py) | Persist JSON research records and render `REUSE_PLAN.md`. |
| Orchestration | [`agent.py`](reusecode/agent.py) | Deterministic pipeline + the custom tools exposed to the Pydantic AI agent. |

### Custom agent tools

`define_requirements`, `search_repos`, `repo_info`, `inspect_repo`, `score_repo`,
`clone_repo`, `run_project`, `implement_gap`, `save_memory`, `generate_report`.
Each has exactly one responsibility, and the agent **cannot enter implementation
mode before a verdict has been produced**. Use `define_requirements` when the
heuristic decomposition is too vague so discovery targets the user's real domain.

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

The web service is the controller: it authenticates to the Sprites control
plane with `SPRITE_TOKEN`, then runs ReuseCode inside the configured Sprite.
The Sprite discovers the GitHub connector granted in the Sprites dashboard
through `/v1/gateway/list`; this setup needs no GitHub gateway URL or token. For
direct local `reusecode run` commands outside a Sprite,
`REUSECODE_GITHUB_TOKEN` may be used for GitHub API access.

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
timeout, model name, Sprite name and remote workspace directory.

---

_ReuseCode is the intelligence layer between software ideas and coding agents: help
developers and autonomous agents understand the existing software ecosystem before
committing resources to new implementations._

---

## Deployment — Fly.io Machines controlling Sprites

Deploy the web service to a Fly Machine. The browser is the coding-agent
interface; every model turn, GitHub research action, repository clone, code
edit and test runs inside the configured Sprite. The Sprite's GitHub Connector
is used from that Sprite.

Set these values as Fly Machine secrets. `NVIDIA_API_KEY` is the model API
credential for the OpenAI-compatible endpoint (NVIDIA NIM by default), and
`SPRITE_TOKEN` lets the controller invoke the Sprite.
The browser page does not prompt for or store any API token. The default model is
`nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b`; `REUSECODE_MODEL` can select another model
and `REUSECODE_LLM_BASE_URL` another OpenAI-compatible endpoint.

The curated NVIDIA NIM roster (all support tool calling and long context):

| `REUSECODE_MODEL` value | Model |
| --- | --- |
| `nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b` | Nemotron 3.5 Super VL 120B (default) |
| `nvidia:moonshotai/kimi-k3.1-pro` | Kimi K3.1 Pro (1M ctx, agentic coding) |
| `nvidia:minimaxai/minimax-m3.1-flash` | MiniMax M3.1 Flash |
| `nvidia:z-ai/glm-5.3-flash` | GLM-5.3 Flash |

```bash
fly secrets set NVIDIA_API_KEY="<NVIDIA NIM API key>" SPRITE_TOKEN="<Sprites API token>" --app reusecode
fly deploy
```

Open <https://reusecode.fly.dev/> to use the web coding agent. Its provider key
stays in the Fly secret store and is forwarded only to the Sprite for the live
agent invocation; GitHub authentication remains with the Sprite Connector.

### Zero-secret model access via a Sprites Connector

Sprites can broker credentials through Connectors instead of environment
variables. To keep the model key out of the Sprite entirely, create a connector
for your model provider (OpenAI, OpenRouter, Anthropic, or a custom HTTP API for
NVIDIA NIM), then point the agent at the connector's gateway URL:

```bash
fly secrets set REUSECODE_LLM_BASE_URL="https://api.sprites.dev/v1/gateway/<provider>/<id>" \
              REUSECODE_MODEL="nvidia/nemotron-3.5-super-vl-120b-a12b" \
              SPRITE_TOKEN="<Sprites API token>" --app reusecode
```

When `REUSECODE_LLM_BASE_URL` is set without a key, the gateway attaches the
credential in flight and a placeholder satisfies the OpenAI client. You can
combine this with `fly secrets`/`sprite` egress policies to allow only the
endpoints the agent needs (the model gateway, `api.github.com` via the GitHub
connector, and package registries).

See [`HACKSGIVING_SUBMISSION.md`](HACKSGIVING_SUBMISSION.md) for a focused demo
flow, API example, project description, and submission checklist.

### One-command deploy & run

For local development of the controller CLI, set a Sprites token
(`SPRITE_TOKEN`, `SPRITES_TOKEN`, `SPRITES_API_TOKEN` or `SPRITE_API_TOKEN` —
create one at <https://sprites.dev/account>):

```bash
reusecode sprite run "School management system for a single school, \
built with Python and SQLite. Needs student registration, RBAC and reporting."
```

This ensures the named Sprite exists (default `reusecode`, override with
`REUSECODE_SPRITE_NAME` or `--name`), pushes the source tree into
`/work/reusecode`, bootstraps `uv` + the package inside the Sprite, and runs the
full pipeline there. Individual steps are also available:

```bash
reusecode sprite ensure --public   # create/attach; --public opens the sprite URL
reusecode sprite push              # upload the source tree only
reusecode sprite exec -- pwd       # run any command inside the Sprite
reusecode sprite gateway           # list connectors configured for the org
reusecode sprite destroy           # delete the Sprite (stops billing; safe to re-run)
```

### Checkpoints — rewind the Sprite filesystem

Sprites support ~1s copy-on-write filesystem snapshots. ReuseCode snapshots
the Sprite automatically before every implementing run (`reusecode sprite
run`, `/api/run` with implementation enabled); on failure the error message
includes the checkpoint id and the exact restore command. Disable with
`REUSECODE_SPRITE_CHECKPOINT=0`.

```bash
reusecode sprite checkpoint create --comment "before experiment"
reusecode sprite checkpoint list
reusecode sprite checkpoint restore <id>        # or 'latest'; asks for confirmation
reusecode sprite checkpoint restore <id> --yes  # non-interactive rewind
```

Restoring rewinds the **entire** filesystem — including `/work` workspaces,
cloned repos and chat memory — back to the snapshot. Checkpoints persist on
the Sprite's durable disk and bill as storage only for blocks written.

A Sprite has **no lifetime limit**: when idle it sleeps, but keeps its files and
installed packages, and its storage is billed until it is deleted. Commands run
with `reusecode sprite exec`/`sprite run` are stopped best-effort on timeout or
cancellation, and a process that holds stdout/stderr open would keep the call
waiting - background work should be registered as a Sprite service instead.
When you are finished, run `reusecode sprite destroy` to release the Sprite
(deleting one that is already gone is a no-op).

### Pydantic AI Harness capabilities (SpritesSandbox + Coder)

The conversational agent can also be built on the official
[Pydantic AI Harness Sprites sandbox](https://ai.pydantic.dev/harness/sprites-sandbox/).
`build_sprite_agent()` composes three capabilities:

- `SpritesSandbox` supplies a persistent Fly.io Sprite as the run's workspace,
  so every shell and file tool runs in the Sprite (via `ctx.workspace`) instead
  of on this machine. It authenticates with `SPRITE_TOKEN`. Pass `client=` (a
  `sprites.AsyncSpritesClient`) to share one connection across runs on the same
  event loop.
- `Coder` contributes the shell and file tools (`shell`, `read_file`,
  `write_file`, `edit_file`, `list_files`, `grep`) that operate on that
  workspace. `repo_context=False` defers Sprite creation to the first tool call.
- A `Hooks` capability (from `pydantic_ai.capabilities`) deletes the Sprite in
  an `on_run_error` hook with the correct signature
  `(ctx: RunContext[Any], *, error: BaseException) -> AgentRunResult[Any]`,
  because a failed run returns no result and the Sprite would otherwise keep
  billing.

The workspace defaults to `/home/sprite/reusecode` (override with
`REUSECODE_HARNESS_WORKING_DIR`): Sprites run commands as the non-root `sprite`
user, whose home is `/home/sprite`. The workspace-level `authority` is `'none'`
because it holds cloned third-party repositories whose text is untrusted, but
`path_authority` grants `'operator'` trust to the ReuseCode source directory
(`REUSECODE_SPRITE_REMOTE_DIR`, default `/work/reusecode`) where only
application-controlled files live.

**Multi-turn Sprite reuse:** the `done` SSE event from `/api/chat` includes a
`workspace_ref` field (`{provider, id}`). Pass it back in the next chat request
body to reattach to the same Sprite without resending the full message history.
The message history also carries the ref, so either mechanism works.

Requires the `agent` extra, which pulls in `pydantic-ai-harness[coder,sprites]`:

```bash
pip install "reusecode[agent]"
```

`reusecode web --engine pydantic-ai` uses this builder automatically when
`SPRITE_TOKEN` is set, so the browser chat's coding tools run in a Sprite.

### How the agent is used

ReuseCode is a **reuse-first agent**, not a from-scratch code generator. In the
Sprite deployment the split is:

1. **Controller side (Fly Machine or local CLI):** uses the Sprites token only
   for control-plane operations — ensure/push/exec. The token is never sent into
   the Sprite.
2. **Inside the Sprite:** `reusecode run "<idea>"` decomposes the idea into
   requirements, discovers candidate repositories through the GitHub connector
   gateway, inspects them with graded evidence, scores suitability, emits one
   verdict (`USE` / `FORK` / `COMBINE` / `BUILD` / `INSUFFICIENT EVIDENCE`),
   writes `REUSE_PLAN.md`, then fork-and-adapts the highest-priority gap and
   runs the project tests.
3. **Credentials:** GitHub (and optional Pinecone) credentials live in Sprites
   Connectors. The Sprite calls `https://api.sprites.dev/v1/gateway/<provider>/<connection>/…`;
   Sprites authenticates the call from the Sprite's identity and enforces the
   connector access policy. `reusecode sprite gateway` lists those org
   connectors via `/v1/oauth/connections`; inside a Sprite,
   `GET /v1/gateway/list` returns the gateway URLs actually granted to it.

For interactive use, `reusecode web` exposes the same pipeline over a chat UI
(Pydantic AI when available, otherwise the built-in streaming engine).

### GitHub connector — zero config inside a Sprite

When ReuseCode runs inside a Sprite, `SpritesGitHubConnector` auto-discovers the
GitHub connector by calling `GET https://api.sprites.dev/v1/gateway/list`. The
gateway identifies the caller from Fly.io's request signature, so no GitHub
token or gateway URL is required there.

Prerequisite: in the Sprites dashboard, add the **GitHub** connector (OAuth),
then grant it to your Sprite via an access policy (name prefix `reusecode`, a
label, or allow-all).

### Semantic memory — Pinecone connector (optional)

With the **Pinecone** connector authorized for the Sprite, ReuseCode gains a
cross-run semantic memory (`reusecode/vectors/`):

- inspected candidates are embedded (Pinecone Inference `llama-text-embed-v2`)
  and upserted into the `reusecode-evidence` index, keyed by repo + commit SHA;
- each run embeds the idea once and (a) **recalls** previously-indexed repos
  that keyword search missed — they enter the normal inspect/evaluate pipeline —
  and (b) applies a bounded semantic-similarity bonus (max +5, recorded as
  `semantic_fit` in the score breakdown) to candidate scores.

Every vector call degrades silently: no connector, gateway error or
`REUSECODE_VECTORS=0` simply skips the stage. Configure with
`REUSECODE_PINECONE_GATEWAY_URL`, `REUSECODE_VECTOR_INDEX`,
`REUSECODE_EMBEDDING_MODEL` and `REUSECODE_VECTOR_RECALL` (default 2 recalled
repos/run). `REUSECODE_VECTOR_BACKEND=auto` (default) uses the Pinecone
connector; `off` disables the stage.

Pinecone was chosen as the vector store over self-hosting vectors on
a Fly Machine: the connector needs no API key, no always-on service, and
counts toward the "uses Sprites Connectors" requirement.

### Web chat inside a Sprite

Install the project in the Sprite first, then register the web server as a
Sprite service so it starts again whenever the Sprite wakes:

```bash
sprite exec -- sprite-env services create reusecode-web \
  --cmd /work/reusecode/.venv/bin/reusecode \
  --args 'web --engine builtin --host 0.0.0.0 --port 8080'
```

The Sprite's URL serves the chat on port 8080 and wakes it on demand. A process
started with `sprite exec` directly is not a persistent service: it stops when
the Sprite hibernates. Use `sprite config update --url-auth public` if the URL
should be reachable without Sprite authentication; the default is private.

### MCP server inside the Sprite

ReuseCode can expose its pipeline as an
[MCP](https://modelcontextprotocol.io) server so external agents (IDEs, Forge
apps, chat clients) can call `define_requirements`, `search_repos`,
`inspect_repo`, `score_repo`, `check_reuse` (full pipeline, no implement step)
and `generate_report`. The server runs **inside** the Sprite — registered as a
Sprite *service*, so the platform restarts it whenever the Sprite wakes and it
survives hibernation.

```bash
fly secrets set REUSECODE_MCP_TOKEN="<random-token>"   # required; server refuses http without it
reusecode sprite mcp                                 # push source + register the service
```

Clients then call `POST https://<app>.fly.dev/mcp` with
`Authorization: Bearer <REUSECODE_MCP_TOKEN>`. The Fly app proxies to the
Sprite URL server-side: the Sprites bearer token (private URL auth) and the MCP
token (`X-ReuseCode-Token`) are injected there, so neither secret reaches the
client. For local use, `reusecode mcp --transport stdio` needs no token.

### Coding agent — pydantic-ai-harness + SpritesSandbox

`reusecode code-agent` is a second agent mode, built on the official
[`pydantic-ai-harness`](https://ai.pydantic.dev) integration: the agent runs on
the controller while `SpritesSandbox` provisions a persistent Sprite and
`Coder` gives it native file-edit, search and shell tools (plus its own
`delegate_task` sub-agents). Unlike `agent-chat` — which execs `reusecode`
inside the Sprite — there is no source push or per-turn bootstrap; the Sprite
just sleeps when idle and keeps its disk.

```bash
pip install 'reusecode[agent,harness]'   # harness extra: pydantic-ai-harness[sprites,coder]
export SPRITE_TOKEN="..."               # any REUSECODE sprite token env name works
export NVIDIA_API_KEY="..."

reusecode code-agent                              # interactive REPL
reusecode code-agent --message "Add a /health route and test it"
reusecode code-agent --sprite my-sprite           # pin the Sprite name
```

The `WorkspaceRef` is persisted under `memory/code_workspace.json`, so the
next invocation reattaches to the same Sprite — same virtualenv, clones and
uncommitted edits. Full message history persists per session
(`code-agent`) via the memory store. Flags: `--working-dir`
(default `/home/sprite/project`), `--no-sub-agents`, `--public-url`, `--json`.

The agent is instructed to keep web apps reachable the Sprite way: bind
`0.0.0.0:8080`, never `nohup`/`&`, and register the server via
`sprite-env services create … --http-port 8080` so Fly's proxy auto-wakes the
Sprite and starts the service on incoming HTTPS requests. Two companion tools
make this verifiable: `manage_sprite_service` (list/create/start/stop/restart/
delete via the sprites-py SDK) and `inspect_sprite_service`, which reads the
service state from `/.sprite/logs/services/<name>.log`, probes the live HTTPS
URL (Bearer auth on private URLs), and raises `ModelRetry` with the log tail
when a deployment is unhealthy so the agent self-heals. A third tool,
`create_sprite_checkpoint`, snapshots the Sprite filesystem (~300 ms CoW) —
the agent is instructed to checkpoint *before* edits, and `inspect_sprite_service`
restores that checkpoint automatically (`auto_rollback`, tracked via
`DeployState.last_checkpoint_id`, persisted next to the workspace ref) when
verification fails, so broken deploys rewind in place. When a session ends,
the Sprite's live URL is printed (it stays asleep at zero compute cost until a
request arrives); `--public-url` switches the URL from private (Bearer token)
to public browser access via `PUT /v1/sprites/{name}` `url_settings.auth`.

#### Web search

The coding agent gets a `web_search` tool for current information (docs,
changelogs, ecosystem comparisons). `REUSECODE_WEB_SEARCH_PROVIDER` selects
the backend: `auto` (default) prefers the Sprites **Tavily connector**
gateway — keyless inside a Sprite, auto-discovered via `/v1/gateway/list` —
then falls back to a keyed Tavily or Brave API. Set
`REUSECODE_WEB_SEARCH_API_KEY` (or `TAVILY_API_KEY`/`BRAVE_API_KEY`) for the
keyed providers, `REUSECODE_TAVILY_GATEWAY_URL` to pin the connector gateway,
or `""` to disable the tool.

#### Fly.io preview deployments

For web projects the agent can call `preview_deploy` to run the app on a
temporary Fly Machine and return a public HTTPS URL, then `preview_destroy`
to delete it (the instructions require destroying previews so leaked Machines
don't keep billing). Credentials resolve lazily: `REUSECODE_FLY_GATEWAY_URL`
→ `FLY_API_TOKEN`/`REUSECODE_FLY_API_TOKEN` → Sprites Fly-connector
auto-discovery inside a Sprite. `REUSECODE_FLY_PREVIEW=0` disables both tools;
`REUSECODE_FLY_APP_NAME` (default `reusecode-preview`, must already exist),
`REUSECODE_FLY_ORG_SLUG`, `REUSECODE_FLY_PREVIEW_IMAGE` and
`REUSECODE_FLY_API_BASE` tune the deployment. Requires the `.[preview]` extra
conceptually — it only needs `httpx`, already a core dependency.

#### Task-aware model routing

`REUSECODE_MODEL_ROUTING` (default on) maps task types to the best model on
the NVIDIA NIM roster — e.g. `glm-5.3-flash` for fast checks,
`kimi-k3.1-pro` for coding and 1M-token context, `mistral-large-4-1t-a52b`
for deep reasoning, `nemotron-3.5-super-vl-120b-a12b` for research/vision.
The coding agent can also switch mid-turn with the `select_model` tool.
Override any task with `REUSECODE_MODEL_<TASK>` (e.g.
`REUSECODE_MODEL_CODING=kimi-k3.1-pro`); `REUSECODE_MODEL_ROUTING=0` disables
routing entirely. See [`model_router.py`](reusecode/model_router.py) for the
full roster.

#### MCP servers, capabilities and computer use

`REUSECODE_MCP_SERVERS` accepts a JSON list of MCP server specs (e.g.
`'[{"type":"stdio","cmd":"uvx","args":["mcp-server-brave-search"]}]'`) that
are attached to the harness `McpServers` capability — requires the `mcp`
extra (`fastmcp`). `REUSECODE_AGENT_CAPABILITIES` is a comma-separated list
enabling harness capabilities such as `current_time`, `detect_loops`,
`report_tool_errors`, `tool_output_limits` and `planning` (`"none"` disables
all). `REUSECODE_COMPUTER_USE=1` gives the Sprite an X11 desktop and the
`computer` tool so the agent can see and control the screen.

### Running locally

Run the web service on your development machine and have it control a Sprite by
setting `SPRITE_TOKEN` and `NVIDIA_API_KEY`, then start
`reusecode web --engine builtin --host 127.0.0.1 --port 8090`. API calls and the
browser interface use the Sprite. For direct local research without a Sprite,
run `reusecode run "<idea>"` instead.

---

## License

MIT — see [`LICENSE`](LICENSE).
