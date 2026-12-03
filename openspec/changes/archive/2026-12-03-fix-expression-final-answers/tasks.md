## 1. Fix

- [x] 1.1 Evaluate expression final answers in `final_number`; verify in `tests/test_confidence.py` and `tests/test_hard_checks.py`
- [x] 1.2 Return no calculator result for several separate expressions; verify in `tests/test_tools.py`

## 2. Verify and record

- [x] 2.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 2.2 Compare old and new `final_number` and `calculate` on the stored benchmark answers and dataset queries offline (0 of 784 stored answers and 0 of 251 dataset queries change, so the benchmark results stand)
- [x] 2.3 Route the repro query once and confirm it stops without escalating (both orders stop at tier 1, confidence 1.0, no escalation)
- [x] 2.4 Run `graphify update .` and confirm with `graphify explain "final_number"`
