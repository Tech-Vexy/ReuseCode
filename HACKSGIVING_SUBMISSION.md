# ReuseCode — Fly.io Hacksgiving 2026 Submission

> **Discover before you generate.** ReuseCode is a reuse-first software engineering
> agent that researches existing open-source implementations, evaluates them with
> graded evidence, and recommends an implementation strategy — before writing a
> single line of new code.

## What it does

Given a natural-language software idea, ReuseCode:

1. Decomposes the idea into structured requirements (features with priorities).
2. Generates GitHub search queries and discovers candidate repositories.
3. Retrieves repository metadata (stars, licence, activity, commit SHA).
4. Inspects candidates in two passes: shallow (README, tree, manifests) then
   targeted source inspection for the most promising ones.
5. Evaluates each candidate against requirements with four evidence levels:
   `README` → `SOURCE` → `TEST` → `EXECUTION` (negation detection included).
6. Issues exactly one evidence-backed verdict: `USE`, `FORK`, `COMBINE`,
   `BUILD`, or `INSUFFICIENT EVIDENCE`.
7. Fork-and-adapts the highest-priority missing feature and runs the project's
   own tests to verify the result.

## Demo flow

```bash
# 1. Set credentials
export SPRITE_TOKEN="<your Sprites API token>"
export GOOGLE_API_KEY="<your Gemini API key>"

# 2. Run the full pipeline inside a Sprite (recommended)
reusecode sprite run "School management system for a single school, \
built with Python and SQLite. Needs student registration, RBAC and reporting."

# 3. Or start the browser coding agent
reusecode web --engine builtin --host 0.0.0.0 --port 8090
# Open http://localhost:8090 and type your software idea
```

## API example

```bash
curl http://localhost:8090/api/run \
  -H "Content-Type: application/json" \
  -d '{"idea":"A Python package for parsing CSV files","implement":false}'
```

Returns the full `RunReport` JSON: verdict, recommended foundation, per-candidate
scores, feature-coverage table with evidence, risks, next steps, and recorded
metrics.

## Fly.io Sprites usage

ReuseCode uses Sprites in two ways:

### 1. Controller → Sprite (custom REST client)

The CLI controller (`reusecode sprite run`, `sprite exec`, `sprite push`) talks
to the Sprites REST API through the custom `SpritesClient` in
[`reusecode/sprites.py`](reusecode/sprites.py). It provisions the Sprite, pushes
the source tree as a gzip tarball, runs the pipeline there, and streams results
back. The GitHub connector gateway authenticates API calls from inside the Sprite
by request signature, so no GitHub token is needed there.

### 2. Pydantic AI Harness path (`--engine pydantic-ai`)

`build_sprite_agent()` in [`reusecode/agent.py`](reusecode/agent.py) composes
three Pydantic AI Harness capabilities:

```python
from pydantic_ai import Agent, RunContext
from pydantic_ai.capabilities import Hooks
from pydantic_ai.run import AgentRunResult
from pydantic_ai_harness.coder import Coder
from pydantic_ai_harness.sprites_sandbox import SpritesSandbox

sandbox = SpritesSandbox(
    working_dir="/home/sprite/reusecode",
    authority="none",           # workspace holds untrusted cloned repos
    path_authority={
        "/work/reusecode": "operator",  # ReuseCode's own files get operator trust
    },
)

hooks = Hooks()

@hooks.on.run_error
async def cleanup(ctx: RunContext[Any], *, error: BaseException) -> AgentRunResult[Any]:
    import anyio
    if ctx.workspace.ref is not None:
        with anyio.move_on_after(30, shield=True):
            await SpritesSandbox().destroy(ctx.workspace.ref)
    raise error

agent = Agent(model, capabilities=[sandbox, Coder(repo_context=False), hooks])
```

Key alignment with the official
[Sprites sandbox docs](https://ai.pydantic.dev/harness/sprites-sandbox/):

| Feature | Implementation |
|---|---|
| `authority='none'` for untrusted workspace | ✅ workspace-level default |
| `path_authority` for operator-trusted app files | ✅ per-directory override |
| `on_run_error` hook signature | ✅ `RunContext[Any], *, error` → `AgentRunResult[Any]` |
| `client=` for shared `AsyncSpritesClient` | ✅ passed through from `build_sprite_agent` |
| `WorkspaceRef` Sprite reuse across turns | ✅ returned in SSE `done` event, accepted on next request |
| `Coder(repo_context=False)` defer workspace creation | ✅ |

### Sprites Connectors used

- **GitHub connector** — auto-discovered inside the Sprite via
  `GET /v1/gateway/list`. No GitHub token or gateway URL in environment variables.
- **Pinecone connector** (optional) — semantic vector memory across runs. Embeds
  candidate repositories and recalls previously-indexed ones for new ideas.

## Multi-turn Sprite reuse

The `done` SSE event from `/api/chat` includes:

```json
{ "stage": "done", "response": "...", "workspace_ref": { "provider": "sprites", "id": "<id>" } }
```

The browser sends `workspace_ref` back on the next turn to reattach to the same
Sprite without uploading the full message history. The message history also embeds
the ref (Pydantic AI's native mechanism), so both paths work.

## Project structure

```
reusecode/
├── agent.py          # Deterministic pipeline + Pydantic AI tools + harness builders
├── sprites.py        # Custom Sprites REST client (controller CLI path)
├── main.py           # CLI entrypoints, web server, SSE chat handler
├── config.py         # All settings from env vars (REUSECODE_*)
├── connectors/       # GitHub connector + Sprites gateway auto-discovery
├── discovery/        # Search, metadata, shallow + targeted inspection
├── evaluation/       # Feature evidence classification + suitability scoring
├── execution/        # Clone, adapt, test (fork & adapt stage)
├── reporting/        # REUSE_PLAN.md writer
├── memory/           # JSON research persistence + metrics
└── vectors/          # Optional Pinecone semantic memory
```

## Submission checklist

- [x] Runs on Fly.io Sprites (`reusecode sprite run "..."`)
- [x] Uses the GitHub Sprites Connector (zero-config inside a Sprite)
- [x] Uses Pydantic AI Harness `SpritesSandbox` + `Coder` for the web chat agent
- [x] `authority='none'` for untrusted workspace, `path_authority` for app files
- [x] `on_run_error` hook cleans up Sprites on failure
- [x] `WorkspaceRef` multi-turn Sprite reuse via SSE `done` event
- [x] Optional Pinecone Sprites Connector for semantic memory
- [x] Offline test suite (100+ tests, no network or credentials required)
- [x] MIT licence
