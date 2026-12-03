import type { StopReason } from "./types";

export function cost(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "n/a";
  if (value === 0) return "$0";
  return value < 0.01 ? `$${value.toFixed(5)}` : `$${value.toFixed(4)}`;
}

export function seconds(ms: number | null | undefined, digits = 2): string {
  if (ms === null || ms === undefined) return "n/a";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(digits)} s`;
}

export const pct = (value: number, digits = 1) => `${value.toFixed(digits)}%`;

export const signed = (value: number, digits = 1) => `${value > 0 ? "+" : value < 0 ? "−" : "±"}${Math.abs(value).toFixed(digits)}`;

export const conf = (value: number | null | undefined) =>
  value === null || value === undefined ? "n/a" : value.toFixed(2);

export const STOP_REASONS: Record<StopReason, string> = {
  confident: "Confident",
  max_tier: "Reached top tier",
  budget_cost: "Cost cap",
  budget_latency: "Latency cap",
  error: "Error",
};

export function stopReason(reason: string, cacheHit?: boolean): string {
  if (cacheHit) return "Cache hit";
  return STOP_REASONS[reason as StopReason] ?? reason;
}

export function timestamp(stamp?: string | null): string {
  // 20261203T160211Z -> 3 Dec 2026, 16:02 UTC
  const m = stamp ? /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})/.exec(stamp) : null;
  if (!m) return stamp ?? "unknown";
  const date = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]));
  return `${date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" })}, ${m[4]}:${m[5]} UTC`;
}

export function clock(iso?: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export const shortId = (id?: string | null) => (id ? id.slice(0, 8) : "");
