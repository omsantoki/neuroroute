## Context

`POST /route` works end to end (analyzer, policy, DAG runner, self-consistency,
escalation ladder, telemetry). There is no RAG node yet and no verifier node.
Motivation: see proposal.md - Why. Requirements: see the delta specs.

Constraints:
- Real model calls cost money; a full run over ~250 items x 5 systems is roughly
  $10-20, dominated by the tier 3 baselines. Re-runs must be free (cache).
- Tests never call providers or the network.
- Docker can be unavailable; the benchmark must not need the API server or Postgres.

## Goals / Non-Goals

**Goals:**
- One command builds the dataset; one command runs the eval and writes results.
- Baselines differ from NeuroRoute only in routing, not in prompts or adapters.
- Results files are stable inputs for the dashboard and later calibration.

**Non-Goals:**
- Real multimodal items (placeholders only, until the vision/audio nodes exist).
- Qdrant-backed RAG for NeuroRoute (next change). FixedLargeFull uses a small
  in-process retriever over the corpus instead.
- A secure sandbox for code execution (the code runner tool comes later; the
  checker uses a subprocess with a timeout and a scrubbed environment).

## Decisions

**Dataset sources and selection.** GSM8K (`openai/gsm8k`, main/test), MBPP
(`google-research-datasets/mbpp`, sanitized/test) and TriviaQA
(`mandarjoshi/trivia_qa`, rc.nocontext/validation) are fetched as JSON pages from
the Hugging Face datasets-server rows API with httpx, so no `datasets` package
is needed. Raw pages are cached in `data/raw/`. Items are sampled with a fixed
seed. Easy chat, hard reasoning and corpus questions are hand-written in
`benchmark/datasets/handwritten.py`. The built file
`benchmark/datasets/mixed.jsonl` is small and committed so runs are reproducible
without network. Mix: 70 TriviaQA + 30 chat (40%), 60 GSM8K, 45 MBPP, 30 corpus,
10 reasoning, 6 placeholders = 251.
Alternative: the `datasets` package. Rejected: a large dependency for three reads.

**Corpus.** About 20 FastAPI tutorial pages pinned to tag `0.115.0` are
downloaded into `benchmark/corpus/fastapi/` (gitignored, MIT licensed upstream).
Corpus questions were written against that version, with short expected facts.

**MBPP prompt.** The task text plus the first test assert, so the model knows the
required function name; the checker runs all asserts (standard MBPP practice).

**Checkers.** `exact` (normalized equality or alias phrase containment),
`numeric` (final-answer line, else last number; tolerance 1e-6 relative),
`code` (largest fenced block or whole answer; `python -I` subprocess in a temp
dir, 10 s timeout, environment reduced to PATH, so API keys are not inherited)
and `judge` (MODEL_VERIFIER, JSON verdict, cached by hash of question,
reference and answer). Checkers return `CheckResult(correct, detail)`.

**Systems run in-process.** `neuroroute` uses `build_router()` from the API with
an in-memory telemetry store, so it is the exact production wiring. Baselines
share the analyzer's task-type prompt from `policies.yaml`, so output formats
(final-answer line, code blocks) are the same for every system. FixedLargeFull:
retriever (EMBEDDING_MODEL vectors over ~800-character chunks, cosine top-4,
vectors cached in `benchmark/cache/`) -> tier 3 answer -> verifier verdict ->
one tier 3 revision on rejection.

**Cache.** `benchmark/cache/responses.jsonl` stores one line per
(system, config hash, item id); the config hash covers model ids and the policy
file, so changing either invalidates old answers. `--cached` reads only from the
cache and fails on a miss; the default reads the cache and calls the model on a miss.

**Metrics.** Linear-interpolated percentiles (numpy default). Accuracy and costs
exclude skipped items. "Escalated" means more than one tier attempt (baselines
are never escalated). Results JSON: run metadata, per-system and per-category
metrics, and every item record. Markdown summary next to it.

**Plots.** Plotly HTML (already a dependency): cost-per-query (log x) vs accuracy
with the Pareto front, and grouped p50/p95 latency bars. Figure builders return
plotly figures so the dashboard can reuse them.

**Compose ports.** Host port mappings become `${API_PORT:-8000}` etc., so the
stack can start on a machine that already runs Redis or Postgres locally.

## Risks / Trade-offs

- [LLM judge bias or error] -> only used for open answers (chat, reasoning
  explanations, corpus questions without a short fact); verdicts are stored per item for review.
- [TriviaQA aliases miss valid phrasings] -> alias containment plus normalization; slight undercount affects all systems equally.
- [Code checker runs model-written code on the host] -> timeout, temp dir, scrubbed env, isolated interpreter mode; acceptable for a local benchmark, replaced by the sandboxed tool later.
- [Spend] -> response cache, `--limit`, `--systems` and `--categories` flags for pilots.

## Impact / Blast radius

From `graphify query` on escalation ladder, runner, telemetry and api route, and
`graphify explain` on EscalationLadder, build_router, compute_cost. The benchmark
consumes these through their public functions; none of them change.

**Modify:**
- `docker-compose.yml` - overridable host ports.
- `.env.example` - document the port variables.
- `.gitignore` - add `benchmark/corpus/`.

**Read-only dependencies:** `neuroroute/api/main.py` (`build_router`),
`neuroroute/escalation/ladder.py`, `neuroroute/planner/policy.py`,
`neuroroute/analyzer/heuristics.py`, `neuroroute/executor/adapters/*`,
`neuroroute/telemetry/cost.py`, `neuroroute/telemetry/store.py`,
`neuroroute/confidence/basic.py` (`final_number`, `normalize_answer`).

**Create:**
- `benchmark/datasets/__init__.py`, `benchmark/datasets/build.py`, `benchmark/datasets/handwritten.py`, `benchmark/datasets/mixed.jsonl`
- `benchmark/schema.py`, `benchmark/checkers.py`, `benchmark/retrieval.py`, `benchmark/baselines.py`
- `benchmark/systems.py`, `benchmark/metrics.py`, `benchmark/run_eval.py`, `benchmark/plots.py`
- `benchmark/results/` (result JSON, Markdown and HTML plots)
- `tests/test_checkers.py`, `tests/test_metrics.py`, `tests/test_baselines.py`, `tests/test_dataset_build.py`, `tests/test_run_eval.py`
