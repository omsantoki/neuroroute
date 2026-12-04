// Shapes returned by the gateway (neuroroute/types.py) and the benchmark files.

export type Mode = "cheap" | "balanced" | "best";
export const MODES: Mode[] = ["cheap", "balanced", "best"];

export type StopReason = "confident" | "max_tier" | "budget_cost" | "budget_latency" | "error";

export interface QueryProfile {
  difficulty: number;
  modality: string[];
  task_type: string;
  needs_retrieval: boolean;
  needs_tools: string[];
  source: string;
  suggested_tier: number | null;
  features?: Record<string, unknown>;
  risk?: "low" | "high";
  risk_domains?: string[];
}

export interface PlanSummary {
  rule: string;
  start_tier: number;
  max_tier: number;
  threshold: number;
  budget_usd: number;
  budget_ms: number;
  risk: "low" | "high";
  verify_all: boolean;
  fast_lane: boolean;
}

export interface ExecutionNode {
  id: string;
  kind: string;
  model?: string | null;
  tier?: number | null;
  depends_on?: string[];
}

export interface ExecutionGraph {
  nodes: ExecutionNode[];
  output_node?: string | null;
}

export interface NodeResult {
  node_id: string;
  kind: string;
  model?: string | null;
  output?: string;
  tokens_in?: number;
  tokens_out?: number;
  cost_usd?: number;
  latency_ms?: number;
  confidence?: number | null;
  error?: string | null;
}

export interface AttemptSummary {
  tier: number;
  model: string;
  graph: ExecutionGraph;
  node_ids?: string[];
  answer?: string;
  confidence?: number;
  cost_usd?: number;
  latency_ms?: number;
  error?: string | null;
}

export interface RouteResult {
  query_id: string;
  answer: string;
  mode: Mode;
  profile?: QueryProfile | null;
  path: string[];
  nodes: NodeResult[];
  confidence: number;
  escalations: number;
  total_cost_usd: number;
  total_latency_ms: number;
  attempts: AttemptSummary[];
  stop_reason: StopReason;
  notes?: string[];
  cache_hit?: boolean;
  cached_from?: string | null;
  plan?: PlanSummary | null;
}

export interface Health {
  status: string;
  version: string;
  models: Record<string, string | null>;
  providers: Record<string, boolean>;
  telemetry: string;
  thresholds?: Partial<Record<Mode, number>>;
}

export interface TelemetryEvent {
  event_id?: string;
  query_id: string;
  node_id: string;
  kind: string;
  model?: string | null;
  tokens_in?: number;
  tokens_out?: number;
  cost_usd?: number;
  latency_ms?: number;
  confidence?: number | null;
  cache_hit?: boolean;
  error?: string | null;
  created_at?: string;
}

export interface TelemetryQuery {
  query_id: string;
  query: string;
  mode: Mode;
  answer?: string;
  confidence: number;
  escalations: number;
  total_cost_usd: number;
  total_latency_ms: number;
  stop_reason: StopReason;
  path: string[];
  profile?: QueryProfile | null;
  cache_hit?: boolean;
  created_at?: string;
  events?: TelemetryEvent[];
}

export interface FeedbackLabel {
  query_id: string;
  correct: boolean;
  comment?: string | null;
  created_at?: string;
  query: string;
  mode: Mode;
  path: string[];
  cache_hit: boolean;
  tier: number | null;
}

export interface Overall {
  n: number;
  skipped?: number;
  errors: number;
  correct: number;
  accuracy: number;
  total_cost_usd: number;
  avg_cost_usd: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  escalated_pct: number;
  avg_calls?: number;
}

export interface SystemMetrics {
  overall: Overall;
  by_category: Record<string, Overall>;
}

export type Metrics = Record<string, SystemMetrics>;

export interface BenchmarkReport {
  meta: {
    timestamp?: string;
    commit?: string | null;
    items?: number;
    split?: string | null;
    judge_model?: string;
    systems?: Record<string, { config?: { tiers?: Record<string, string> } }>;
    [key: string]: unknown;
  };
  metrics: Metrics;
  metrics_by_split?: Record<string, Metrics>;
  analysis?: Analysis;
}

export interface ConfidenceBucket {
  low: number;
  high: number;
  n: number;
  accuracy: number;
  avg_confidence: number;
}

/** Perfect router, confidence buckets and difficulty breakdown (newer results files). */
export interface Analysis {
  oracle?: { n: number; correct: number; accuracy: number; avg_cost_usd: number } | null;
  saving_captured_pct?: Record<string, number | null>;
  calibration?: Record<string, ConfidenceBucket[]>;
  by_difficulty?: Record<string, Record<string, Overall>>;
}

export interface DemoRun {
  recorded_at?: string;
  runs: { query: string; mode: Mode; result: RouteResult }[];
}
