## Why

The final benchmark and the Docker demo showed four gaps:

- Five NeuroRoute items came back with no answer. Each first attempt started at tier 2
  and was cancelled by the 30 s latency cap while the verifier was still running, so
  finished samples were thrown away.
- NeuroRoute's median latency is about twice that of one large-model call, mostly
  because the LLM verifier runs after every attempt, even when its score cannot change
  whether the ladder stops or escalates.
- The Docker API never loads the learned router (`models/` is not in the image), so
  the stack people demo is not the configuration that was benchmarked.
- A fresh install has an empty retrieval collection until someone runs the build and
  ingest commands by hand.

Measuring these fixes cheaply also needs a benchmark option that re-answers chosen
systems while the unchanged baselines replay from the response cache.

## What Changes

- The LLM verifier runs only when its score could change the stop or escalate
  decision. The decision itself is unchanged; pointless verifier calls are skipped.
- When the latency cap cancels an attempt's output node, the attempt keeps the best
  answer it already has (the self-consistency check's answer, else a finished sample)
  instead of returning nothing.
- The API container mounts `models/` so it uses the learned router when one is trained.
- A one-shot `rag-init` compose service downloads and ingests the documentation corpus
  when the Qdrant collection is empty; it never blocks the API from starting.
- `benchmark.run_eval --refresh <systems>` ignores cached answers for those systems.
- Training the router from a results file with no train-split labels fails with a
  clear message instead of an sklearn error.

## Capabilities

### New Capabilities

### Modified Capabilities
- `confidence-scoring`: verifier skipped when it cannot change the decision.
- `escalation`: the latency cap keeps the best answer so far.
- `retrieval`: the corpus is loaded automatically on first start.
- `benchmark-evaluation`: selected systems can be re-answered while others replay.
- `runtime-config`: the containerised API uses the trained router model.

## Impact

No API or schema change. Confidence values are reported without the verifier
component when it was skipped. Benchmark results need a NeuroRoute-only re-run
(about $0.60 with cached baselines).
