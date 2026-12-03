## Context

An attempt graph is `[context] -> samples -> t<k>_check -> t<k>_verify` and the verify
node's output is the attempt's answer. `combine_components` (`confidence/basic.py`)
is a weighted average, so the verifier's score moves confidence monotonically between
two bounds. The ladder stops when confidence reaches the mode threshold (calibrated:
cheap 0.2165, balanced 0.8889, best 0.99). `DagRunner.run` cancels every node still
running at the attempt deadline and reports it with `deadline exceeded`.

Calibration data (`benchmark/cache/calibration_rows.jsonl`, 268 attempts): when the
two samples agree and no hard check fails (187 rows), the verifier scored below 0.5 in
5 rows (4 of them wrong). With the cheap threshold even a verifier score of 0 leaves
such attempts above it, so in cheap mode the verifier never changes the outcome.

The learned router (`models/router.pkl`) was trained on 134 items, 124 labelled tier 1;
its held-out accuracy (0.910) equals always choosing tier 1. The latest benchmark
results cover only the held-out split, so retraining on them adds no training data.

## Goals / Non-Goals

**Goals:** fewer empty answers under the latency cap; lower latency and cost without
changing any stop/escalate decision; the Docker stack matches the benchmarked
configuration; retrieval works after a fresh `docker compose up`; a cheap way to
re-measure NeuroRoute.

**Non-Goals:** new router labels or a different classifier (needs more labelled data,
which the feedback loop collects); raising the latency cap; changing thresholds.

## Decisions

**Verifier only when decisive.** The ladder puts the mode threshold into the run
context (`metadata["threshold"]`). Before calling the model, `LLMVerifierHandler`
computes the attempt's confidence with a verifier score of 0 and of 1. If both are at
or above the threshold, or both below it, the verifier cannot change the decision: the
node returns the check's answer and confidence (which lies between the two bounds, so
on the same side of the threshold) with `verifier_skipped` in its data and no cost.
Without a threshold in the context (calibration, direct use) the verifier always runs,
so calibration data keeps its verifier scores. Alternative: skip the verifier for easy
or agreeing answers. Rejected: in balanced and best mode that would stop on answers the
verifier would have sent up a tier (4 of 187 agreeing attempts were caught that way).

**Latency cap keeps the best answer so far.** When an attempt's output node failed
with `deadline exceeded`, `_summarize` falls back to the check node's answer and
confidence (if the verify node was the one cut off), else to the first finished
sample with confidence 0 (it was never scored). The route notes which node supplied
the answer. The ladder then stops with `budget_latency` as before, now with an answer.
Other failures (all samples errored) are unchanged.

**Learned router in Docker.** The `api` service mounts `./models:/app/models:ro`. With
no trained model the folder is empty and routing uses the policy rules, as now.

**Corpus on first start.** `scripts/ensure_corpus.py` checks the Qdrant collection; if
it is missing or empty it downloads the pinned FastAPI pages (if not on disk) and
ingests them (about $0.002 of embeddings). Any failure (no network, no key, Qdrant
down) is printed and the script still exits 0. Compose runs it as a one-shot
`rag-init` service; `api` waits for it with `service_completed_successfully`, so a
failed download never stops the API.

**Benchmark refresh.** `run_eval --refresh a,b` makes systems `a` and `b` ignore
cached answers (new answers are still written to the cache). The cache key holds the
system config, not the code, so after a code change the changed systems must be
refreshed while unchanged baselines replay for free.

**Router retraining.** `train()` raises a clear `ValueError` when the results file
has no labels for train-split items, naming the fix (a results file that includes the
train split). No retraining is done in this change: it would reproduce the same model.

## Risks / Trade-offs

- A skipped verifier means the reported confidence lacks the verifier component. →
  Recorded as `verifier_skipped` on the node; decisions are identical by construction.
- A fallback sample answer is unscored. → Confidence 0 and a note; it is still better
  than an empty answer, and the ladder stops on the latency budget as before.
- `rag-init` needs internet access on first start. → Failure is non-fatal and logged;
  the README keeps the manual commands.

## Impact / Blast radius

From `graphify explain` on `LLMVerifierHandler` (used by `build_router`, tests),
`DagRunner` (used by the ladder, calibration and multimodal conversion; only the ladder
gets a threshold), `ResponseCache` / `main_async` (benchmark) and `train` (learned
router CLI and `scripts/retrain_router.py`).

Create:
- `scripts/ensure_corpus.py`: download and ingest the corpus when the collection is empty
- `tests/test_ensure_corpus.py`

Modify:
- `neuroroute/confidence/verifier.py`: skip when not decisive
- `neuroroute/escalation/ladder.py`: threshold in the run context; latency-cap fallback
- `neuroroute/analyzer/learned.py`: clear error without train labels
- `benchmark/run_eval.py`: `--refresh`
- `docker-compose.yml`: `models` mount, `rag-init` service
- `README.md`: notes and results after the re-run
- `tests/test_verifier_and_combiner.py`, `tests/test_ladder.py`, `tests/test_learned.py`,
  `tests/test_run_eval.py`: cover the changes above
- `benchmark/results/`: NeuroRoute re-run
