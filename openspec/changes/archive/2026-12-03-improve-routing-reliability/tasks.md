## 1. Routing

- [x] 1.1 Skip the LLM verifier when its score cannot change the stop/escalate decision; verify in `tests/test_verifier_and_combiner.py` and `tests/test_ladder.py`
- [x] 1.2 Keep the best answer so far when the latency cap cancels an attempt's output node; verify in `tests/test_ladder.py`

## 2. Deployment

- [x] 2.1 Mount `models/` into the API container
- [x] 2.2 `scripts/ensure_corpus.py` and the `rag-init` compose service; verify in `tests/test_ensure_corpus.py`

## 3. Measurement

- [x] 3.1 `run_eval --refresh`; verify in `tests/test_run_eval.py`
- [x] 3.2 Clear error when training without train-split labels; verify in `tests/test_learned.py`
- [x] 3.3 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 3.4 Rebuild the stack: router loaded in the API, corpus loaded by `rag-init` on an empty collection (router node in API routes; `rag-init` left the 360 existing chunks alone and ingested 360 into an empty Qdrant; a cheap query skipped the verifier at $0)
- [x] 3.5 NeuroRoute re-run with cached baselines (after the user approves the cost); update the README (`20261203T160211Z`: $0.66 + $0.004 judge; 448 baseline answers replayed; no empty answers, 4 routes answered by the latency-cap fallback)
- [x] 3.6 Run `graphify update .` and confirm the new script with `graphify explain`
