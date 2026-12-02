## Why

The router works end to end but there is no evidence that it beats a fixed
pipeline. The project's core claim is a measurable improvement in cost, latency
and accuracy, so we need a repeatable benchmark with fixed baselines now, before
adding more components, to see which changes actually move the numbers.

## What Changes

- A dataset builder that creates a mixed set of about 250 queries as JSONL
  (`id, query, category, expected, checker`): easy chat and factual questions,
  a GSM8K math subset, an MBPP code subset with test cases, about 30 questions
  over a FastAPI documentation corpus, a few hand-written reasoning items, and
  image/audio placeholders that are skipped until multimodal support exists.
  Public data is downloaded from pinned sources; raw downloads stay out of git.
- Answer checkers: exact/alias match, numeric tolerance, code-runs-tests and an
  LLM judge for open answers.
- Fixed baselines: FixedSmall (tier 1 only), FixedMid (tier 2 only, used later
  for per-query tier labels), FixedLarge (tier 3 only) and FixedLargeFull
  (tier 3 with retrieved context and a verifier pass).
- An eval runner that runs NeuroRoute and the baselines with a concurrency limit
  and a response cache, and reports accuracy, average cost per query, p50/p95
  latency and escalation rate, overall and per category, as JSON and Markdown.
- Plots: cost vs accuracy (with the Pareto front) and latency bars.
- Compose host ports become overridable so the stack can run next to other
  local services.

## Capabilities

### New Capabilities
- `benchmark-datasets`: building the mixed benchmark set and its document corpus.
- `answer-checking`: deciding whether an answer is correct for each checker type.
- `baseline-pipelines`: fixed pipelines to compare NeuroRoute against.
- `benchmark-evaluation`: running systems over the dataset, caching, metrics, reports and plots.

### Modified Capabilities
(none)

## Impact

- New `benchmark/` modules and tests; `benchmark/results/` holds committed result
  files; `benchmark/cache/`, `benchmark/corpus/` and `data/raw/` are gitignored.
- Real API spend when the eval runs (not in tests); cached reruns are free.
- `docker-compose.yml` host port mappings use `${*_PORT:-default}`.
