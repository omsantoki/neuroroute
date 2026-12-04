## Why

The SNH-AI-02 statement asks the system to decide, per input, how much compute budget
to allocate, whether an external tool is needed, and to treat high-risk requests with
multiple models and verification; easy requests should be fast. NeuroRoute covers the
pipeline but uses one global budget, has no notion of risk, never calls an external
tool unless a Tavily key is set, and answers easy queries in 4-6 s. Its docs also use
different names from the statement's stages.

## What Changes

- **Risk flag.** The analyzer marks high-stakes requests (medical, legal, financial,
  security advice) as high risk, outside math word problems. High-risk plans start at
  tier 2 or above, verify every attempt and use a higher confidence bar.
- **Per-query compute budget.** The planner allocates a cost and latency budget from
  difficulty, mode and risk, capped by `MAX_COST_PER_QUERY_USD` and `MAX_LATENCY_MS`.
  The ladder enforces the plan's budget instead of the global caps.
- **Fast lane.** Easy, low-risk chat and factual queries in cheap and balanced mode skip
  the learned router and run tier 1 with minimal reasoning effort.
- **Key-free web lookup.** Without `TAVILY_API_KEY`, the web search tool uses Wikipedia's
  public search API (`WEB_SEARCH_FALLBACK`, on by default).
- **Plan in the result.** `RouteResult.plan` carries start tier, bar, budget, risk and
  fast lane, so clients can show the decision.
- **Statement stage names** in the README and the web frontend (Complexity Estimator,
  Model/Tool Graph Generation, Execution, Confidence Check, Escalation/Termination);
  third-party disclosure section; MIT LICENSE.

## Capabilities

### Modified Capabilities
- `query-analysis`: profiles carry a risk level and the domains that triggered it.
- `execution-planning`: plans carry a per-query budget, risk handling and the fast lane.
- `escalation`: the ladder enforces the plan's budget.
- `tool-execution`: web search falls back to Wikipedia without a Tavily key.

## Impact

- Code: analyzer, planner (policy + graph builder), ladder, tools, config, API health,
  types, web frontend (types, test bench pipeline strip, overview procedure).
- Benchmark results change; NeuroRoute modes are re-answered (~$0.65) and the README's
  results section is rewritten from the new file.
