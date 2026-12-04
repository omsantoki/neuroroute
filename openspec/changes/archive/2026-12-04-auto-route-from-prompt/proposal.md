## Why

SNH-AI-02 asks the system itself to decide, per input, which model runs and how much
compute to spend ("Easy request → Small model", "Moderate request → RAG + medium model").
The web frontend and the dashboard instead ask the user to pick a routing mode (cheap,
balanced, best), which reads as handing that decision to the user. And the learned router,
trained mostly on "tier 1 is enough" labels, overrides the difficulty rules, so moderate
and hard prompts almost always start on the smallest model.

## What Changes

- **No mode choice in the frontends.** The web test bench and the dashboard's live view
  show a prompt box only; every query is routed automatically with the default policy
  (balanced). The API keeps its optional `mode` field and the OpenAI model names for
  existing clients.
- **Difficulty sets the starting tier** when the policy's `start_from_difficulty` is on:
  the first matching difficulty rule gives the lowest starting tier, and the learned
  router can only raise it. When the router suggests a lower tier, no LLM tie-break call
  is made.
- **Benchmark both start policies** on the held-out split and keep the one with the better
  cost/accuracy trade-off as the default.

## Capabilities

### Modified Capabilities
- `execution-planning`: optional difficulty floor for the starting tier.
- `query-analysis`: the learned suggestion can be limited to raising the rule tier.
- `web-frontend`: the test bench has no mode selector.
- `dashboard`: the live view has no mode selector.

## Impact

- Code: planner policy and policy file, learned suggester, ladder, web test bench and
  overview copy, dashboard live view, tests.
- Benchmark: NeuroRoute is re-answered once per start policy (about $0.30 in total);
  fixed baselines replay from cache. README results are rewritten.
