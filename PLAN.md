# ReuseCode — 4-Phase Plan

## Phase 1: Bitbucket connector (days 1-4)

- Discovery/inspection/scoring are typed against the `GitHubConnector` protocol in `connectors/github.py` (7 methods, GitHub-shaped JSON).
- Add `connectors/bitbucket.py` implementing the same 7 methods, converting Bitbucket responses into GitHub's shape. Pipeline stays untouched.
- Subclass `_HttpConnector` to reuse retries/backoff. Rename protocol to `RepoConnector`, keep old name as alias.
- Add settings `REUSECODE_BITBUCKET_GATEWAY_URL` and `REUSECODE_BITBUCKET_TOKEN`. `discover_connector_gateway("bitbucket")` works generically, but confirm Sprites offers a Bitbucket connector via the `available` list from `/v1/gateway/list`; fall back to token if missing.
- Composite connector fans out across providers, prefixes names `bitbucket:ws/repo`. `_metadata`/`_evaluations` dicts keyed by `full_name` — unprefixed names could collide.
- `FixtureBitbucketConnector` for offline tests, modeled on `fixtures/offline_github.py`.
- **Search gap:** Bitbucket global public-repo list deprecated; use workspace-scoped `q` filtering for org workspaces ("reuse internal code first"). Public discovery via existing Tavily web search with `site:bitbucket.org`, then fetch each hit.
- Bitbucket has no SPDX license field or star count. Read LICENSE file, use watchers/forks, tune scoring weights.
- Check `execution/cloning.py` for GitHub URL assumptions before relying on clone.

## Phase 2: MCP backend inside the Sprite (days 5-8)

- `reusecode/mcp_server.py` using FastMCP (already in `mcp` extra). Tools: `define_requirements`, `search_repos`, `inspect_repo`, `score_repo`, `check_reuse` (full pipeline, no implement), `generate_report`. All wrap `ReuseCodeAgent`.
- `reusecode mcp --transport http` CLI command.
- Must run **inside** the Sprite — connectors authenticate by Sprite request signature, so a server on the Fly controller can't reach them.
- Start from Sprite bootstrap, expose on Sprite URL. `SpritesClient.set_url_auth` supports `public` and `sprite`. Use sprite auth + bearer token check; never unauthenticated.
- `/mcp` pass-through on the Fly web app so tokens stay server-side.
- Unverified: whether a Sprite keeps a long-lived server alive when idle. Test first; use `/api/warmup`.

## Phase 3: Forge layer for Codegeist (days 9-13) — IMPLEMENTED, unverified live

- `forge/` folder: manifest, `rovo:mcp` module listing tools, `rovo:skill` with `SKILL.md`, Jira issue panel. DONE.
- Forge handlers call the Sprite MCP endpoint; declare that egress in the manifest. DONE (`permissions.external.fetch.backend` → reusecode.fly.dev).
- Forge side must actually touch Atlassian: read Jira issue → `IdeaSpec` → comment verdict back. Python Bitbucket connector alone doesn't satisfy the integration rule. DONE (`issue-panel.js`: `asUser().requestJira` read + ADF comment write).
- Ask on the Devpost Q&A whether a Sprite-backed app passes the "runs on Forge" check. TODO (user).
- **Timeout constraint discovered:** Forge caps action invocations at 55s and UI resolver calls at ~25s; the pipeline takes minutes. Solution: MCP server gained async job tools `start_reuse_check`/`reuse_check_status` (+ fast `repo_info`); Forge exposes them as an action pair and the panel polls `analysisStatus` then calls `postVerdict`.
- **TODO:** install Forge CLI (`npm i -g @forge/cli`), `forge register` (writes `app.id`), `forge variables set --encrypt REUSECODE_MCP_TOKEN`, `forge deploy`; verify `handler: index.<export>` resolution and `jira:issuePanel` icon property.

## Phase 4: Ship (days 14-16)

- Offline tests mirroring `test_connector_http.py`; update CI and README.
- Public demo video under 5 minutes; prepare install link.
- Write down what changed since Hacksgiving (rules require an existing project be updated or rebuilt on Forge after the period began).
