## Context

See proposal.md - Why for the benchmark findings this change responds to.
Current shape: one attempt graph per tier (samples -> self-consistency check),
heuristic-only tier choice, no context nodes, no verifier. Qdrant runs in compose
but is unused. Requirements: see the delta specs.

Constraints: tests never touch the network, Qdrant or real models; every model
call stays behind adapters; spend per query must stay well under fixed_large.

## Goals / Non-Goals

**Goals:** fewer confident-but-wrong stops, fewer unnecessary tier 3 starts,
grounded documentation answers, multimodal input, all measured on a held-out split.

**Non-Goals:** PDF text extraction (no PDF parser dependency yet; PDFs are
ignored with a note), streaming, semantic cache, a container-grade sandbox.

## Decisions

**Context nodes run once.** Retrieval, calculator and web search are added only
to the first attempt graph; the ladder keeps their results and passes them to
later attempts through the run context, so escalation does not repeat them. The
LLM handler adds context outputs as numbered excerpts in a system message.

**Check pipeline per attempt:** samples -> `t{n}_check` (self-consistency,
hard checks, picks the answer, computes confidence without the verifier) ->
optional `t{n}_verify` (verifier model scores the chosen answer and recomputes
the combined confidence). The verifier is enabled per tier in the policy.
Alternative: always verify. Rejected because a gpt-5-mini verifier costs about
four times a tier 1 attempt; calibration decides where it pays off.

**Combiner = weighted average over available components** (agreement or
prior, format, verifier, retrieval score, hard checks as 1/0), with a cap when
any hard check fails. Missing components drop out of both numerator and
denominator, so a graph without a verifier still yields a sensible score.
Alternative: logistic combiner. Rejected because it handles missing components
poorly and needs more data than the train split has.

**Calibration.** `confidence/calibrate.py collect` runs tier 1 and tier 2
attempts (forced, no early stop) for train-split items and stores the
components and the attempt's correctness. `fit` grid-searches the weights for
the best ranking (AUC) and picks per-mode thresholds as the lowest threshold
whose precision on the stopped attempts reaches the mode target (cheap 0.85,
balanced 0.92, best 0.97). Results go to `planner/calibration.yaml`, which
`load_policy` overlays.

**Hard checks.** Code: asserts are taken from the query and run with the
chosen code in the sandbox; without asserts only a syntax check runs (generated
code is never executed without a test). Math: lines of the form
`<expr> = <number>` are re-evaluated with SymPy; any mismatch fails; when the
calculator produced a value, the final number must match it. Grounding: at
least 60% of the answer's first-sentence content words must appear in the
retrieved excerpts.

**Sandbox.** `python -I` in a temp dir, scrubbed environment, RLIMIT_CPU and
RLIMIT_AS via `preexec_fn`, and a prelude that replaces `socket.socket` and
`socket.create_connection` with functions that raise. Best effort, documented
as such; a container sandbox is out of scope.

**RAG.** `executor/rag.py` owns chunking (moved from the benchmark retriever,
which now imports it), ingestion (recreate collection, deterministic point ids
from chunk hashes) and an async Qdrant retriever. New settings:
`QDRANT_COLLECTION`, `RAG_TOP_K`. Retrieval timeouts are short (3 s).

**Multimodal.** The ladder converts attachments before analysis: images go to
`MODEL_VISION` as data URLs with the user's question ("describe what is needed
to answer"), audio goes to faster-whisper (`WHISPER_MODEL`, default `base`,
int8, loaded lazily in a worker thread). Conversion nodes are a separate small
graph whose results appear first in the route path. `POST /route/upload` uses
FastAPI forms (adds `python-multipart`), with `MAX_UPLOAD_MB` (default 10).

**Learned router.** Features: query embedding (EMBEDDING_MODEL) concatenated
with scaled heuristic features (difficulty, log word count, digits, code blocks,
keyword hit counts, task-type one-hot). Labels: cheapest correct tier from the
fixed baselines in a results file; items no tier solved are labelled 3. Model:
`LogisticRegression(class_weight="balanced")`, saved with metadata to
`models/router.pkl` (gitignored; rebuilt by `python -m neuroroute.analyzer.learned train`).
At runtime: heuristic tier = first matching policy rule; learned tier = argmax.
Same tier -> use it. Different -> a tier 1 model call with a short rubric picks
1, 2 or 3 (falls back to the heuristic tier on failure). The chosen tier is
stored in `QueryProfile.suggested_tier` and `select_route` uses it as the base
tier before the mode offset.

**Benchmark split.** `split` is assigned per item from a hash of its id (60%
train, 40% test). The router and calibration use train only; reports show test
and all. Placeholders become real items: three images drawn with Pillow and three
audio clips made with macOS `say` (skipped with a warning elsewhere), stored in
`benchmark/media/`.

## Risks / Trade-offs

- [Small, imbalanced training set (~140 items, mostly tier 1)] -> balanced class
  weights, LLM fallback on disagreement, and test-split reporting only.
- [Verifier cost] -> enabled per tier by calibration results, not globally.
- [Sandbox is not a security boundary] -> asserts-only execution; documented.
- [faster-whisper downloads model weights on first use] -> lazy load, tiny/base sizes, setting to change it.

## Impact / Blast radius

From `graphify query` on planner policy, runner/handlers, adapters, confidence and
analyzer, and `graphify explain` on select_route, build_attempt_graph,
LLMNodeHandler, SelfConsistencyHandler, EscalationLadder, analyze, QueryProfile.

**Modify:**
- `neuroroute/types.py` - `QueryProfile.suggested_tier`, `Attachment` type, attempt notes.
- `neuroroute/config.py` - QDRANT_COLLECTION, RAG_TOP_K, WHISPER_MODEL, MAX_UPLOAD_MB, ROUTER_MODEL_PATH.
- `neuroroute/planner/policy.py`, `neuroroute/planner/policies.yaml`, `neuroroute/planner/graph_builder.py` - context/verifier nodes, calibration overlay, suggested tier.
- `neuroroute/executor/nodes.py` - context injection, check/verify handlers, rag/tool/vision/audio handlers.
- `neuroroute/confidence/basic.py` - combiner over optional components.
- `neuroroute/escalation/ladder.py` - attachments, context reuse, learned tier hook.
- `neuroroute/api/main.py` - upload endpoint, wiring of new handlers.
- `pyproject.toml`, `uv.lock` - python-multipart.
- `neuroroute/executor/adapters/openai_adapter.py` - added during implementation: an exhausted quota (`insufficient_quota`, HTTP 429) must not be retried as a rate limit.
- `tests/test_adapters.py` - test for the quota mapping.
- `neuroroute/analyzer/heuristics.py`, `tests/test_analyzer.py` - added during implementation: "the FastAPI documentation" was not detected as a retrieval request, so documentation questions never reached the retrieval node.
- `.env.example`, `tests/conftest.py` - new settings.
- `benchmark/retrieval.py`, `benchmark/checkers.py`, `benchmark/baselines.py`, `benchmark/systems.py`, `benchmark/run_eval.py`, `benchmark/schema.py`, `benchmark/metrics.py`, `benchmark/datasets/build.py`, `benchmark/datasets/handwritten.py`, `benchmark/datasets/mixed.jsonl` - shared chunker/sandbox, media items, split, attempt details.
- `tests/fakes.py`, `tests/test_policy.py`, `tests/test_ladder.py`, `tests/test_confidence.py`, `tests/test_route_api.py` - updated for new graph shapes.

**Create:**
- `neuroroute/executor/rag.py`, `neuroroute/executor/tools/{__init__,calculator,code_runner,web_search}.py`, `neuroroute/executor/vision.py`, `neuroroute/executor/audio.py`
- `neuroroute/confidence/hard_checks.py`, `neuroroute/confidence/verifier.py`, `neuroroute/confidence/calibrate.py`
- `neuroroute/analyzer/learned.py`, `neuroroute/planner/calibration.yaml`
- `benchmark/datasets/media.py`, `benchmark/media/*`, `benchmark/results/<new run>`
- tests for every new module
