// Ports of benchmark/metrics.py `comparison`, benchmark/plots.py `pareto_front`
// and the always-large savings estimate from dashboard/data.py.
import { parse } from "yaml";
import type { BenchmarkReport, Metrics, TelemetryEvent, TelemetryQuery } from "./types";

export interface Headline {
  cost_saving_pct: number;
  accuracy_delta_pts: number;
  p50_latency_change_pct: number;
  accuracy: number;
  baseline_accuracy: number;
  avg_cost_usd: number;
  baseline_avg_cost_usd: number;
  p50_latency_s: number;
  baseline_p50_latency_s: number;
  escalated_pct: number;
}

export function headline(metrics: Metrics, system: string, baseline = "fixed_large"): Headline | null {
  if (!(system in metrics) || !(baseline in metrics)) return null;
  const a = metrics[system].overall;
  const b = metrics[baseline].overall;
  return {
    cost_saving_pct: b.avg_cost_usd ? 100 * (1 - a.avg_cost_usd / b.avg_cost_usd) : 0,
    accuracy_delta_pts: 100 * (a.accuracy - b.accuracy),
    p50_latency_change_pct: b.p50_latency_ms ? 100 * (a.p50_latency_ms / b.p50_latency_ms - 1) : 0,
    accuracy: 100 * a.accuracy,
    baseline_accuracy: 100 * b.accuracy,
    avg_cost_usd: a.avg_cost_usd,
    baseline_avg_cost_usd: b.avg_cost_usd,
    p50_latency_s: a.p50_latency_ms / 1000,
    baseline_p50_latency_s: b.p50_latency_ms / 1000,
    escalated_pct: a.escalated_pct,
  };
}

export interface Point {
  name: string;
  cost: number;
  accuracy: number;
}

/** Points not dominated by a cheaper-or-equal, more-accurate point. */
export function paretoFront(points: Point[]): Point[] {
  const front: Point[] = [];
  let best = -1;
  const sorted = [...points].sort((p, q) => p.cost - q.cost || q.accuracy - p.accuracy);
  for (const p of sorted) {
    if (p.accuracy > best) {
      front.push(p);
      best = p.accuracy;
    }
  }
  return front;
}

export function splits(report: BenchmarkReport): string[] {
  return ["all", ...Object.keys(report.metrics_by_split ?? {}).sort()];
}

export function metricsFor(report: BenchmarkReport, split = "all"): Metrics {
  return split === "all" ? report.metrics : (report.metrics_by_split?.[split] ?? report.metrics);
}

export const isNeuroRoute = (system: string) => system.startsWith("neuroroute");

/** neuroroute_cheap -> cheap, neuroroute -> balanced, neuroroute_best -> best. */
export function systemMode(system: string): string | null {
  if (system === "neuroroute") return "balanced";
  return isNeuroRoute(system) ? system.slice("neuroroute_".length) : null;
}

export function systemLabel(system: string): string {
  if (system === "neuroroute") return "NeuroRoute"; // automatic routing, the default policy
  const mode = systemMode(system);
  if (mode) return `NeuroRoute ${mode}`;
  const fixed: Record<string, string> = {
    fixed_small: "Fixed small",
    fixed_mid: "Fixed mid",
    fixed_large: "Fixed large",
    fixed_large_full: "Fixed large + RAG + verifier",
  };
  return fixed[system] ?? system;
}

export function categories(metrics: Metrics): string[] {
  return [...new Set(Object.values(metrics).flatMap((m) => Object.keys(m.by_category)))].sort();
}

// -- always-large estimate ------------------------------------------------------------

export interface Price {
  input: number;
  output: number;
}

export type PriceTable = Map<string, Price>;

export function parsePrices(text: string): PriceTable {
  const doc = parse(text) as { models?: Record<string, { input?: number; output?: number }> } | null;
  const table: PriceTable = new Map();
  for (const [id, p] of Object.entries(doc?.models ?? {})) {
    table.set(id, { input: Number(p?.input ?? 0), output: Number(p?.output ?? 0) });
  }
  return table;
}

/** `openai:gpt-5.5` -> `gpt-5.5`, as telemetry/cost.py does. */
export const bareModelId = (model: string) => (model.includes(":") ? model.slice(model.indexOf(":") + 1) : model);

const SAMPLE_NODE = /^t(\d+)_s1$/;
const CONVERSION_KINDS = new Set(["vision", "audio"]);

const isConversion = (e: TelemetryEvent) => CONVERSION_KINDS.has(e.kind) || e.node_id.startsWith("pdf_");

/** The first-attempt sample whose tokens stand in for one large-model call. */
export function answerSample(events: TelemetryEvent[]): TelemetryEvent | null {
  const llm = events.filter((e) => e.kind === "llm");
  const samples = llm
    .map((e) => ({ e, m: SAMPLE_NODE.exec(e.node_id) }))
    .filter((x) => x.m)
    .sort((x, y) => Number(x.m![1]) - Number(y.m![1]));
  if (samples.length) return samples[0].e;
  return llm[0] ?? null;
}

export function counterfactualCost(events: TelemetryEvent[], price: Price): number | null {
  const sample = answerSample(events);
  if (!sample) return null;
  return ((sample.tokens_in ?? 0) * price.input + (sample.tokens_out ?? 0) * price.output) / 1e6;
}

export interface Savings {
  actualUsd: number;
  alwaysLargeUsd: number | null;
  queries: number;
  pricedQueries: number;
  tier3Model: string;
  savedUsd: number | null;
  savedPct: number | null;
}

export function savings(queries: TelemetryQuery[], tier3Model: string, prices: PriceTable): Savings {
  const price = tier3Model ? prices.get(bareModelId(tier3Model)) : undefined;
  let actual = 0;
  let large = 0;
  let priced = 0;
  if (price) {
    for (const q of queries) {
      const events = q.events ?? [];
      const estimate = counterfactualCost(events, price);
      if (estimate === null) continue;
      const conversion = events.filter(isConversion).reduce((s, e) => s + (e.cost_usd ?? 0), 0);
      actual += Math.max(0, (q.total_cost_usd ?? 0) - conversion);
      large += estimate;
      priced += 1;
    }
  }
  const alwaysLargeUsd = price ? large : null;
  return {
    actualUsd: actual,
    alwaysLargeUsd,
    queries: queries.length,
    pricedQueries: priced,
    tier3Model,
    savedUsd: alwaysLargeUsd === null ? null : alwaysLargeUsd - actual,
    savedPct: alwaysLargeUsd ? (100 * (alwaysLargeUsd - actual)) / alwaysLargeUsd : null,
  };
}
