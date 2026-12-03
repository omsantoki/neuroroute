## 1. Fix

- [x] 1.1 Estimate power sizes in `_parse` and reject oversized ones; verify in `tests/test_tools.py`
- [x] 1.2 Return None from `evaluate_number` on overflow; verify in `tests/test_hard_checks.py`

## 2. Verify and record

- [x] 2.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 2.2 Compare old and new `calculate` on the benchmark dataset queries offline (0 of 251 calculator results and 0 of 784 stored math checks change)
- [x] 2.3 Route "What is 9^9^9?" once and confirm the API answers and stays responsive (answered in 14 s at tier 1; /health returned 200 while it ran)
- [x] 2.4 Run `graphify update .` and confirm with `graphify explain`
