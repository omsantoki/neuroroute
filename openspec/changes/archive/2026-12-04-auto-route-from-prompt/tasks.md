## 1. Routing

- [x] 1.1 `start_from_difficulty` switch and floor in `select_route`; verify in `tests/test_policy.py`
- [x] 1.2 Raise-only learned suggestion without tie-break; verify in `tests/test_learned.py`
- [x] 1.3 Ladder passes the switch to the suggester; verify in `tests/test_ladder.py`

## 2. Frontends

- [x] 2.1 Web test bench without a mode picker; overview, characteristics, appendix and ladder copy
- [x] 2.2 Dashboard live view without a mode radio

## 3. Verify

- [x] 3.1 pytest, ruff, vitest, web build
- [x] 3.2 Benchmark NeuroRoute with the switch on and off; keep the better default
- [x] 3.3 README routing and results; graphify update
