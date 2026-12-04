## Context

`select_route` takes the base tier from the first matching rule, then replaces it with
`profile.suggested_tier` when the learned router (or its LLM tie-break) ran. The router
was trained on 134 items, 124 labelled tier 1, so its suggestion is almost always tier 1.
Before this change, a local dry run of the analyzer over the 112 test items showed that
19 math/code items rate difficulty 3-4 (rule tier 2 or 3) but started at tier 1. NeuroRoute
answered 18 of them correctly starting small, so the difficulty start may cost more without
gaining accuracy. That is why the start rule is a policy switch and both settings are
benchmarked.

## Decisions

- **Policy switch, not a code fork.** `start_from_difficulty: bool` in `policies.yaml`.
  On: base tier = max(rule tier, suggested tier). Off: the suggestion replaces the rule
  tier as before. The benchmark runs the other setting through `POLICIES_PATH` pointing
  at a copy of the policy and calibration files.
- **Raise-only suggester.** `TierSuggester.suggest(..., raise_only=True)` returns the rule
  tier with source `heuristic` when the learned tier is not higher, skipping the LLM
  tie-break, so the floor never pays for a call whose answer is discarded.
- **Frontends send `balanced`.** The mode stays a backend concept (benchmark systems,
  OpenAI model names, MCP tool, telemetry). The test bench shows the default policy's
  benchmark headline where the mode picker was.

## Outcome

Held-out split, fixed baselines replayed, NeuroRoute answered fresh:

| Start policy | Accuracy | Avg cost / query | p50 | Escalated |
|---|---:|---:|---:|---:|
| `start_from_difficulty: true` (`20261204T150115Z`) | 89.3% | $0.00136 | 8.29 s | 18% |
| `start_from_difficulty: false` (`20261204T150349Z`) | 92.9% | $0.00102 | 8.11 s | 22% |

18 items started higher with the floor; none of them changed correctness. The four
items that differ took the same route in both runs (sampling noise). The floor costs 33%
more for no accuracy, so the bundled policy ships with it off; the switch stays.

## Impact / Blast radius

From `graphify query "routing mode selector cheap balanced best in web test bench,
dashboard, api and benchmark"` and `graphify explain` on `select_route()`,
`._suggest_tier()` and `benchmark/systems.py`:

Modify:
- `neuroroute/planner/policy.py`: `Policy.start_from_difficulty`; `select_route` floor
- `neuroroute/planner/policies.yaml`: the switch
- `neuroroute/analyzer/learned.py`: `TierSuggester.suggest(raise_only=...)`
- `neuroroute/escalation/ladder.py`: pass `raise_only` from the policy
- `web/src/sections/TestBench.tsx`: drop the mode picker, show the routing note
- `web/src/sections/Overview.tsx`, `web/src/sections/Characteristics.tsx`,
  `web/src/sections/Appendix.tsx`, `web/src/components/Ladder.tsx`: copy that refers to
  choosing a mode
- `dashboard/app.py`: drop the live view's mode radio
- `tests/test_policy.py`, `tests/test_learned.py`, `tests/test_ladder.py`: new cases
- `README.md`: routing description and results

Create: none.

Not touched: API request models, OpenAI-compatible model names, MCP tool, benchmark code
(it already runs only balanced unless `--modes` says otherwise).
