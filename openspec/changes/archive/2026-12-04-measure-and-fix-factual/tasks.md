## 1. Factual accuracy

- [x] 1.1 Per-task policy (skip tiers, lookup on escalation, minimum budget); verify in `tests/test_policy.py`, `tests/test_ladder.py`
- [x] 1.2 Alias match without a trailing parenthetical; verify in `tests/test_benchmark.py`

## 2. Evaluation

- [x] 2.1 Ablation and threshold variants in run_eval
- [x] 2.2 Oracle, confidence buckets and difficulty breakdown in reports and plots
- [x] 2.3 Risk-flag evaluation and dataset
- [x] 2.4 Semantic-cache evaluation and pairs
- [x] 2.5 Large and hard dataset builders

## 3. Runs

- [x] 3.1 Test split with the factual fix
- [x] 3.2 Ablations and threshold dial
- [x] 3.3 Risk and cache evaluations
- [x] 3.4 Hard set
- [x] 3.5 Large set

## 4. Docs and verify

- [x] 4.1 Web Characteristics: oracle, calibration, difficulty
- [ ] 4.2 README results; pytest, ruff, vitest, build; graphify update
