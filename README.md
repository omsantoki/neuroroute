# NeuroRoute

A self-optimizing AI inference gateway. For every query, NeuroRoute estimates
how hard it is, builds a per-query execution graph (which model, retrieval,
tools, vision/audio, verifier), runs it, checks confidence, and either returns
the answer or escalates to a stronger path. Repeated questions are answered from
a semantic cache. The goal is to beat a fixed "always use the big model" pipeline
on cost without losing much accuracy.

**Live demo:** https://32-236-107-92.sslip.io (rate limited, with a daily spending
cap; see [Deployment](#deployment)).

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

And the expected output:

| Expected output | Evidence |
|---|---|
| At least 3 components/models | 3 model tiers, a verifier, a vision model, embeddings, Whisper, RAG, calculator, code runner, web lookup, semantic cache |
| Dynamic routing | Every response returns its `plan` and `path`; the Test bench draws the executed graph |
| Confidence estimation | Sample agreement, verifier grade and hard checks, calibrated to 0..1 ([calibration](#large-held-out-set-1062-questions)) |
| Cost/latency tracking | Every node records model, tokens, cost and latency in Postgres; shown in the Log and dashboard |
| Automatic escalation | Below the bar the ladder climbs a tier; without it accuracy drops 6.3 points ([ablations](#mixed-test-split-112-questions-and-what-each-stage-contributes)) |
| Measurable improvement over a fixed pipeline | 66.7% cheaper than always using the flagship on 1,062 held-out questions for 0.7 points; +8 points at half the cost on SimpleQA |

## Results

Tier models: `gpt-5-nano` (tier 1), `gpt-5-mini` (tier 2), `gpt-5.5` (tier 3). There is no
mode or model to pick: every item goes through the default policy, and the gateway rates
it, chooses the path and escalates on its own. The benchmark never uses the response
cache, so the numbers measure routing alone. Answers are graded automatically: exact or
alias match, final number, running the code against the dataset's tests, or (for
open-ended items) `gpt-5-mini` against a reference answer.

### Large held-out set: 1,062 questions

From `benchmark/results/20261204T192211Z.json`: 1,062 GSM8K, TriviaQA and MBPP questions
that share nothing with the development set. Accuracy is shown with its 95% interval.
The 35 items affected by the [no-keyword fix](#prompts-with-no-keywords) were re-run and
merged into the `20261204T181347Z` run; every other item's route is unchanged.

| System | Accuracy | Avg cost / query | p50 latency | p95 latency |
|---|---:|---:|---:|---:|
| **NeuroRoute** | **93.7%** (92.1-95.0) | **$0.00130** | 7.29 s | 18.37 s |
| Fixed small (tier 1 only) | 88.2% (86.2-90.0) | $0.00012 | 2.16 s | 5.81 s |
| Fixed mid (tier 2 only) | 91.5% (89.7-93.1) | $0.00046 | 4.42 s | 11.75 s |
| Fixed large (tier 3 only) | 94.4% (92.8-95.6) | $0.00389 | 2.42 s | 4.92 s |

- **Against always using the large model:** 66.7% cheaper for 0.7 fewer points; the
  intervals overlap. Trivia: 418 of 450 against the flagship's 420.
- **Against the mid-size model:** 2.2 points more accurate at about three times its cost.
- **Perfect router:** sending each question to the cheapest tier that got it right would
  score 96.7% at $0.00030. NeuroRoute captures 72% of that router's saving.
- **Confidence means something:** of the 942 answers reported at 0.9 or more, 95% were
  right; of the 12 below 0.5, 17% were.
- **Latency is the price of checking:** the median answer takes 7.3 s against 2.4 s for a
  single flagship call, because NeuroRoute samples twice and verifies.

### Hard factual set: SimpleQA

From `benchmark/results/hard/20261204T192212Z.json`: 100 SimpleQA questions, short facts
that models often get wrong, graded by `gpt-5-mini` against the reference answer (the 11
items affected by the no-keyword fix re-run and merged into `20261204T161122Z`).

| System | Accuracy | Avg cost / query |
|---|---:|---:|
| **NeuroRoute** | **71%** | **$0.0059** |
| Fixed mid (tier 2 only) | 13% | $0.0006 |
| Fixed large (tier 3 only) | 63% | $0.0125 |

NeuroRoute beats the flagship by 8 points at half its cost: when the small model is
unsure about a fact, it skips the mid tier and asks the flagship with a Wikipedia lookup
attached, instead of relying on the flagship's memory alone.

### Prompts with no keywords

A prompt that matches no keyword and is not a question ("Give me the DOI of ...",
"Design a rate limiter ...") used to be typed as chat at difficulty 1: fast lane on
`gpt-5-nano` with minimal reasoning, the "reply briefly" chat prompt, and a $0.006
budget too small for a tier 3 attempt. These *unmatched* prompts now go through the
learned router, use the default prompt and get a $0.04 floor; real greetings keep the
fast lane. The budget also never drops below what the planned start tier needs, so a
tier picked by the learned router is not stepped back down.

| Items with no keyword | Before | After | Fixed large |
|---|---:|---:|---:|
| SimpleQA (11 of the hard set) | 2/11 at $0.0015 | **5/11** at $0.0049 | 7/11 at $0.0171 |
| Large set (35 GSM8K/TriviaQA) | 32/35 at $0.00063 | 32/35 at $0.00057 | 32/35 at $0.0033 |
| Hand-written, easy (`unmatched.jsonl`, 31) | 31/31 at $0.00027 | 31/31 at $0.00045 | 31/31 at $0.0017 |

Before the fix, 8 of the 11 SimpleQA items stopped at tier 2 for lack of budget; now 7
reach tier 3. On easy prompts the fix costs about $0.0002 more per query and changes no
answer. Reports: `benchmark/results/unmatched/` and the merged reports above.

### Mixed test split: 112 questions, and what each stage contributes

From `benchmark/results/20261204T160430Z.json` and `benchmark/results/ablations/`
(`20261204T162013Z`): the 112 held-out items of the mixed set (chat, factual, math, code,
reasoning, documentation questions and one image). Each ablation switches one stage off.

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
  and escalate, which costs more (and, without the verifier, loses 1.8 points).
- **Retrieval and tools** change no answer here (the models know FastAPI's docs), but they
  carry the SimpleQA result above.
- **The fast lane** is within noise on accuracy; it is there for latency.
- With 112 items one answer is 0.9 points, so treat gaps of 2-3 points with care. On this
  split the flagship alone leads by 4.4 points: of NeuroRoute's 7 misses, 5 were
  answers its models gave with high confidence and agreed on.

**Confidence bar (the cost/accuracy dial).** The same run at other bars: 0.50 scored 93.8%
at $0.00137, 0.70 93.8% at $0.00164, the calibrated 0.89 93.8% at $0.00171, 0.95 96.4% at
$0.00216 and 0.99 93.8% at $0.00282. The bar is a cost dial; at 112 items its accuracy
effect is within noise, and the default stays at the value calibrated on the train split.

### High-risk requests

`benchmark.risk_eval` on 50 hand-written requests written after the rule was fixed
(`benchmark/datasets/risk_test.jsonl`: 25 medical, legal, financial and security
requests, 25 look-alikes such as money arithmetic or medical trivia):

| Rule | Caught (recall) | Precision |
|---|---:|---:|
| Before (keyword list) | 3 / 25 (12%) | 50% |
| Now (topic + a request for personal advice) | 14 / 25 (56%) | 82% |

All 14 flagged requests started at tier 2 or above and had every attempt verified
(`benchmark/results/risk/20261204T160117Z.md`, $0.0048 per request). Recall is the
weak point: keyword rules miss requests such as "Can I drink alcohol while on
metronidazole?". A small model classifying risk would be the next step.

### Where the first model is chosen

The planner can start a query on the model its difficulty suggests (moderate math or
code on tier 2, hard on tier 3) instead of starting small and escalating. Both were run
on the 112 mixed test items, with the same models (before the factual policy and the
grader fixes above, so the absolute numbers are lower than in the tables above):

| Start policy | Accuracy | Avg cost / query | p50 | Escalated |
|---|---:|---:|---:|---:|
| Start small, escalate when unsure (default) | 92.9% | $0.00102 | 8.11 s | 22% |
| Start from difficulty (`start_from_difficulty: true`, `20261204T150115Z`) | 89.3% | $0.00136 | 8.29 s | 18% |

Starting from difficulty moved 18 math/code items to tier 2 or 3, costing 33% more per
query, and changed none of their answers. The four items scored differently took the
same route in both runs, so the accuracy gap is sampling noise; the cost gap is not.
The policy keeps starting small and leaves the switch in `policies.yaml`.

What these numbers also show:

- **No empty answers:** every NeuroRoute item got an answer, including the routes
  stopped by their latency budget.
- **The verifier runs only when its score can change the stop/escalate decision.**
- **The mid-size model alone is cheaper.** Routing pays for its checks (two samples and
  a verifier per attempt), so it beats the large model on cost, not the mid-size one;
  it beats the mid-size model on accuracy (+2.2 points on the large set, +58 on SimpleQA).
- **The learned router adds little so far.** It was trained on 134 items, 124 of
  them labelled "tier 1 is enough", and its held-out accuracy equals always picking
  tier 1. Feedback labels (`/feedback`, `scripts/retrain_router.py`) are how it gets
  better data.
- **The risk flag is measured separately:** none of the benchmark items is a
  high-stakes request; see [High-risk requests](#high-risk-requests).
- **Latency is the cost of checking:** NeuroRoute samples twice and verifies before
  answering, so its median is about 3 times the single large call.
- **API overrides:** API clients can still send `mode: cheap` or `best` (or the
  `neuroroute-cheap` / `-best` model names) to move the confidence bar. In the previous
  run they scored 87.5% at $0.00040 and 91.1% at $0.00328 per query.

The full report, per-category accuracy and the plots are next to the JSON file in
`benchmark/results/`; the web frontend's Characteristics section shows them interactively.

### Models, tokens and hardware

- **Models:** OpenAI `gpt-5-nano` (tier 1), `gpt-5-mini` (tier 2, verifier, vision),
  `gpt-5.5` (tier 3), `text-embedding-3-small` (retrieval, cache, router features);
  faster-whisper `base` for audio. No model was fine-tuned.
- **Learned router:** a scikit-learn logistic regression over query embeddings and
  heuristic features, trained on CPU on the 134-item train split
  (`models/router.pkl`, 20 KB).
- **Retrieval:** Qdrant collection `neuroroute_docs` with FastAPI 0.115.0 documentation
  chunks, embedded with `text-embedding-3-small`, top 4 per query.
- **Hardware:** no GPU. Models run through the OpenAI API; Whisper runs on CPU (int8).
  The live demo runs on one AWS t3.small (2 vCPU, 2 GB RAM).

Token usage and end-to-end latency from the recorded demo run (`scripts/demo_run.json`,
all nodes of the route included):

| Query | Route | Tokens in / out | Cost | Latency |
|---|---|---:|---:|---:|
| "Hi! What can you help me with?" | Fast lane, tier 1, no escalation | 373 / 219 | $0.00022 | 2.7 s |
| "What is 15% of 240?" | Calculator + tier 1, confident | 304 / 230 | $0.00020 | 4.5 s |
| "According to the FastAPI docs, how do I run a background task ...?" | Retrieval + tier 1, escalated to tier 2 | 5,260 / 2,357 | $0.00404 | 17.6 s |
| "Prove that there are infinitely many prime numbers." | Rated difficulty 5, started on tier 3 | 172 / 460 | $0.00790 | 5.2 s |

## Architecture

NeuroRoute follows the SNH-AI-02 pipeline stage for stage:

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

| SNH-AI-02 stage | What NeuroRoute does | Where |
|---|---|---|
| Complexity Estimator | Profiles difficulty 1-5, task type, modality, retrieval/tool needs and risk with local heuristics; checks the semantic cache; the learned router suggests a start tier | `neuroroute/analyzer`, `neuroroute/cache` |
| Model/Tool Graph Generation | Picks the start tier, confidence bar and per-query cost/latency budget, then builds the attempt's DAG (context tools, samples, check, verifier) | `neuroroute/planner` |
| Execution | Runs the DAG concurrently with per-node timeouts; every model call goes through one adapter interface | `neuroroute/executor` |
| Confidence Check | Combines sample agreement, answer format, the verifier's grade and hard checks into a calibrated 0..1 score | `neuroroute/confidence` |
| Escalation/Termination | Stops when the score clears the confidence bar; otherwise climbs one tier with the previous answer attached, until the top tier or the budget | `neuroroute/escalation` |

| Package | Responsibility |
|---|---|
| `neuroroute/analyzer` | Turns a query into a `QueryProfile` (difficulty 1-5, modality, task type, retrieval/tool needs); learned tier classifier |
| `neuroroute/planner` | Maps the profile to a plan (start tier, bar, budget, risk handling) and an `ExecutionGraph` (a JSON DAG) |
| `neuroroute/executor` | Runs the DAG; `executor/adapters/` wraps every model provider behind one async interface |
| `neuroroute/confidence` | Scores answers 0..1 (self-consistency, verifier model, hard checks) |
| `neuroroute/escalation` | Tier ladder that enforces each query's cost/latency budget and confidence bar |
| `neuroroute/cache` | Semantic response cache checked before routing |
| `neuroroute/telemetry` | Price table (`prices.yaml`), per-node events, feedback labels |
| `neuroroute/api` | FastAPI app: routing, OpenAI-compatible endpoints, telemetry, feedback |
| `neuroroute/mcp_server.py` | Optional MCP server exposing `route_query` |
| `benchmark/` | Datasets, fixed-pipeline baselines, evaluation runner, reports |
| `web/` | Browser frontend: overview, test bench, benchmark characteristics, telemetry log, API appendix |
| `dashboard/` | Streamlit app for live routing, benchmark comparison and telemetry |
| `scripts/` | Router retraining from feedback; demo cache seed |

### How a query is routed

0. **Input.** Attachments (images, audio, PDFs) are turned into text first.
1. **Complexity Estimator.** The analyzer profiles the query locally (no model call):
   difficulty, task type, modality, whether retrieval or a tool is needed, and **risk**.
   High-stakes requests are marked high risk: an explicit phrase ("chest pain", "should
   I invest"), or a medical, legal, financial or security topic in a request for personal
   advice ("my insulin pen ran out, how many units should I take?"); math word problems
   never are. Questions with a question word anywhere ("mayor of which city?") count as
   factual. The semantic cache is checked, then the learned router suggests a start tier.
2. **Model/Tool Graph Generation.** The planner sets the start tier, the confidence
   bar and a **per-query compute budget** (cost and latency) from difficulty and risk,
   capped by `MAX_COST_PER_QUERY_USD` and `MAX_LATENCY_MS`. It then builds
   the attempt graph: retrieval, calculator or web lookup when the profile needs them,
   two samples from the tier's model and a verifier.
   - **High risk:** start at tier 2 or above, verify every attempt (tier 3 included),
     confidence bar at least 0.90, twice the budget.
   - **Factual questions:** an unsure answer skips tier 2 and goes to tier 3, which first
     looks the facts up (Wikipedia without a Tavily key); the budget leaves room for it.
   - **Fast lane:** easy, low-risk chat and factual questions skip the learned router and run tier 1 with minimal reasoning effort. Prompts typed chat only because nothing matched (not greetings) do not: they go through the learned router with the default prompt and a budget that leaves room for tier 3.
   - **Budget floor per start tier:** the budget always fits one attempt at the planned start tier.
3. **Execution.** The DAG runs concurrently under the remaining latency budget.
4. **Confidence Check.** Sample agreement, answer format, the verifier's grade and hard
   checks (code run against the query's asserts, arithmetic re-evaluated).
5. **Escalation/Termination.** At or above the bar the route terminates. Below it the
   ladder escalates one tier, passing the previous answer along, until it is
   confident, reaches the top tier or would exceed the query's budget.

The user never picks a model or a mode: the web frontend and the dashboard send the
prompt only, and the gateway decides every step above. API clients may pass an optional
`mode` (`cheap` / `best`) to move the confidence bar; it defaults to the policy above.

Each response carries the plan (`plan`: start tier, bar, budget, risk, fast lane).
Every node's model, tokens, cost, latency and confidence is recorded in Postgres.

### Semantic cache

The cache sits in front of routing; only the API uses it, never the benchmark.

- **Exact repeats** (same mode, same text ignoring case and spacing) hit with no
  model or embedding call and cost $0.
- **Paraphrases** hit when their embedding similarity is at least
  `CACHE_SIMILARITY_THRESHOLD` (0.95) and both queries contain the same numbers in the
  same order, so "17% of 240" never answers "18% of 240".
  On 50 labelled pairs (`benchmark.cache_eval`) 0.95 reused 3 of 25 paraphrases and
  answered 0 of 25 near-misses wrongly; 0.92 would reuse 10 but answer one near-miss
  wrongly ("10 km to miles" vs "10 miles to km" scores 0.950, and the numbers match).
  The threshold stays conservative: a wrong cached answer costs more than a re-route.
- **What is stored:** only confident answers. Queries that need web search
  (time-sensitive) or carry attachments are never cached. Entries are kept per mode,
  expire after `CACHE_TTL_S`, and the oldest are dropped past `CACHE_MAX_ENTRIES`.
- **Telemetry:** a hit is recorded as a single `cache` node with `cache_hit: true`
  and the original query id in `cached_from`.
- **Turning it off:** send `use_cache: false` on `/route`, or
  `Cache-Control: no-cache` on the OpenAI endpoint.
- **Wrong answers:** marking an answer wrong through `/feedback` removes it from
  the cache.
- **Failures:** if Redis or the embedding call fails, the query is routed normally.

## Setup

Requirements: Docker, plus Python 3.11+ and [uv](https://docs.astral.sh/uv/) for
local development and the benchmark.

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

If a port is taken locally, set `API_PORT`, `WEB_PORT`, `DASHBOARD_PORT`, `REDIS_PORT`,
`POSTGRES_PORT` or `QDRANT_PORT` (for example `REDIS_PORT=6380 docker compose up -d`).

Optional steps:

```bash
uv sync
# Benchmark dataset (the documentation corpus is loaded automatically by rag-init)
uv run python -m benchmark.datasets.build
# Learned router (needs a benchmark results file); routing uses policy rules without it
uv run python -m neuroroute.analyzer.learned train --results benchmark/results/<run>.json
# MCP server on http://localhost:8765/mcp
docker compose --profile mcp up -d mcp
```

Cached answers live in a Redis volume, so they survive `docker compose down` and
`up`; only `docker compose down -v` clears them. The repository ships the trained
router (`models/router.pkl`), so a fresh clone routes the same way as the benchmark.

`docker compose up` also runs a one-shot `rag-init` service that downloads and ingests
the documentation corpus when the Qdrant collection is empty (about $0.002 of
embeddings; failures are logged and never stop the API). The API container reads a
trained router from `./models/`.

Run the API without Docker (Redis, Postgres and Qdrant are optional; without them
the cache is skipped, telemetry stays in memory and retrieval is skipped):

```bash
uv run uvicorn neuroroute.api.main:app --reload
uv run streamlit run dashboard/app.py
```

## Web frontend

`web/` is a React + TypeScript app built with Vite, laid out as the gateway's
reference manual. It has five sections:

| Section | What it shows |
|---|---|
| Overview | What the gateway does, a recorded demo query climbing the escalation ladder, every system's benchmark numbers with their caveats, the routing procedure |
| Test bench | Route a query (cache, attachments, recorded demo queries; routing is automatic); readings, answer, execution diagram, node and attempt tables, Correct/Wrong feedback |
| Characteristics | Results file and run pickers, comparison with `fixed_large`, cost vs accuracy with the Pareto front, latency, escalation rate, accuracy per category |
| Log | Recent routed queries with node events, the always-large savings estimate, feedback labels |
| Appendix | OpenAI client and `curl` usage, configured models, default limits, endpoints |

Every number is read from the gateway or from `benchmark/results/`, `scripts/demo_run.json`
and `neuroroute/telemetry/prices.yaml`; nothing is hard-coded.

The browser only talks to its own origin. `/api/*` is proxied to the gateway and the
proxy adds `Authorization: Bearer $GATEWAY_API_KEY` when the key is set, so the key never
reaches the browser. `/data/*` serves the result files, demo run and price table read-only.
In docker compose that proxy is nginx (`web` service, port `WEB_PORT`, default 8080).

Local development, with the API running on port 8000:

```bash
cd web
npm install
npm run dev        # http://localhost:5173; NEUROROUTE_API_URL overrides the API address
npm test           # vitest: route diagram, savings estimate, Pareto front, leaf contrast
npm run build      # type-check and production build into web/dist
```

## Deployment

`docker-compose.prod.yml` turns the local stack into a public one on a single VM. Caddy
serves the web frontend on ports 80 and 443 with an automatic Let's Encrypt
certificate. The API, databases and dashboard publish no public ports (the dashboard
listens on `127.0.0.1:8501` for an SSH tunnel). Every service restarts with the VM.

```bash
# on the VM, in a copy of the repository with its .env
SITE_ADDRESS=demo.example.com \
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

`SITE_ADDRESS` is the public host name. The live demo runs this way on one AWS EC2
t3.small (2 vCPU, 2 GB RAM plus 4 GB swap, Sydney) with an Elastic IP. Without a
domain, `<ip-with-dashes>.sslip.io` resolves to the VM's address and still gets a
certificate.

The web proxy adds the gateway key, so anyone with the link can route queries. The
production file therefore turns on two limits on the routing endpoints (`/route`,
`/route/upload`, `/v1/chat/completions`):

- **Rate limit:** `RATE_LIMIT_PER_MINUTE` routes per client per minute (default 10).
  Further requests get 429 with `Retry-After`.
- **Daily spending cap:** `DAILY_BUDGET_USD` of model spend per UTC day (default 2).
  Each route's `total_cost_usd` is added to a Redis counter. Once the cap is reached,
  queries already in the semantic cache are still answered and new ones get 429 until
  00:00 UTC.

Clients are told apart by the address Caddy records (`TRUSTED_PROXY_HOPS=2`: Caddy, then
nginx), so a forged `X-Forwarded-For` header cannot move a client to another bucket.
Counters live in Redis; if Redis is unreachable the API counts in memory and keeps
serving.

## Demo

1. Start the stack: `docker compose up -d --build`, then open http://localhost:8080
   (the Streamlit dashboard at http://localhost:8501 shows the same data).
2. Preload the recorded demo run into the cache, so the demo queries answer
   even if the model APIs are rate-limited or offline:
   `docker compose exec api python scripts/demo_seed.py load`.
3. **Overview**: the thesis, and Figure 1-1: pick a recorded query and see which
   tier answered it and where it escalated. Table 1-1 has every system's numbers.
4. **Test bench**:
   - Pick a recorded query and route it. It is served from the cache: cost $0 and a single `cache` node.
   - Untick **Use the cache** and route it again to watch the real path. The tier 1
     samples, verifier and confidence appear in the execution diagram and the node table.
   - Try "Prove that there are infinitely many prime numbers." and read the plan: the
     gateway rates it hard and shows where it started and whether it climbed.
   - Attach an image or a PDF with a question.
5. Click **Wrong** under an answer. The label is stored and the cached answer is
   removed, so the next request is routed again.
6. **Characteristics**: the comparison against `fixed_large`, cost vs accuracy with
   the Pareto front, latency, escalation rate and accuracy per category.
   **Log**: the queries just sent, their node events and the estimated saving
   against always using the tier 3 model.
7. Use NeuroRoute from any OpenAI client:

   ```python
   from openai import OpenAI

   client = OpenAI(base_url="http://localhost:8000/v1", api_key="unused")
   reply = client.chat.completions.create(
       model="neuroroute",
       messages=[{"role": "user", "content": "What is the capital of Australia?"}],
   )
   print(reply.choices[0].message.content, reply.model_extra["neuroroute"]["cost_usd"])
   ```

To record a fresh demo run against the running stack (about $0.02):
`uv run python scripts/demo_seed.py record`, then `load` again.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness, version, configured model per tier, enabled providers |
| `POST` | `/route` | `{query, use_cache, mode?}` -> answer, path, per-node cost/latency/confidence, escalations, `cache_hit` |
| `POST` | `/route/upload` | Multipart form: `query`, `files` (image, audio or PDF), optional `mode`; never cached |
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat completions (non-streaming and streaming) |
| `GET` | `/v1/models` | `neuroroute`, `neuroroute-cheap`, `neuroroute-balanced`, `neuroroute-best` |
| `POST` | `/feedback` | `{query_id, correct, comment?}`; a wrong answer is evicted from the cache |
| `GET` | `/feedback?limit=100` | Latest label per query, with its text, mode, path and answering tier |
| `GET` | `/telemetry/recent?limit=50` | Most recent routed queries with their node events |

**OpenAI compatibility.** `model` picks the mode. `neuroroute` and any other name
mean `balanced`, so clients with a hard-coded model name keep working. With
several messages, the last user message is routed with the earlier turns attached
as context. Images are accepted as `data:` URLs. Sampling options (`temperature`,
`max_tokens`, ...) are ignored because the router chooses the models. Tool calling
and `n > 1` return 400. Streaming sends the finished answer as server-sent events,
because confidence is only known once the answer is complete. Each response carries
a `neuroroute` field with the query id, cost, confidence, escalations and path.

**Access key.** By default the gateway is open, which is fine on your own machine.
Before exposing port 8000, set `GATEWAY_API_KEY` in `.env` and restart. Every endpoint
except `/health` and the API docs then needs `Authorization: Bearer <key>` (or
`X-API-Key: <key>`), and missing or wrong keys get 401. OpenAI clients pass the key as
`api_key`. The dashboard, the MCP server and the scripts send it automatically from
the same variable. This is one shared key with no per-user quotas, so for anything
public also put the gateway behind a reverse proxy with TLS.

**MCP.** `python -m neuroroute.mcp_server` (or the `mcp` compose profile) serves
`route_query(query, mode)` over streamable HTTP at `/mcp`. It calls the API, so it
needs no model keys.

**Feedback and retraining.** Labels from `/feedback` (or the dashboard's
Correct/Wrong buttons) feed `scripts/retrain_router.py`:

```bash
uv run python scripts/retrain_router.py            # newest results file + feedback from the API
```

Feedback becomes training labels as follows:
- Correct at tier k: label k.
- Wrong at tier k: label k+1. Wrong at tier 3: label 1, the benchmark's
  convention for queries no tier solves.
- Feedback only joins the training split. The new model replaces
  `ROUTER_MODEL_PATH` only if its held-out accuracy is at least the current
  model's, unless you pass `--force`.

Restart the API afterwards so it loads the new model.

## Configuration

All settings are read from the environment or `.env` (see `.env.example`).
Only `OPENAI_API_KEY` is required for the gateway to start. Model settings have
no built-in defaults and use the form `provider:model-id`. Providers are
`openai`, `gemini`, `groq` and `ollama`; a value with no prefix means `openai`.

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | required | OpenAI access for all default tiers |
| `MODEL_TIER1` / `MODEL_TIER2` / `MODEL_TIER3` | none | Cheapest, mid-size and flagship model |
| `MODEL_VERIFIER` | none | Small model that grades answers |
| `MODEL_VISION` | none | Vision-capable model for images |
| `EMBEDDING_MODEL` | none | Embeddings for RAG, the cache and the learned router |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OLLAMA_URL` | unset | Enable `groq:`, `gemini:`, `ollama:` models |
| `TAVILY_API_KEY` | unset | Web search through Tavily |
| `WEB_SEARCH_FALLBACK` | `true` | Without a Tavily key, web lookups use Wikipedia's public API |
| `GATEWAY_API_KEY` | unset | Key callers must send; unset leaves the gateway open |
| `RATE_LIMIT_PER_MINUTE` | `0` (off) | Routes per client per minute; over it the API answers 429 |
| `DAILY_BUDGET_USD` | `0` (off) | Daily OpenAI spend (UTC); over it only cached answers are served |
| `TRUSTED_PROXY_HOPS` | `0` | Proxies in front of the API whose `X-Forwarded-For` is trusted |
| `QDRANT_URL` | `http://localhost:6333` | Vector store for retrieval |
| `REDIS_URL` | `redis://localhost:6379/0` | Semantic cache |
| `DATABASE_URL` | local Postgres | Telemetry and feedback store |
| `MAX_COST_PER_QUERY_USD` | `0.05` | Hard spend cap per query |
| `MAX_LATENCY_MS` | `30000` | Hard latency cap per query |
| `ADAPTER_TIMEOUT_S` / `ADAPTER_MAX_ATTEMPTS` | `60` / `3` | Per-call timeout and attempts |
| `RAG_ENABLED` / `QDRANT_COLLECTION` / `RAG_TOP_K` | `true` / `neuroroute_docs` / `4` | Retrieval |
| `WHISPER_MODEL` / `MAX_UPLOAD_MB` | `base` / `10` | Audio transcription and upload limit |
| `ROUTER_MODEL_PATH` | `models/router.pkl` | Learned router model |
| `POLICIES_PATH` | bundled | Custom routing policy YAML |
| `CACHE_ENABLED` | `true` | Response cache on or off |
| `CACHE_SIMILARITY_THRESHOLD` | `0.95` | Similarity needed for a paraphrase hit |
| `CACHE_TTL_S` | `604800` | How long cached answers are kept (7 days) |
| `CACHE_MAX_ENTRIES` | `2000` | Most entries kept per mode |
| `NEUROROUTE_API_URL` | `http://localhost:8000` | API address for the dashboard, MCP server and scripts |
| `API_PORT`, `WEB_PORT`, `DASHBOARD_PORT`, `MCP_PORT`, `QDRANT_PORT`, `REDIS_PORT`, `POSTGRES_PORT` | `8000`, `8080`, `8501`, `8765`, `6333`, `6379`, `5432` | Host ports in docker compose |

Empty values are treated as unset. API keys are stored as secrets and never
appear in logs, `repr()` output or API responses.

### Model adapters and cost tracking

All model calls go through `neuroroute/executor/adapters/`. Every adapter is async
and shares a per-call timeout, retry with exponential backoff and jitter for
transient failures, and token usage from the provider (or a local tiktoken estimate).
Prices live in `neuroroute/telemetry/prices.yaml` (USD per 1M tokens). A model
missing from the table is priced at 0 and flagged, so execution never fails on a
missing price.

## Benchmark

```bash
uv run python -m benchmark.datasets.build              # 251-item mixed set + docs corpus
uv run python -m benchmark.datasets.build --set large  # 1,062 held-out GSM8K/TriviaQA/MBPP items
uv run python -m benchmark.datasets.build --set hard   # 100 SimpleQA items (LLM-judged)

export QDRANT_URL=http://localhost:6333
uv run python -m benchmark.run_eval --split test       # NeuroRoute vs the fixed pipelines
uv run python -m benchmark.run_eval --dataset benchmark/datasets/large.jsonl \
  --systems neuroroute,fixed_small,fixed_mid,fixed_large
uv run python -m benchmark.run_eval --dataset benchmark/datasets/hard.jsonl \
  --systems neuroroute,fixed_mid,fixed_large --out-dir benchmark/results/hard
# ablations (one stage off) and the confidence-bar dial, in one run
uv run python -m benchmark.run_eval --split test \
  --systems neuroroute,fixed_small,fixed_mid,fixed_large \
  --variants no_verifier,no_escalation,no_hard_checks,no_context,no_fast_lane,no_task_policy \
  --thresholds 0.5,0.7,0.95,0.99 --out-dir benchmark/results/ablations
uv run python -m benchmark.risk_eval --dataset benchmark/datasets/risk_test.jsonl --route
uv run python -m benchmark.cache_eval
```

The benchmark runs on the host, so point `QDRANT_URL` at the published Qdrant port
when `.env` uses the compose hostname (`http://qdrant:6333`). Otherwise NeuroRoute's
retrieval nodes cannot reach Qdrant; the only sign is a qdrant-client warning.

Responses are cached in `benchmark/cache/`, so a re-run only pays for new answers, and
`--cached` re-grades stored answers for free. The cache key holds a system's
configuration, not its code: after changing NeuroRoute, re-answer it with
`--refresh neuroroute` while the fixed baselines replay.
Each report has accuracy with a 95% interval, the perfect-router row, confidence vs
correctness and a difficulty breakdown, with a markdown file and plots next to the JSON.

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

## Development

```bash
uv run pytest -q          # no network calls; adapters are faked
uv run ruff check . --fix
uv run ruff format .
```

Specs for each change live in `openspec/`.
