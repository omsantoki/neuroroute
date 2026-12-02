## Why

The first benchmark (benchmark/results/20261202T143133Z) showed two problems:
self-consistency stopped confidently on wrong answers 13% of the time, and the
heuristic rules sent 17% of queries to the flagship tier, which accounted for
73% of the spend, although only about 4% of items needed it. An oracle that
always picks the cheapest correct tier reaches 93.9% accuracy at $0.00082 per
query, better than always-large on both axes. This change adds the components
needed to close that gap: grounding, tools, multimodal input, a verifier with
hard checks and calibrated thresholds, and a learned tier choice.

## What Changes

- RAG: ingest the docs corpus into Qdrant and add a retrieval node whose
  excerpts are given to the model and whose score feeds confidence.
- Tools: SymPy calculator, a sandboxed Python runner (timeout, resource limits,
  network blocked, scrubbed environment) and Tavily web search (skipped without a key).
- Multimodal: images are described by the vision model and audio is transcribed
  with faster-whisper; the text is added to the query, which is analyzed again.
  `POST /route/upload` accepts files.
- Confidence: an LLM verifier score, hard checks (code passes the asserts in the
  query, SymPy re-checks arithmetic in the answer, the answer is grounded in the
  retrieved excerpts) and a weighted combiner whose weights and per-mode
  thresholds are fitted by `confidence/calibrate.py` on the benchmark's train split.
- Learned router: logistic regression on query embeddings plus heuristic
  features, trained on "cheapest tier that was correct" labels from the
  benchmark train split. Heuristics and classifier are combined; an LLM decides
  only when they disagree.
- Policy file gains retrieval, tool, verifier and multimodal settings.
- Benchmark: items get a deterministic train/test split, placeholders become real
  image and audio items, and results are reported for the held-out test split.

## Capabilities

### New Capabilities
- `retrieval`: corpus ingestion and top-k retrieval with scores.
- `tool-execution`: calculator, sandboxed code runner and web search.
- `multimodal-input`: converting images and audio into text before routing.

### Modified Capabilities
- `confidence-scoring`: adds verifier, hard checks and calibrated combination.
- `query-analysis`: adds the learned classifier and LLM fallback.
- `execution-planning`: attempt graphs include retrieval, tool and verifier nodes.
- `route-api`: adds the file upload endpoint.

## Impact

- New: `executor/rag.py`, `executor/tools/`, `executor/vision.py`,
  `executor/audio.py`, `confidence/hard_checks.py`, `confidence/verifier.py`,
  `confidence/calibrate.py`, `analyzer/learned.py`, `planner/calibration.yaml`.
- Modified: types, config, planner, nodes, ladder, API, benchmark modules.
- New dependency: `python-multipart` (form uploads).
- `models/router.pkl` stays gitignored; it is rebuilt with one command.
