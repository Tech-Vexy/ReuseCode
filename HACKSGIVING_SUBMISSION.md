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

## Social post draft

> I built ReuseCode for Fly.io Hacksgiving: a coding agent that researches GitHub projects before it starts coding. It inspects real source and tests, compares evidence and licenses, recommends a foundation, and can then fork and adapt it on a Fly.io Sprite using the GitHub connector. Demo: [add demo link] Code: https://github.com/Tech-Vexy/ReuseCode @flydotio

## Submission checklist

- [ ] Deploy the Fly Machine web controller and confirm `/healthz`.
- [ ] Confirm `POST /api/run` completes live research on the Sprite through the granted GitHub connector.
- [ ] Record and publish a short demo showing research before implementation.
- [ ] Share the project with the demo and code links, tagging `@flydotio`.
- [ ] Submit the code link, demo link, and short description in the Hacksgiving form before its deadline.
