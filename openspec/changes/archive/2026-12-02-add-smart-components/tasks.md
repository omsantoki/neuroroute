## 1. Retrieval

- [x] 1.1 Add RAG settings, move chunking into `executor/rag.py`, add Qdrant ingest (recreate collection, hashed ids) and async retriever; verify with a fake Qdrant client in `tests/test_rag.py`
- [x] 1.2 Add context nodes to the graph builder and policy, context injection in the LLM handler, and context reuse across attempts in the ladder; verify graph shape and ladder tests
- [x] 1.3 Ingest the corpus into the compose Qdrant and route one documentation question; verify the path contains the retrieval node

## 2. Tools and multimodal

- [x] 2.1 Implement calculator (SymPy), sandboxed code runner and Tavily web search; verify percentage/equation, network block, timeout and no-key tests
- [x] 2.2 Implement vision and audio conversion, ladder attachment handling and `POST /route/upload`; verify with fake adapters/transcriber and API tests (200, 413)
- [x] 2.3 Generate real image/audio benchmark items and the train/test split; verify dataset tests

## 3. Confidence and learned router

- [x] 3.1 Implement hard checks and the verifier, and the combiner over optional components; verify spec scenarios in `tests/test_hard_checks.py` and `tests/test_confidence.py`
- [x] 3.2 Implement `confidence/calibrate.py` (collect, fit, write overlay) and the overlay in `load_policy`; verify fitting on synthetic data
- [x] 3.3 Implement `analyzer/learned.py` (features, train, predict, LLM fallback) and the ladder hook; verify agreement/disagreement/no-model tests
- [x] 3.4 Train the router and calibrate on the train split; record the outputs

## 4. Verify and record

- [x] 4.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 4.2 Re-run the benchmark and save results with test-split metrics
- [x] 4.3 Run `graphify update .` and confirm new modules with `graphify explain`
