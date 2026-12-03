// Port of dashboard/graph_view.py: the execution graph a routed query actually took.
import type { RouteResult } from "./types";

export type Role = "answer" | "escalated" | "context";
export type EdgeKind = "flow" | "escalation";

export interface DagNode {
  id: string;
  kind: string;
  role: Role;
  attempt: number | null; // index into RouteResult.attempts; null for conversion nodes
  tier: number | null;
  model: string;
  costUsd: number;
  latencyMs: number;
  confidence: number | null;
  error: string | null;
  executed: boolean;
  layer: number;
  row: number; // position within the layer, 0 = top
}

export interface DagEdge {
  source: string;
  target: string;
  kind: EdgeKind;
}

export interface RouteDag {
  nodes: DagNode[];
  edges: DagEdge[];
  layers: number;
  tallest: number;
}

const CONTEXT_KINDS = new Set(["rag", "tool", "vision", "audio"]);

/** Index of the attempt whose answer was returned (the last usable one). */
export function answeringAttempt(result: Pick<RouteResult, "stop_reason" | "attempts">): number | null {
  if (result.stop_reason === "error") return null;
  let last: number | null = null;
  (result.attempts ?? []).forEach((a, i) => {
    if (!a.error && String(a.answer ?? "").trim()) last = i;
  });
  return last;
}

function outputNode(graph: { nodes: { id: string }[]; output_node?: string | null }): string | null {
  if (graph.output_node) return graph.output_node;
  return graph.nodes.length ? graph.nodes[graph.nodes.length - 1].id : null;
}

export function buildRouteDag(result: RouteResult): RouteDag {
  const executed = new Map(result.nodes.map((n) => [n.node_id, n]));
  const attempts = result.attempts ?? [];
  const answerIndex = answeringAttempt(result);
  const nodes: DagNode[] = [];
  const edges: DagEdge[] = [];
  const inAttempts = new Set(attempts.flatMap((a) => a.graph.nodes.map((n) => n.id)));

  const add = (id: string, kind: string, role: Role, extra: Partial<DagNode> & { plannedModel?: string } = {}) => {
    const run = executed.get(id);
    const { plannedModel, ...rest } = extra;
    nodes.push({
      id,
      kind,
      role,
      attempt: null,
      tier: null,
      model: run?.model || plannedModel || "",
      costUsd: run?.cost_usd ?? 0,
      latencyMs: run?.latency_ms ?? 0,
      confidence: run?.confidence ?? null,
      error: run?.error ?? null,
      executed: run !== undefined,
      layer: 0,
      row: 0,
      ...rest,
    });
  };

  // Before the attempts: attachment conversion (and the cache), then the learned router.
  const pre = result.path.filter((id) => !inAttempts.has(id));
  const kindOf = (id: string) => executed.get(id)?.kind ?? "tool";
  const conversion = pre.filter((id) => kindOf(id) !== "router");
  const routers = pre.filter((id) => kindOf(id) === "router");
  for (const id of [...conversion, ...routers]) add(id, kindOf(id), "context");
  for (const router of routers) for (const c of conversion) edges.push({ source: c, target: router, kind: "flow" });
  const entry = routers.length ? routers : conversion;

  let previousOutput: string | null = null;
  attempts.forEach((attempt, index) => {
    const role: Role = index === answerIndex ? "answer" : "escalated";
    for (const node of attempt.graph.nodes) {
      const nodeRole: Role = CONTEXT_KINDS.has(node.kind) ? "context" : role;
      add(node.id, node.kind, nodeRole, { attempt: index, tier: node.tier ?? null, plannedModel: node.model ?? "" });
      for (const dep of node.depends_on ?? []) edges.push({ source: dep, target: node.id, kind: "flow" });
      if (!node.depends_on?.length) {
        if (index === 0) for (const c of entry) edges.push({ source: c, target: node.id, kind: "flow" });
        else if (previousOutput !== null) edges.push({ source: previousOutput, target: node.id, kind: "escalation" });
      }
    }
    previousOutput = outputNode(attempt.graph);
  });

  return layout({ nodes, edges, layers: 0, tallest: 0 });
}

/** Layer = longest path from a root; rows are numbered top to bottom within each layer. */
function layout(dag: RouteDag): RouteDag {
  const incoming = new Map<string, string[]>(dag.nodes.map((n) => [n.id, []]));
  for (const e of dag.edges) {
    if (incoming.has(e.target) && incoming.has(e.source)) incoming.get(e.target)!.push(e.source);
  }
  const depth = new Map<string, number>();
  const layerOf = (id: string, seen: Set<string>): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (seen.has(id)) return 0; // defensive: graphs are DAGs
    const next = new Set(seen).add(id);
    const parents = incoming.get(id) ?? [];
    const value = 1 + Math.max(-1, ...parents.map((p) => layerOf(p, next)));
    depth.set(id, value);
    return value;
  };
  const layers = new Map<number, DagNode[]>();
  for (const node of dag.nodes) {
    node.layer = layerOf(node.id, new Set());
    if (!layers.has(node.layer)) layers.set(node.layer, []);
    layers.get(node.layer)!.push(node);
  }
  let tallest = 0;
  for (const members of layers.values()) {
    members.forEach((node, i) => (node.row = i));
    tallest = Math.max(tallest, members.length);
  }
  dag.layers = layers.size ? Math.max(...layers.keys()) + 1 : 0;
  dag.tallest = tallest;
  return dag;
}

const TIER_NODE = /^t(\d+)_/;

export function nodeTier(nodeId: string): number | null {
  const m = TIER_NODE.exec(nodeId);
  return m ? Number(m[1]) : null;
}

export function tiersUsed(path: string[]): number[] {
  return [...new Set(path.map(nodeTier).filter((t): t is number => t !== null))].sort();
}
