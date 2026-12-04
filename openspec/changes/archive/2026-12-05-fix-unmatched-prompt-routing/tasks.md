## 1. Routing

- [x] 1.1 `QueryProfile.unmatched` set by the analyzer; verify in `tests/test_analyzer.py`
- [x] 1.2 Unmatched policy, `task_for` / `prompt_for`, fast lane exclusion; verify in `tests/test_policy.py`
- [x] 1.3 Start-tier budget floor in `allocate_budget` / `select_route`; verify in `tests/test_policy.py`
- [x] 1.4 Ladder, graph builder and baselines use the helpers; verify in `tests/test_ladder.py`

## 2. Benchmark

- [x] 2.1 `unmatched.jsonl` test set; every item is unmatched at difficulty 1
- [x] 2.2 Before run on the new set
- [x] 2.3 After runs: new set, affected large-set and hard-set items merged into the reports

## 3. Docs and verify

- [x] 3.1 README results; pytest, ruff; graphify update
