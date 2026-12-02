## 1. Infrastructure

- [x] 1.1 Make compose host ports overridable, document them in `.env.example`, gitignore `benchmark/corpus/`; verify `docker compose config` renders and `docker compose up -d` serves `/health`

## 2. Dataset

- [x] 2.1 Add `benchmark/schema.py` (BenchItem, ItemResult) and `benchmark/datasets/handwritten.py` (chat, reasoning, corpus questions, placeholders); verify ids are unique in `tests/test_dataset_build.py`
- [x] 2.2 Implement `benchmark/datasets/build.py` (HF rows API with raw cache, seeded sampling, corpus download, JSONL writer); verify with mocked HTTP tests, then run it and check ~250 items across all categories

## 3. Checkers and baselines

- [x] 3.1 Implement `benchmark/checkers.py` (exact/alias, numeric, code, judge with cache); verify every spec scenario in `tests/test_checkers.py`
- [x] 3.2 Implement `benchmark/retrieval.py` and `benchmark/baselines.py` (FixedSmall/Mid/Large/LargeFull) plus `benchmark/systems.py`; verify call counts, costs and the revise-on-reject path with fake adapters in `tests/test_baselines.py`

## 4. Evaluation

- [x] 4.1 Implement `benchmark/metrics.py`; verify accuracy, p50/p95, escalation rate, per-category and skipped handling in `tests/test_metrics.py`
- [x] 4.2 Implement `benchmark/run_eval.py` (CLI, concurrency, response cache, cached mode, JSON + Markdown output); verify error isolation and cache replay with a fake system in `tests/test_run_eval.py`
- [x] 4.3 Implement `benchmark/plots.py` (Pareto scatter, latency bars); verify HTML files are written from a results file

## 5. Run and record

- [x] 5.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 5.2 Run a pilot, then the full benchmark; save results, summary and plots under `benchmark/results/`
- [x] 5.3 Run `graphify update .` and confirm the benchmark modules with `graphify explain`
