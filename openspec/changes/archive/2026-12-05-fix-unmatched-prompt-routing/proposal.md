## Why

When no keyword matches and a prompt is not a question ("Design a multi-region rate
limiter", "Give me the DOI of ..."), the analyzer falls back to task type `chat` at
difficulty 1. Such prompts then take the fast lane (no learned router, tier 1 with
minimal reasoning), get the "reply briefly" chat prompt, and a $0.006 budget that rules
out a tier 3 attempt, so a hard request can never reach the flagship. 35 of the 1,062
large-set items and 11 of the 100 hard items hit this fallback.

Separately, the budget depends only on difficulty: when the learned router suggests
tier 3 for a difficulty-1 prompt, the ladder steps the start tier back down because the
tier 3 estimate is over the difficulty-1 budget, so the router's suggestion is lost.

## What Changes

- **Analyzer.** The profile marks prompts that are typed chat only because nothing
  matched (`unmatched`); greetings are not unmatched. No change to task types or keyword
  groups, so the shipped learned router keeps its feature layout.
- **Planner.** Unmatched prompts skip the fast lane, use a configurable prompt (the
  default one) and a minimum budget that leaves room for one tier 3 attempt.
- **Budget follows the start tier.** A per-start-tier minimum budget raises the budget
  so that the planned start tier fits, still capped by the global limits.
- **Benchmark.** A hand-written test set of checkable prompts with no keywords; the
  fixed baselines use the same prompt choice as NeuroRoute.

## Capabilities

### Modified Capabilities
- `query-analysis`: unmatched flag.
- `execution-planning`: fast lane excludes unmatched prompts; budget floors for
  unmatched prompts and the start tier.
- `benchmark-datasets`: unmatched dataset.

## Impact

- Code: `types.py`, `analyzer/heuristics.py`, `planner/policy.py`, `planner/policies.yaml`,
  `planner/graph_builder.py`, `escalation/ladder.py`, `benchmark/baselines.py`.
- Paid runs, under $1: the new set before and after, and the 35 affected large-set and
  11 affected hard-set items (other routes are unchanged; see design).
