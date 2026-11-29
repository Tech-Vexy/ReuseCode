# Hacksgiving demo and submission packet

## Short project description

ReuseCode is a reuse-first coding agent. Before it writes code, it searches GitHub for existing projects, inspects their source and tests, compares feature coverage and licensing, and recommends whether to use, fork, combine, or build. It runs on a persistent Fly.io Sprite and uses the Sprite's GitHub connector; implementation is a separate, explicit step after the evidence-backed recommendation.

## Demo flow

1. Open the deployed ReuseCode web service and enter the caller API token.
2. Submit an idea with concrete requirements and a preferred stack, for example: “A Python and SQLite school management app for one school, with student enrollment, role-based access, and term reports.”
3. Show the research stages and the generated `REUSE_PLAN.md`: search queries, candidate repositories, feature-level evidence, recommendation, license notes, risks, and next steps.
4. Point out that the first request is plan-only. Review the selected foundation and evidence before requesting implementation.
5. If the result recommends `USE` or `FORK`, make a second request with `implement: true`. Show the baseline test result, changed files, and post-change test result from the Sprite.

Keep the demo focused on one idea and the actual results returned by the live GitHub connector. Do not present fixture output as live research.

## API demo request

```bash
curl "$REUSECODE_URL/api/run" \
  -H "Authorization: Bearer $REUSECODE_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"idea":"A Python and SQLite school management app for one school, with student enrollment, role-based access, and term reports","implement":false}'
```

For the implementation step, repeat the request with `"implement":true` after reviewing the plan.

## Verified live research run

On 2026-11-29, the deployed web service completed a plan-only school-management request with HTTP 200. The run executed on the Sprite and reported the Sprites Gateway GitHub connector as reachable and authenticated. Repository search, tree, and content routes passed their probes. It returned 15 candidates, evaluated five in detail, and recommended `FORK` of `Vishnugurav/SE_Project` (score 83.86). The generated plan was written to `/work/REUSE_PLAN.md` in the Sprite.

This verifies live discovery and planning only. An `implement: true` follow-up also reached the Sprite and connector, but did not produce a working adaptation: baseline verification failed for `Kyle1-2-3/brentwood-assistant`, no files were changed, and no post-change tests ran. That run attempted a different repository from the plan's recommended foundation. Treat fork-and-adapt verification as an outstanding engineering issue; do not claim it works in the demo.

## Social post draft

> I built ReuseCode for Fly.io Hacksgiving: a coding agent that researches GitHub projects before it starts coding. It inspects real source and tests, compares evidence and licenses, recommends a foundation, and can then fork and adapt it on a Fly.io Sprite using the GitHub connector. Demo: [add demo link] Code: https://github.com/Tech-Vexy/ReuseCode @flydotio

## Submission checklist

- [x] Deploy the Fly Machine web controller and confirm `/healthz`.
- [x] Confirm `POST /api/run` completes live research on the Sprite through the granted GitHub connector.
- [ ] Fix and verify implementation candidate consistency and baseline test execution.
- [ ] Record and publish a short demo showing research before implementation; only claim research and planning until adaptation is verified.
- [ ] Share the project with the demo and code links, tagging `@flydotio`.
- [ ] Submit the code link, demo link, and short description in the Hacksgiving form before its deadline.
