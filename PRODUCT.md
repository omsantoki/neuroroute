# Product

## Platform

web

## Users
Primary: hackathon judges watching a live demo of problem SNH-AI-02 (self-optimizing
AI inference gateway). They see the product for a few minutes, often on a projector,
and must understand what the gateway decides per query and whether it beats a fixed
pipeline on cost, latency and accuracy.

Secondary: the developer running the gateway, who uses the same frontend to send
queries, inspect routes, read telemetry and label answers.

## Product Purpose
NeuroRoute is an inference gateway. For every query it profiles difficulty locally,
checks a semantic cache, builds a per-query execution graph (model tier, retrieval,
tools, vision/audio, verifier), runs it, scores confidence and either answers or
escalates one tier. Success is a measurable cost saving against "always use the large
model" without losing much accuracy.

## Positioning
Per-query routing with a confidence-gated escalation ladder: the cheapest path that is
confident enough answers, and only uncertain queries pay for bigger models. Every
decision is inspectable as a graph with per-node cost, latency and confidence.

## Operating Context
- Runs locally with `docker compose up`: FastAPI gateway (port 8000), Redis cache,
  Postgres telemetry, Qdrant retrieval.
- Modes: `cheap`, `balanced`, `best`. Tiers: tier 1 `gpt-5-nano`, tier 2 `gpt-5-mini`,
  tier 3 `gpt-5.5` (read from `/health`, never hard-coded).
- Demo script (README "Demo"): cached demo query at $0, uncached rerun to show the real
  path, a hard proof in `best` mode, an upload, Wrong feedback evicting the cache, the
  benchmark comparison, then telemetry.
- Also usable from any OpenAI client (`/v1/chat/completions`) and MCP.

## Capabilities and Constraints
- API: `GET /health`, `POST /route`, `POST /route/upload`, `POST /feedback`,
  `GET /feedback`, `GET /telemetry/recent`.
- Benchmark results are files: `benchmark/results/<timestamp>.json`.
- Demo queries: `scripts/demo_run.json`. Prices: `neuroroute/telemetry/prices.yaml`.
- Optional `GATEWAY_API_KEY` bearer auth on every endpoint except `/health`.
- Routing takes seconds (p50 4-8 s, caps at 30 s); the UI must show progress honestly.
- The existing Streamlit dashboard stays available.

## Evidence on Hand
- Benchmark `benchmark/results/20261203T160211Z.json`: 112 held-out items. `best` is
  1.8 points more accurate than fixed large at 16.5% lower cost; matches the full large
  pipeline (94.6%) at 46.3% lower cost; `cheap` costs 90.2% less for 4.5 fewer points.
- Honest caveats the README states and the UI must not hide: mid-size alone beats
  `balanced` on this mix; the learned router adds little so far; run-to-run noise is a
  few points; latency is higher than a single large call.
- No customers, testimonials or pricing exist. Do not invent any.

## Product Principles
1. Show the decision, not just the answer: every route is visible as its graph.
2. Numbers come from real runs; caveats sit next to the claims.
3. A judge should get the thesis in one viewport and the proof in two minutes.
4. Cost, confidence and escalation are first-class; everything is measured.

## Accessibility & Inclusion
Projector legibility: large type for headline numbers, contrast that survives washed-out
projection, no meaning carried by color alone.
