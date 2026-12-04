## Context

`_task_type` returns `chat` as its last fallback and `_difficulty` starts at 1, so short
instructions with no keyword are indistinguishable from greetings. The fast lane, the
chat prompt and the difficulty-1 budget then all apply. Independently, `allocate_budget`
ignores the start tier chosen by the learned router, and the ladder's step-down loop
discards a start tier whose estimate exceeds the budget.

## Decisions

- **A flag, not a new task type.** `learned.heuristic_features` one-hot encodes
  `TaskType` and the keyword groups; a new task type or keyword group would change the
  feature vector of the shipped `models/router.pkl`. `QueryProfile.unmatched` (default
  False) carries the information instead.
- **Unmatched policy section.** `unmatched: {prompt, min_budget_usd, min_budget_ms}` in
  the policy file, modelled as a `TaskPolicy` with a prompt key. `Policy.task_for` and
  `Policy.prompt_for` pick it for unmatched profiles, so the ladder, the graph builder,
  the budget and the baselines share one rule.
- **Start-tier floor.** `budgets.min_by_start_tier` raises the budget to fit the planned
  start tier (tier 3: $0.04, 30 s; tier 2: $0.010, 22 s). One tier 3 attempt is about
  $0.031 for a 200-token prompt. The global caps still bound the result, and the
  ladder's step-down loop stays as the safety net when they bind.
- **Baselines use `prompt_for`.** The fixed baselines must keep the same system prompt as
  NeuroRoute for a fair comparison.

## Impact / Blast radius

Modify:
- `neuroroute/types.py`: `QueryProfile.unmatched`
- `neuroroute/analyzer/heuristics.py`: set `unmatched` in `analyze`
- `neuroroute/planner/policy.py`: `UnmatchedPolicy`, `BudgetPolicy.min_by_start_tier`,
  `Policy.task_for` / `prompt_for`, `FastLanePolicy.applies`, `allocate_budget`, `select_route`
- `neuroroute/planner/policies.yaml`: `unmatched` section, `min_by_start_tier`
- `neuroroute/planner/graph_builder.py`: `prompt_for`
- `neuroroute/escalation/ladder.py`: `prompt_for`, `task_for`
- `benchmark/baselines.py`: `prompt_for` (same prompts as NeuroRoute)
- `tests/test_analyzer.py`, `tests/test_policy.py`, `tests/test_ladder.py`
- `README.md`: results

Create:
- `benchmark/datasets/unmatched.jsonl`
- `benchmark/results/...` reports from the runs

## Measurement

The learned router predicts tier 1 for every large-set item, and an offline check of
every test item (learned and rule tiers, with and without the start-tier floor) found no
start-tier change outside the unmatched items. Changing the policy changes NeuroRoute's
response-cache key, so a full re-run would repeat ~1,030 unchanged routes and add only
sampling noise. Only the affected items are re-run (35 large-set, 11 hard-set items, all
systems), and their records replace the old ones in the previous reports; the merged
reports say so.

## Risks

- Unmatched prompts now pay for the learned-router embedding and may escalate further;
  measured on the new set and the large set.
- The start-tier floor can raise cost where the learned router asks for tier 3 on an
  easy prompt; measured on the large set.
