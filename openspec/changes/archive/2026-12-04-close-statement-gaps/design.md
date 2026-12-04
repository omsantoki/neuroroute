## Context

`select_route` maps a profile and mode to a start tier, max tier and threshold. The ladder
enforces `MAX_COST_PER_QUERY_USD` and `MAX_LATENCY_MS` for every query. The learned
router's features iterate over the analyzer's `KEYWORDS`, so new keyword groups would
change the shipped model's input size.

## Decisions

**Risk keywords live outside `KEYWORDS`.** A separate `RISK_TERMS` table and
`features["risk_hits"]` keep the learned router's feature vector unchanged. Risk is
`high` when a domain matches and the task is not math (GSM8K-style money problems mention
loans and tax without asking for advice).

**Budget table in the policy.** `budgets.by_difficulty` gives a base cost and latency per
difficulty; `mode_scale` and `high_risk_scale` multiply it; the settings caps bound it.
The ladder's step-down, escalation-cost and latency checks read `plan.budget_usd` and
`plan.budget_ms`.

**High risk = higher start, verify everywhere, higher bar.** `risk.min_start_tier`,
`risk.min_threshold` and a `verify` override in `build_attempt_graph` (adds the LLM
verifier even on tier 3). Mode caps still apply (cheap stays at tier 2 at most).

**Fast lane.** `fast_lane` policy section: max difficulty, task types, modes and tier-1
option overrides (`reasoning_effort: minimal`). The ladder skips the suggester for these
queries; escalated attempts use normal options.

**Wikipedia as the key-free lookup.** `WikipediaSearch` calls the MediaWiki search API,
then the intro extracts of the top pages, and returns the same result shape as Tavily.
It sends a generic User-Agent and only the query text.

## Impact / Blast radius

Graph queries (`graphify query "select_route RoutePlan threshold start tier max tier budget
escalation ladder"`) and the reads of the touched symbols give:

Modify:
- `neuroroute/types.py`: `QueryProfile.risk`, `risk_domains`; `PlanSummary`; `RouteResult.plan`
- `neuroroute/analyzer/heuristics.py`: risk terms and `_risk`
- `neuroroute/planner/policy.py`, `neuroroute/planner/policies.yaml`: budgets, risk, fast lane
- `neuroroute/planner/graph_builder.py`: verify and option overrides
- `neuroroute/escalation/ladder.py`: plan budget, fast lane, plan summary
- `neuroroute/confidence/verifier.py`: the verifier node's reasoning effort comes from its
  params (live check showed the verifier is 3 s of a 5 s fast-lane route)
- `neuroroute/executor/tools/web_search.py`: `WikipediaSearch`
- `neuroroute/executor/tools/__init__.py`: provider name in tool node data
- `neuroroute/config.py`: `web_search_fallback`; provider status
- `neuroroute/api/main.py`: wire the fallback
- `.env.example`, `README.md`
- `web/src/lib/types.ts`, `web/src/sections/TestBench.tsx`, `web/src/sections/Overview.tsx`,
  `web/src/sections/Appendix.tsx`, `web/src/styles/manual.css`, `web/src/lib/routeDag.ts`
- Tests: `tests/test_analyzer.py`, `tests/test_policy.py`, `tests/test_ladder.py`,
  `tests/test_tools.py`, `tests/test_health.py`

Create:
- `LICENSE`

## Risks / Trade-offs

- Tighter budgets on easy queries can stop an escalation that would have helped → the
  benchmark re-run measures it and the README reports what changed.
- Minimal reasoning effort may lower tier-1 quality → only on difficulty-1 chat/factual
  queries, and confidence still gates the answer.
- Wikipedia is not real-time → labelled as an encyclopedia lookup; Tavily is used when set.
