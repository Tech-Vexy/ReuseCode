---
name: reuse-research
description: Analyse a software idea or Jira issue for reusable open-source foundations. Use when the user wants to know whether existing code can be reused before building something new.
allowed-tools: start-reuse-check reuse-check-status search-repos inspect-repo score-repo repo-info
---

# Reuse-first research

ReuseCode answers "should we build this, or reuse what already exists?" before
any code is written. It searches GitHub and Bitbucket (internal workspaces
first), inspects candidates with graded evidence, scores them against the
requirements, and returns exactly one verdict: USE, FORK, COMBINE, BUILD, or
INSUFFICIENT EVIDENCE.

## Workflow

1. Call `start-reuse-check` with the user's idea (a Jira issue summary plus
   description works well). It returns a `job_id` immediately because the
   pipeline takes minutes.
2. Poll `reuse-check-status` with that `job_id` until `status` is `done`
   (or `error`). The done payload's `summary` carries the verdict, the
   recommended foundation repository, and the top-scoring candidates.
3. If the user wants more detail on one candidate, call `inspect-repo` with
   its `full_name` (for example `owner/repo` or `bitbucket:workspace/repo`).
4. To score a specific repository against refined requirements, call
   `score-repo` with `full_name` and `idea`.
5. For a fast single lookup, call `repo-info` with a `full_name`.

## Guidance

- Always lead with the verdict and the recommended foundation; quote scores
  only as supporting evidence.
- Mention the licence of the recommended repository — reuse rights matter.
- For BUILD verdicts, say plainly that nothing reusable was found rather than
  guessing at partial matches.
- Bitbucket candidates are prefixed `bitbucket:` — strip nothing, pass the
  full prefixed name back to `inspect-repo`/`score-repo`.
- `search-repos` alone is faster than a full check when the user only wants
  the candidate list, not a verdict.
