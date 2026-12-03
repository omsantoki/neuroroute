import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { answeringAttempt, buildRouteDag, nodeTier, tiersUsed } from "./routeDag";
import type { DemoRun, RouteResult } from "./types";

const demo = JSON.parse(readFileSync(new URL("../../../scripts/demo_run.json", import.meta.url), "utf8")) as DemoRun;

function attempt(tier: number, answer = "ok", error: string | null = null) {
  const p = `t${tier}`;
  return {
    tier,
    model: `openai:m${tier}`,
    answer,
    error,
    graph: {
      nodes: [
        { id: `${p}_s1`, kind: "llm", tier },
        { id: `${p}_s2`, kind: "llm", tier },
        { id: `${p}_verify`, kind: "verifier", depends_on: [`${p}_s1`, `${p}_s2`] },
      ],
      output_node: `${p}_verify`,
    },
  };
}

function route(partial: Partial<RouteResult>): RouteResult {
  return {
    query_id: "q",
    answer: "ok",
    mode: "balanced",
    path: [],
    nodes: [],
    confidence: 0.9,
    escalations: 0,
    total_cost_usd: 0,
    total_latency_ms: 0,
    attempts: [],
    stop_reason: "confident",
    ...partial,
  };
}

describe("buildRouteDag", () => {
  it("draws an escalation edge and marks the last attempt as answering", () => {
    const result = route({ attempts: [attempt(1), attempt(2)], escalations: 1 });
    const dag = buildRouteDag(result);
    const escalations = dag.edges.filter((e) => e.kind === "escalation");
    expect(escalations).toEqual([
      { source: "t1_verify", target: "t2_s1", kind: "escalation" },
      { source: "t1_verify", target: "t2_s2", kind: "escalation" },
    ]);
    expect(dag.nodes.find((n) => n.id === "t1_s1")!.role).toBe("escalated");
    expect(dag.nodes.find((n) => n.id === "t2_s1")!.role).toBe("answer");
    expect(dag.nodes.find((n) => n.id === "t2_verify")!.layer).toBe(3);
  });

  it("marks planned nodes that never ran", () => {
    const result = route({ attempts: [attempt(1)], nodes: [{ node_id: "t1_s1", kind: "llm", cost_usd: 0.001 }] });
    const dag = buildRouteDag(result);
    expect(dag.nodes.find((n) => n.id === "t1_s1")!.executed).toBe(true);
    expect(dag.nodes.find((n) => n.id === "t1_s2")!.executed).toBe(false);
  });

  it("puts conversion nodes before the router and the first attempt", () => {
    const result = route({
      path: ["vision", "router", "t1_s1", "t1_s2", "t1_verify"],
      nodes: [
        { node_id: "vision", kind: "vision" },
        { node_id: "router", kind: "router" },
      ],
      attempts: [attempt(1)],
    });
    const dag = buildRouteDag(result);
    expect(dag.edges).toContainEqual({ source: "vision", target: "router", kind: "flow" });
    expect(dag.edges).toContainEqual({ source: "router", target: "t1_s1", kind: "flow" });
    expect(dag.nodes.find((n) => n.id === "vision")!.role).toBe("context");
    expect(dag.nodes.find((n) => n.id === "t1_s1")!.layer).toBe(2);
  });

  it("draws a cache hit as a single node", () => {
    const result = route({ path: ["cache"], nodes: [{ node_id: "cache", kind: "cache" }], cache_hit: true });
    const dag = buildRouteDag(result);
    expect(dag.nodes.map((n) => n.id)).toEqual(["cache"]);
    expect(dag.layers).toBe(1);
  });

  it("reads the recorded demo route that escalated", () => {
    const run = demo.runs.find((r) => r.result.escalations > 0)!;
    const dag = buildRouteDag(run.result);
    expect(dag.edges.some((e) => e.kind === "escalation")).toBe(true);
    expect(dag.nodes.every((n) => n.executed)).toBe(true);
  });
});

describe("answeringAttempt", () => {
  it("skips failed and empty attempts", () => {
    expect(answeringAttempt({ stop_reason: "confident", attempts: [attempt(1), attempt(2, "", null)] })).toBe(0);
    expect(answeringAttempt({ stop_reason: "error", attempts: [attempt(1)] })).toBeNull();
  });
});

describe("tiers", () => {
  it("reads tiers from node ids", () => {
    expect(nodeTier("t3_s1")).toBe(3);
    expect(nodeTier("cache")).toBeNull();
    expect(tiersUsed(["calculator", "t1_s1", "t2_s1", "t1_verify"])).toEqual([1, 2]);
  });
});
