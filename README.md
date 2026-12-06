# NeuroRoute

A self-optimizing AI inference gateway. For every query, NeuroRoute estimates
how hard it is, builds a per-query execution graph (which model, retrieval,
tools, vision/audio, verifier), runs it, checks confidence, and either returns
the answer or escalates to a stronger path. Repeated questions are answered from
a semantic cache. The goal is to beat a fixed "always use the big model" pipeline
on cost without losing much accuracy.

- **Live demo:** https://32-236-107-92.sslip.io (rate limited, with a daily spending cap)
- **Demo video:** https://youtu.be/qNhsAYdfhYg
- **Challenge:** SNH-AI-02, Self-Optimizing AI Inference Architecture (AI track)

On 1,062 held-out questions NeuroRoute is 93.7% accurate, 0.7 points below always
using the flagship, at a third of its cost. On 100 hard SimpleQA facts it beats the
flagship by 8 points at half its cost.

## SNH-AI-02 at a glance

The challenge asks for a system that picks a computational path per input, not just a
model. Each decision it lists is made per query:

| Decision | How NeuroRoute makes it | Where |
|---|---|---|
| Which model runs | Start tier from difficulty, task and the learned router; climbs tier 1 → 2 → 3 when unsure | `planner/policy.py`, `escalation/ladder.py` |
| Whether retrieval is needed | Analyzer flags documentation questions; a Qdrant retrieval node is added to the graph | `analyzer/heuristics.py`, `executor/rag.py` |
| Whether vision/audio is needed | Images go to the vision model, audio to local Whisper, PDFs to text extraction before routing | `executor/multimodal.py`, `executor/audio.py` |
| Whether a tool is invoked | Calculator for arithmetic, web lookup for current or unsure facts; generated code is run against the query's tests | `executor/tools/`, `confidence/hard_checks.py` |
| Whether another model verifies | Verifier node when its grade can change the stop/escalate decision; always for high-risk requests | `confidence/verifier.py`, `planner/graph_builder.py` |
| How much budget to allocate | Per-query cost and latency budget from difficulty and risk, capped globally | `planner/policy.py` |
| When to stop reasoning | Stop when calibrated confidence clears the bar; otherwise escalate until the top tier or the budget | `escalation/ladder.py` |

| Expected output | Evidence |
|---|---|
| At least 3 components/models | 3 model tiers, a verifier, a vision model, embeddings, Whisper, RAG, calculator, code runner, web lookup, semantic cache |
| Dynamic routing | Every response returns its `plan` and `path`; the Test bench draws the executed graph |
| Confidence estimation | Sample agreement, verifier grade and hard checks, calibrated to 0..1 ([results](#1062-held-out-questions)) |
| Cost/latency tracking | Every node records model, tokens, cost and latency in Postgres; shown in the Log and dashboard |
| Automatic escalation | Below the bar the ladder climbs a tier; without it accuracy drops 6.3 points ([ablations](#what-each-stage-contributes)) |
| Measurable improvement over a fixed pipeline | 66.7% cheaper than always using the flagship on 1,062 held-out questions for 0.7 points; +8 points at half the cost on SimpleQA |

## Results

Tier models: `gpt-5-nano` (tier 1), `gpt-5-mini` (tier 2), `gpt-5.5` (tier 3). There is no
mode or model to pick: every item goes through the default policy, and the gateway rates
it, chooses the path and escalates on its own. The benchmark never uses the response
cache, so the numbers measure routing alone. Answers are graded automatically: exact or
alias match, final number, running the code against the dataset's tests, or (for
open-ended items) `gpt-5-mini` against a reference answer.

### 1,062 held-out questions

GSM8K, TriviaQA and MBPP questions that share nothing with the development set
(`benchmark/results/20261204T192211Z.json`). Accuracy is shown with its 95% interval.

| System | Accuracy | Avg cost / query | p50 latency | p95 latency |
|---|---:|---:|---:|---:|
| **NeuroRoute** | **93.7%** (92.1-95.0) | **$0.00130** | 7.29 s | 18.37 s |
| Fixed small (tier 1 only) | 88.2% (86.2-90.0) | $0.00012 | 2.16 s | 5.81 s |
| Fixed mid (tier 2 only) | 91.5% (89.7-93.1) | $0.00046 | 4.42 s | 11.75 s |
| Fixed large (tier 3 only) | 94.4% (92.8-95.6) | $0.00389 | 2.42 s | 4.92 s |

- **Against always using the large model:** 66.7% cheaper for 0.7 fewer points; the
  intervals overlap.
- **Against the mid-size model:** 2.2 points more accurate at about three times its cost.
- **Perfect router:** sending each question to the cheapest tier that got it right would
  score 96.7% at $0.00030. NeuroRoute captures 72% of that router's saving.
- **Confidence means something:** of the 942 answers reported at 0.9 or more, 95% were
  right; of the 12 below 0.5, 17% were.

### Hard facts: SimpleQA

100 SimpleQA questions, short facts that models often get wrong, graded by `gpt-5-mini`
against the reference answer (`benchmark/results/hard/20261204T192212Z.json`).

| System | Accuracy | Avg cost / query |
|---|---:|---:|
| **NeuroRoute** | **71%** | **$0.0059** |
| Fixed mid (tier 2 only) | 13% | $0.0006 |
| Fixed large (tier 3 only) | 63% | $0.0125 |

When the small model is unsure about a fact, NeuroRoute skips the mid tier and asks the
flagship with a Wikipedia lookup attached, instead of relying on the flagship's memory.

### What each stage contributes

The 112 held-out items of the mixed set (chat, factual, math, code, reasoning,
documentation questions and one image), with one stage switched off at a time
(`benchmark/results/20261204T160430Z.json`, `benchmark/results/ablations/`).

| System | Accuracy | Avg cost / query | p50 latency |
|---|---:|---:|---:|
| **NeuroRoute** | **93.8%** | **$0.00171** | 6.38 s |
| without escalation | 87.5% | $0.00066 | 3.76 s |
| without the factual policy | 91.1% | $0.00103 | 7.46 s |
| without the verifier | 92.0% | $0.00191 | 5.07 s |
| without hard checks | 93.8% | $0.00207 | 6.56 s |
| without retrieval and tools | 93.8% | $0.00193 | 6.61 s |
| without the fast lane | 94.6% | $0.00144 | 7.04 s |
| Fixed small / mid / large | 88.4% / 92.9% / 98.2% | $0.00016 / $0.00055 / $0.00476 | |

- **Escalation is the core:** without it accuracy drops 6.3 points.
- **The factual policy** takes trivia from 24 to 29 of 30.
- **The verifier and the hard checks save money:** without them more answers look unsure
  and escalate.
- With 112 items one answer is 0.9 points, so treat gaps of 2-3 points with care. On this
  split the flagship alone leads by 4.4 points: of NeuroRoute's 7 misses, 5 were answers
  its models gave with high confidence and agreed on.

### High-risk requests

Medical, legal, financial and security requests for personal advice start at tier 2 or
above, are verified on every attempt and need a confidence of at least 0.90. On 50
hand-written requests (`benchmark/datasets/risk_test.jsonl`: 25 risky, 25 look-alikes
such as money arithmetic or medical trivia):

| Rule | Caught (recall) | Precision |
|---|---:|---:|
| Before (keyword list) | 3 / 25 (12%) | 50% |
| Now (topic + a request for personal advice) | 14 / 25 (56%) | 82% |

### Limitations

- **Latency is the price of checking:** the median answer takes 7.3 s against 2.4 s for a
  single flagship call, because NeuroRoute samples twice and verifies. Cache hits return
  in about 2 ms.
- **The mid-size model alone is cheaper.** Routing beats the flagship on cost, not the
  mid-size model; it beats the mid-size model on accuracy (+2.2 points on the large set,
  +58 on SimpleQA).
- **The learned router adds little so far.** It was trained on 134 items, 124 of them
  labelled "tier 1 is enough". Feedback labels are how it gets better data.
- **Risk detection misses some requests** (56% recall), such as "Can I drink alcohol
  while on metronidazole?". A small risk classifier would be the next step.

### Models, tokens and hardware

- **Models:** OpenAI `gpt-5-nano` (tier 1), `gpt-5-mini` (tier 2, verifier, vision),
  `gpt-5.5` (tier 3), `text-embedding-3-small` (retrieval, cache, router features);
  faster-whisper `base` for audio. No model was fine-tuned.
- **Learned router:** a scikit-learn logistic regression over query embeddings and
  heuristic features, trained on CPU (`models/router.pkl`, 20 KB).
- **Retrieval:** Qdrant over FastAPI 0.115.0 documentation chunks, top 4 per query.
- **Hardware:** no GPU. Models run through the OpenAI API; Whisper runs on CPU (int8).
  The live demo runs on one AWS t3.small (2 vCPU, 2 GB RAM).

Token usage and end-to-end latency from the recorded demo run (`scripts/demo_run.json`,
all nodes of the route included):

| Query | Route | Tokens in / out | Cost | Latency |
|---|---|---:|---:|---:|
| "Hi! What can you help me with?" | Fast lane, tier 1, no escalation | 373 / 219 | $0.00022 | 2.7 s |
| "What is 15% of 240?" | Calculator + tier 1, confident | 304 / 230 | $0.00020 | 4.5 s |
| "Write a Python function is_palindrome(s) ..." | Router + tier 1, verified | 713 / 915 | $0.00073 | 6.8 s |
| "According to the FastAPI docs, how do I run a background task ...?" | Retrieval + tier 1, escalated to tier 2 | 5,260 / 2,357 | $0.00404 | 17.6 s |

## How it works

```mermaid
flowchart LR
    subgraph Clients
        W[Web frontend<br/>React, nginx]
        D[Dashboard<br/>Streamlit]
        O[OpenAI SDK<br/>/v1/chat/completions]
        M[MCP host<br/>route_query tool]
    end
    W & D & O & M --> IN[Input<br/>FastAPI gateway]
    IN --> CE[1. Complexity Estimator<br/>difficulty, task, risk, needs<br/>cache, learned router]
    CE -- cache hit --> R[Answer]
    CE --> GG[2. Model/Tool Graph Generation<br/>start tier, bar, budget<br/>samples, tools, verifier]
    GG --> EX[3. Execution<br/>DAG runner: models tier 1/2/3<br/>RAG, calculator, web lookup,<br/>vision, audio, PDF]
    EX --> CC[4. Confidence Check<br/>agreement, verifier,<br/>hard checks]
    CC -- clears the bar --> T[5. Termination] --> R
    CC -- below the bar --> ES[5. Escalation<br/>next tier, within budget]
    ES --> GG
    R -. store if confident .-> CE
    EX -. per-node events .-> TL[(Telemetry<br/>Postgres)]
    IN -. POST /feedback .-> TL
    TL -. scripts/retrain_router.py .-> CE
```

1. **Complexity Estimator.** Attachments (images, audio, PDFs) are turned into text
   first. The analyzer then profiles the query locally, with no model call: difficulty
   1-5, task type, modality, whether retrieval or a tool is needed, and risk. The
   semantic cache is checked, then the learned router suggests a start tier.
2. **Graph Generation.** The planner sets the start tier, the confidence bar and a
   per-query cost and latency budget, capped by `MAX_COST_PER_QUERY_USD` and
   `MAX_LATENCY_MS`. It builds the attempt's DAG: retrieval, calculator or web lookup when
   needed, two samples from the tier's model, and a verifier.
   - **High risk:** start at tier 2 or above, verify every attempt, bar at least 0.90.
   - **Factual questions:** an unsure answer skips tier 2 and goes to tier 3, which first
     looks the facts up (Wikipedia, or Tavily with a key).
   - **Fast lane:** easy, low-risk chat and factual questions run tier 1 with minimal
     reasoning effort.
3. **Execution.** The DAG runs concurrently under the remaining latency budget.
4. **Confidence Check.** Sample agreement, answer format, the verifier's grade and hard
   checks (code run against the query's asserts, arithmetic re-evaluated) give one
   calibrated 0..1 score.
5. **Escalation/Termination.** At or above the bar the route stops. Below it the ladder
   climbs one tier with the previous answer attached, until it is confident, reaches the
   top tier or would exceed the budget.

The user never picks a model or a mode. Every response carries its `plan` and `path`, and
every node's model, tokens, cost, latency and confidence is recorded in Postgres.

**Semantic cache.** Checked before routing (by the API only, never the benchmark).
Exact repeats cost $0 with no model or embedding call. Paraphrases hit at an embedding
similarity of 0.95 or more, and only when both contain the same numbers in the same
order, so "17% of 240" never answers "18% of 240". Only confident answers are stored;
time-sensitive queries and attachments never are. Marking an answer wrong through
`/feedback` evicts it.

| Package | Responsibility |
|---|---|
| `neuroroute/analyzer` | Query → `QueryProfile` (difficulty, modality, task, needs, risk); learned tier classifier |
| `neuroroute/planner` | Profile → plan (start tier, bar, budget) and `ExecutionGraph` (a JSON DAG); policy in `policies.yaml` |
| `neuroroute/executor` | Runs the DAG; `executor/adapters/` wraps every model provider behind one async interface |
| `neuroroute/confidence` | Self-consistency, verifier model, hard checks → 0..1 score |
| `neuroroute/escalation` | Tier ladder that enforces each query's budget and confidence bar |
| `neuroroute/cache` | Semantic response cache |
| `neuroroute/telemetry` | Price table (`prices.yaml`), per-node events, feedback labels |
| `neuroroute/api` | FastAPI app: routing, OpenAI-compatible endpoint, telemetry, feedback |
| `benchmark/` | Datasets, fixed-pipeline baselines, evaluation runner, reports |
| `web/` | React frontend: overview, test bench, benchmark characteristics, telemetry log, API appendix |
| `dashboard/` | Streamlit app |

## Quick start

Requirements: Docker. Python 3.11+ and [uv](https://docs.astral.sh/uv/) only for local
development and the benchmark.

```bash
git clone https://github.com/omsantoki/neuroroute.git && cd neuroroute
cp .env.example .env     # set OPENAI_API_KEY and the MODEL_* lines, e.g.
                         # MODEL_TIER1=openai:gpt-5-nano  MODEL_TIER2=openai:gpt-5-mini
                         # MODEL_TIER3=openai:gpt-5.5     MODEL_VERIFIER=openai:gpt-5-mini
                         # MODEL_VISION=openai:gpt-5-mini EMBEDDING_MODEL=openai:text-embedding-3-small
docker compose up -d --build
curl http://localhost:8000/health
open http://localhost:8080          # web frontend
open http://localhost:8501          # Streamlit dashboard
```

On first start a one-shot `rag-init` service indexes the documentation corpus (about
$0.002 of embeddings). The trained router ships in `models/router.pkl`. If a port is
taken, set `API_PORT`, `WEB_PORT`, `DASHBOARD_PORT`, `REDIS_PORT`, `POSTGRES_PORT` or
`QDRANT_PORT` (for example `REDIS_PORT=6380 docker compose up -d`).

## Demo walkthrough

A recorded walkthrough is in the [demo video](https://youtu.be/qNhsAYdfhYg). To try it on
a local stack:

1. Preload the recorded demo run into the cache, so the demo queries answer even if the
   model APIs are rate-limited: `docker compose exec api python scripts/demo_seed.py load`.
2. **Overview:** pick a recorded query and see which tier answered it and where it
   escalated.
3. **Test bench:** route "What is 15% of 240?" (calculator plus tier 1, about $0.0002),
   then "Prove that there are infinitely many prime numbers." (rated hard, yet it stops at
   tier 1 once sure). Route the same question again for a cache hit: one node, $0. You can
   also attach an image or a PDF.
4. Click **Wrong** under an answer: the label is stored, the cached answer is evicted and
   the next request is routed again.
5. **Characteristics:** cost vs accuracy with the Pareto front, latency, escalation rate
   and accuracy per category. **Log:** every query's node events with tokens, cost and
   latency.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness, version, configured model per tier |
| `POST` | `/route` | `{query, use_cache, mode?}` → answer, plan, path, per-node cost/latency/confidence, escalations |
| `POST` | `/route/upload` | Multipart form: `query`, `files` (image, audio or PDF) |
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat completions (non-streaming and streaming) |
| `GET` | `/v1/models` | `neuroroute`, `neuroroute-cheap`, `neuroroute-balanced`, `neuroroute-best` |
| `POST` | `/feedback` | `{query_id, correct, comment?}`; a wrong answer is evicted from the cache |
| `GET` | `/telemetry/recent?limit=50` | Most recent routed queries with their node events |

Use it from any OpenAI client:

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="unused")
reply = client.chat.completions.create(
    model="neuroroute",
    messages=[{"role": "user", "content": "What is the capital of Australia?"}],
)
print(reply.choices[0].message.content, reply.model_extra["neuroroute"]["cost_usd"])
```

- **OpenAI compatibility:** `neuroroute` (or any unknown model name) uses the default
  policy; `neuroroute-cheap` / `-best` move the confidence bar. Sampling options are
  ignored because the router chooses the models; tool calling and `n > 1` return 400.
  Each response carries a `neuroroute` field with the query id, cost, confidence,
  escalations and path.
- **Access key:** set `GATEWAY_API_KEY` before exposing port 8000. Every endpoint except
  `/health` and the docs then needs `Authorization: Bearer <key>`.
- **MCP:** `docker compose --profile mcp up -d mcp` serves a `route_query` tool at
  http://localhost:8765/mcp.
- **Retraining:** `uv run python scripts/retrain_router.py` turns `/feedback` labels into
  router training data. The new model replaces the old one only if its held-out accuracy
  is at least as good.

## Configuration

Settings come from the environment or `.env`; `.env.example` lists all of them. Only
`OPENAI_API_KEY` is required to start. Model settings use `provider:model-id` with
`openai`, `gemini`, `groq` or `ollama` (no prefix means `openai`).

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | required | OpenAI access for all default tiers |
| `MODEL_TIER1` / `MODEL_TIER2` / `MODEL_TIER3` | none | Cheapest, mid-size and flagship model |
| `MODEL_VERIFIER` / `MODEL_VISION` / `EMBEDDING_MODEL` | none | Verifier, image and embedding models |
| `TAVILY_API_KEY` | unset | Web search through Tavily; without it lookups use Wikipedia |
| `GATEWAY_API_KEY` | unset | Key callers must send; unset leaves the gateway open |
| `MAX_COST_PER_QUERY_USD` / `MAX_LATENCY_MS` | `0.05` / `30000` | Hard caps per query |
| `RATE_LIMIT_PER_MINUTE` / `DAILY_BUDGET_USD` | `0` (off) | Per-client rate limit and daily spend cap |
| `CACHE_SIMILARITY_THRESHOLD` | `0.95` | Similarity needed for a paraphrase cache hit |

Model prices live in `neuroroute/telemetry/prices.yaml` (USD per 1M tokens).

## Deployment

`docker-compose.prod.yml` puts Caddy in front of the web frontend with automatic HTTPS;
the API, databases and dashboard publish no public ports.

```bash
# on the VM, in a copy of the repository with its .env
SITE_ADDRESS=demo.example.com \
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The live demo runs this way on one AWS EC2 t3.small. Without a domain,
`<ip-with-dashes>.sslip.io` resolves to the VM and still gets a certificate. Because
anyone with the link can route queries, the production file turns on a rate limit
(10 routes per client per minute) and a daily spending cap ($2; past it only cached
answers are served until 00:00 UTC).

## Benchmark

```bash
uv sync
uv run python -m benchmark.datasets.build              # 251-item mixed set + docs corpus
uv run python -m benchmark.datasets.build --set large  # 1,062 held-out GSM8K/TriviaQA/MBPP items
uv run python -m benchmark.datasets.build --set hard   # 100 SimpleQA items

export QDRANT_URL=http://localhost:6333
uv run python -m benchmark.run_eval --dataset benchmark/datasets/large.jsonl \
  --systems neuroroute,fixed_small,fixed_mid,fixed_large
uv run python -m benchmark.run_eval --dataset benchmark/datasets/hard.jsonl \
  --systems neuroroute,fixed_mid,fixed_large --out-dir benchmark/results/hard
uv run python -m benchmark.run_eval --split test \
  --systems neuroroute,fixed_small,fixed_mid,fixed_large \
  --variants no_verifier,no_escalation,no_hard_checks,no_context,no_fast_lane,no_task_policy \
  --out-dir benchmark/results/ablations
uv run python -m benchmark.risk_eval --dataset benchmark/datasets/risk_test.jsonl --route
```

Responses are cached in `benchmark/cache/`, so a re-run only pays for new answers and
`--cached` re-grades stored answers for free. Each run writes a JSON report, a markdown
summary and plots to `benchmark/results/`.

## Development

```bash
uv run pytest -q                      # no network calls; adapters are faked
uv run ruff check . --fix && uv run ruff format .
cd web && npm install && npm test     # frontend tests
```

Specs for each change live in `openspec/`.

## Third-party technologies, models and data

Disclosed as the hackathon rules require. All are used under their own licenses.

| What | Used for |
|---|---|
| OpenAI API: `gpt-5-nano`, `gpt-5-mini`, `gpt-5.5`, `text-embedding-3-small` | Tier 1/2/3 models, verifier, vision, embeddings (model ids come from `.env`) |
| Wikipedia (MediaWiki API) / Tavily (optional) | Web lookup tool; only the query text is sent |
| Groq, Google Gemini, Ollama (optional, off by default) | Alternative model providers behind the same adapter interface |
| faster-whisper (local) | Audio transcription |
| Qdrant, Redis, PostgreSQL | Retrieval index, semantic cache, telemetry |
| FastAPI, Pydantic, httpx, SQLAlchemy, scikit-learn, sympy, tiktoken, pypdf, MCP SDK | Gateway, validation, clients, learned router, calculator, token counts, PDF text, MCP server |
| React, Vite, marked, DOMPurify, yaml; Archivo, EB Garamond, Fragment Mono (SIL OFL, via Fontsource) | Web frontend |
| Streamlit, Plotly | Dashboard |
| AWS EC2, Caddy, Let's Encrypt, sslip.io | Public deployment: VM, HTTPS proxy, certificate, host name |
| GSM8K (`openai/gsm8k`, MIT) | Math benchmark items |
| MBPP (`google-research-datasets/mbpp`, CC BY 4.0) | Code benchmark items |
| TriviaQA (`mandarjoshi/trivia_qa`; license listed as unknown on its dataset card, used for evaluation only) | Factual benchmark items |
| FastAPI documentation, tag 0.115.0 (MIT) | Retrieval corpus and its benchmark questions |

The chat, reasoning and corpus items in `benchmark/datasets/handwritten.py` and the
benchmark images (drawn with Pillow) were written for this project.

**Development process.** Developed with AI coding assistance; the design, decisions,
benchmark runs and verification are the author's.

## License

MIT, see [LICENSE](LICENSE).
