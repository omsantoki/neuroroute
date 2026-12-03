## 1. Fix

- [x] 1.1 Detect the answer's language and skip the code check for non-Python code; verify in `tests/test_hard_checks.py`

## 2. Verify and record

- [x] 2.1 Stored benchmark code answers are all still classified as Python (offline: 856 stored code answers across all results files, 0 non-Python)
- [x] 2.2 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 2.3 Re-route one of the C++ questions and confirm it no longer ends at 0.20 (palindrome in C++, balanced: confidence 1.0 at tier 2, no escalation, $0.002; before: tier 2 then tier 3, 0.20)
- [x] 2.4 Run `graphify update .`
