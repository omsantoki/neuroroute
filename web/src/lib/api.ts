import type {
  BenchmarkReport,
  DemoRun,
  FeedbackLabel,
  Health,
  Mode,
  RouteResult,
  TelemetryQuery,
} from "./types";

/** The gateway is reached through the same-origin proxy; the proxy adds the key. */
const API = "/api";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number | null = null,
  ) {
    super(message);
  }
}

function detailOf(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : String(d))).join("; ");
  }
  if (detail && typeof detail === "object") {
    const { message, errors } = detail as { message?: string; errors?: string[] };
    return [message, ...(errors ?? [])].filter(Boolean).join("; ");
  }
  return null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError("The gateway could not be reached. Start it with `docker compose up api`.");
  }
  const text = await response.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!response.ok) {
    if (response.status === 502 || response.status === 504) {
      const detail = detailOf(body);
      throw new ApiError(detail ?? "The gateway did not answer in time or is not running.", response.status);
    }
    if (response.status === 401) {
      throw new ApiError("The gateway rejected the access key. Set GATEWAY_API_KEY for the web proxy.", 401);
    }
    throw new ApiError(detailOf(body) ?? `Request failed with status ${response.status}.`, response.status);
  }
  return body as T;
}

export const api = {
  health: () => request<Health>(`${API}/health`),

  route(query: string, mode: Mode, useCache: boolean, files: File[], signal?: AbortSignal) {
    if (files.length === 0) {
      return request<RouteResult>(`${API}/route`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, mode, use_cache: useCache }),
        signal,
      });
    }
    const form = new FormData();
    form.append("query", query);
    form.append("mode", mode);
    for (const file of files) form.append("files", file, file.name);
    return request<RouteResult>(`${API}/route/upload`, { method: "POST", body: form, signal });
  },

  feedback: (queryId: string, correct: boolean) =>
    request<{ status: string; query_id: string; cache_evicted: boolean }>(`${API}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query_id: queryId, correct }),
    }),

  recent: (limit: number) =>
    request<{ backend: string; queries: TelemetryQuery[] }>(`${API}/telemetry/recent?limit=${limit}`),

  labels: (limit = 100) => request<{ labels: FeedbackLabel[] }>(`${API}/feedback?limit=${limit}`),
};

// -- read-only repository files under /data -----------------------------------------

const RESULT_FILE = /^\d{8}T\d{6}Z\.json$/;

export async function listResults(): Promise<string[]> {
  const listing = await request<{ name: string; type: string }[]>("/data/results/");
  return listing
    .filter((entry) => entry.type === "file" && RESULT_FILE.test(entry.name))
    .map((entry) => entry.name)
    .sort()
    .reverse(); // newest timestamp first
}

export const loadResults = (name: string) => request<BenchmarkReport>(`/data/results/${name}`);
export const loadDemoRun = () => request<DemoRun>("/data/demo_run.json");

export async function loadPricesText(): Promise<string> {
  const response = await fetch("/data/prices.yaml");
  if (!response.ok) throw new ApiError("The price table could not be loaded.", response.status);
  return response.text();
}
