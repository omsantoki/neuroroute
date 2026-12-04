import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { answerSample, bareModelId, headline, paretoFront, parsePrices, savings, systemLabel, systemMode } from "./metrics";
import type { Overall, TelemetryQuery } from "./types";

const overall = (accuracy: number, avg_cost_usd: number, p50_latency_ms: number): Overall => ({
  n: 10, errors: 0, correct: 0, accuracy, total_cost_usd: 0, avg_cost_usd, avg_latency_ms: 0,
  p50_latency_ms, p95_latency_ms: 0, escalated_pct: 20,
});

describe("headline", () => {
  it("compares a system with fixed_large", () => {
    const metrics = {
      neuroroute: { overall: overall(0.9, 0.001, 6000), by_category: {} },
      fixed_large: { overall: overall(0.95, 0.004, 3000), by_category: {} },
    };
    const h = headline(metrics, "neuroroute")!;
    expect(h.cost_saving_pct).toBeCloseTo(75);
    expect(h.accuracy_delta_pts).toBeCloseTo(-5);
    expect(h.p50_latency_change_pct).toBeCloseTo(100);
    expect(headline(metrics, "neuroroute_best")).toBeNull();
  });
});

describe("paretoFront", () => {
  it("keeps points no cheaper point beats", () => {
    const front = paretoFront([
      { name: "a", cost: 1, accuracy: 80 },
      { name: "b", cost: 2, accuracy: 79 },
      { name: "c", cost: 3, accuracy: 90 },
      { name: "d", cost: 3, accuracy: 85 },
    ]);
    expect(front.map((p) => p.name)).toEqual(["a", "c"]);
  });
});

describe("system names", () => {
  it("maps systems to modes and labels", () => {
    expect(systemMode("neuroroute")).toBe("balanced");
    expect(systemMode("neuroroute_best")).toBe("best");
    expect(systemMode("fixed_mid")).toBeNull();
    expect(systemLabel("fixed_large_full")).toBe("Fixed large + RAG + verifier");
    expect(systemLabel("neuroroute")).toBe("NeuroRoute");
    expect(systemLabel("neuroroute_best")).toBe("NeuroRoute best");
  });
});

const prices = parsePrices(readFileSync(new URL("../../../neuroroute/telemetry/prices.yaml", import.meta.url), "utf8"));

function query(cost: number, tokensIn: number, tokensOut: number): TelemetryQuery {
  return {
    query_id: "q", query: "x", mode: "balanced", confidence: 1, escalations: 0, total_cost_usd: cost,
    total_latency_ms: 1, stop_reason: "confident", path: ["t1_s1"],
    events: [
      { query_id: "q", node_id: "t1_s2", kind: "llm", tokens_in: 1, tokens_out: 1 },
      { query_id: "q", node_id: "t1_s1", kind: "llm", tokens_in: tokensIn, tokens_out: tokensOut },
    ],
  };
}

describe("savings", () => {
  it("reads the price table", () => {
    expect(prices.get("gpt-5.5")).toEqual(expect.objectContaining({ input: 5, output: 30 }));
    expect(bareModelId("openai:gpt-5.5")).toBe("gpt-5.5");
  });

  it("prices the first sample at tier 3 rates", () => {
    const table = new Map([["big", { input: 10, output: 20 }]]);
    // each query: 100 in * $10/M + 150 out * $20/M = $0.004
    const s = savings([query(0.0001, 100, 150), query(0.0001, 100, 150)], "openai:big", table);
    expect(s.alwaysLargeUsd).toBeCloseTo(0.008);
    expect(s.actualUsd).toBeCloseTo(0.0002);
    expect(s.savedUsd).toBeCloseTo(0.0078);
    expect(s.savedPct).toBeCloseTo(97.5);
  });

  it("says unavailable when tier 3 has no price", () => {
    const s = savings([query(0.0001, 100, 150)], "openai:unknown", prices);
    expect(s.alwaysLargeUsd).toBeNull();
    expect(s.savedUsd).toBeNull();
  });

  it("picks the s1 sample", () => {
    expect(answerSample(query(0, 7, 8).events!)!.node_id).toBe("t1_s1");
  });
});
