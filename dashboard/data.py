"""Data helpers for the dashboard: API client, benchmark results and table shaping.

Everything here is plain Python/pandas so it can be tested without Streamlit.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from benchmark.metrics import comparison
from neuroroute.api.auth import client_headers
from neuroroute.telemetry.cost import ModelPrice, PriceTable, default_price_table

DEFAULT_API_URL = "http://localhost:8000"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "benchmark" / "results"
DEMO_RUN = Path(__file__).resolve().parent.parent / "scripts" / "demo_run.json"
RESULT_FILE = re.compile(r"^\d{8}T\d{6}Z\.json$")
SAMPLE_NODE = re.compile(r"^t(\d+)_s1$")
TIER_NODE = re.compile(r"^t(\d+)_")
CONVERSION_KINDS = {"vision", "audio"}


def api_url() -> str:
    return os.environ.get("NEUROROUTE_API_URL", "").strip().rstrip("/") or DEFAULT_API_URL


# -- API client -------------------------------------------------------------


class ApiError(RuntimeError):
    """The API could not be reached or answered with an error."""


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        return response.text[:300] or response.reason_phrase
    if isinstance(detail, dict):
        parts = [str(detail.get("message", ""))] + [str(e) for e in detail.get("errors", [])]
        return "; ".join(p for p in parts if p)
    if isinstance(detail, list):  # validation errors
        return "; ".join(str(d.get("msg", d)) for d in detail)
    return str(detail)


class ApiClient:
    """Thin synchronous client for the NeuroRoute API."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_s: float = 180.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or api_url()).rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url, timeout=timeout_s, transport=transport,
            headers=client_headers(),
        )  # fmt: skip

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError(
                f"cannot reach the API at {self.base_url} ({type(exc).__name__})"
            ) from exc
        if response.status_code >= 400:
            raise ApiError(f"API error {response.status_code}: {_detail(response)}")
        return response.json()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def route(
        self,
        query: str,
        mode: str,
        files: list[tuple[str, bytes, str]] | None = None,
        *,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Route a query; `files` (name, bytes, content type) go to the upload endpoint,
        which never uses the cache."""
        if not files:
            body = {"query": query, "mode": mode, "use_cache": use_cache}
            return self._request("POST", "/route", json=body)
        return self._request(
            "POST", "/route/upload",
            data={"query": query, "mode": mode},
            files=[("files", (name, data, ctype or "application/octet-stream"))
                   for name, data, ctype in files],
        )  # fmt: skip

    def recent(self, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", "/telemetry/recent", params={"limit": limit})

    def feedback(self, query_id: str, correct: bool) -> dict[str, Any]:
        return self._request("POST", "/feedback", json={"query_id": query_id, "correct": correct})

    def close(self) -> None:
        self._client.close()


def demo_queries(path: Path | None = None) -> list[str]:
    """Queries recorded by `scripts/demo_seed.py record` (empty if not recorded)."""
    path = path or DEMO_RUN
    try:
        run = json.loads(path.read_text())
        return [str(r["query"]) for r in run.get("runs", [])]
    except (OSError, ValueError, KeyError, TypeError):
        return []


# -- benchmark results ------------------------------------------------------


def list_results(results_dir: Path = RESULTS_DIR) -> list[Path]:
    """Benchmark result files, newest first (the timestamp is the file name)."""
    if not results_dir.is_dir():
        return []
    files = [p for p in results_dir.iterdir() if p.is_file() and RESULT_FILE.match(p.name)]
    return sorted(files, key=lambda p: p.name, reverse=True)


def latest_results(results_dir: Path = RESULTS_DIR) -> Path | None:
    files = list_results(results_dir)
    return files[0] if files else None


def load_results(path: Path) -> dict[str, Any]:
    report = json.loads(path.read_text())
    for key in ("meta", "metrics"):
        if key not in report:
            raise ValueError(f"{path.name} is not a benchmark results file (missing '{key}')")
    return report


def splits(report: dict[str, Any]) -> list[str]:
    """'all' plus any split with its own metrics (e.g. 'test')."""
    return ["all", *sorted(report.get("metrics_by_split") or {})]


def metrics_for(report: dict[str, Any], split: str = "all") -> dict[str, Any]:
    if split == "all":
        return report["metrics"]
    return report["metrics_by_split"][split]


def neuroroute_systems(metrics: dict[str, Any]) -> list[str]:
    return [name for name in metrics if name.startswith("neuroroute")]


def headline(
    metrics: dict[str, Any], system: str, baseline: str = "fixed_large"
) -> dict[str, float] | None:
    """Headline numbers for `system` against `baseline`; None if either is missing."""
    deltas = comparison(metrics, system, baseline)
    if deltas is None:
        return None
    a, b = metrics[system]["overall"], metrics[baseline]["overall"]
    return {
        **deltas,
        "accuracy": 100 * a["accuracy"],
        "baseline_accuracy": 100 * b["accuracy"],
        "avg_cost_usd": a["avg_cost_usd"],
        "baseline_avg_cost_usd": b["avg_cost_usd"],
        "p50_latency_s": a["p50_latency_ms"] / 1000,
        "baseline_p50_latency_s": b["p50_latency_ms"] / 1000,
        "escalated_pct": a["escalated_pct"],
    }


def summary_frame(metrics: dict[str, Any]) -> pd.DataFrame:
    """One row per system with the overall metrics, in report order."""
    rows = []
    for name, m in metrics.items():
        o = m["overall"]
        rows.append({
            "system": name,
            "accuracy_pct": 100 * o["accuracy"],
            "avg_cost_usd": o["avg_cost_usd"],
            "total_cost_usd": o["total_cost_usd"],
            "p50_latency_s": o["p50_latency_ms"] / 1000,
            "p95_latency_s": o["p95_latency_ms"] / 1000,
            "escalated_pct": o["escalated_pct"],
            "errors": o["errors"],
            "n": o["n"],
        })  # fmt: skip
    return pd.DataFrame(rows)


def category_frame(metrics: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(accuracy %, item count), both categories x systems; NaN where a system has no items."""
    systems = list(metrics)
    categories = sorted({c for m in metrics.values() for c in m["by_category"]})
    acc = pd.DataFrame(index=categories, columns=systems, dtype=float)
    counts = pd.DataFrame(0, index=categories, columns=systems, dtype=int)
    for system, m in metrics.items():
        for category, c in m["by_category"].items():
            if c["n"]:
                acc.loc[category, system] = 100 * c["accuracy"]
                counts.loc[category, system] = c["n"]
    return acc, counts


# -- live route -------------------------------------------------------------


def node_tier(node_id: str) -> int | None:
    match = TIER_NODE.match(node_id)
    return int(match.group(1)) if match else None


def node_frame(result: dict[str, Any]) -> pd.DataFrame:
    """Per-node table for a RouteResult (as JSON), in execution order."""
    rows = [
        {
            "node": n["node_id"],
            "tier": node_tier(n["node_id"]),
            "kind": n["kind"],
            "model": n.get("model") or "",
            "tokens_in": n.get("tokens_in", 0),
            "tokens_out": n.get("tokens_out", 0),
            "cost_usd": n.get("cost_usd", 0.0),
            "latency_ms": n.get("latency_ms", 0.0),
            "confidence": n.get("confidence"),
            "error": n.get("error") or "",
        }
        for n in result.get("nodes", [])
    ]
    columns = ["node", "tier", "kind", "model", "tokens_in", "tokens_out", "cost_usd",
               "latency_ms", "confidence", "error"]  # fmt: skip
    frame = pd.DataFrame(rows, columns=columns)
    frame["tier"] = frame["tier"].astype("Int64")
    return frame


def attempt_frame(result: dict[str, Any]) -> pd.DataFrame:
    rows = [
        {
            "tier": a["tier"],
            "model": a.get("model", ""),
            "confidence": a.get("confidence", 0.0),
            "cost_usd": a.get("cost_usd", 0.0),
            "latency_ms": a.get("latency_ms", 0.0),
            "error": a.get("error") or "",
        }
        for a in result.get("attempts", [])
    ]
    return pd.DataFrame(rows, columns=["tier", "model", "confidence", "cost_usd", "latency_ms",
                                       "error"])  # fmt: skip


# -- telemetry ----------------------------------------------------------------


def tiers_used(query: dict[str, Any]) -> list[int]:
    return sorted({t for nid in query.get("path") or [] if (t := node_tier(nid)) is not None})


def telemetry_frame(queries: list[dict[str, Any]]) -> pd.DataFrame:
    rows = [
        {
            "time": pd.to_datetime(q.get("created_at"), utc=True, errors="coerce"),
            "query": (q.get("query") or "").replace("\n", " "),
            "mode": q.get("mode", ""),
            "tiers": " -> ".join(f"t{t}" for t in tiers_used(q)),
            "escalations": q.get("escalations", 0),
            "confidence": q.get("confidence", 0.0),
            "cost_usd": q.get("total_cost_usd", 0.0),
            "latency_ms": q.get("total_latency_ms", 0.0),
            "stop_reason": q.get("stop_reason", ""),
            "cache_hit": bool(q.get("cache_hit", False)),
            "query_id": q.get("query_id", ""),
        }
        for q in queries
    ]
    columns = ["time", "query", "mode", "tiers", "escalations", "confidence", "cost_usd",
               "latency_ms", "stop_reason", "cache_hit", "query_id"]  # fmt: skip
    return pd.DataFrame(rows, columns=columns)


def events_frame(query: dict[str, Any]) -> pd.DataFrame:
    columns = ["node_id", "kind", "model", "tokens_in", "tokens_out", "cost_usd", "latency_ms",
               "confidence", "error"]  # fmt: skip
    return pd.DataFrame(query.get("events") or [], columns=columns)


def _is_conversion(event: dict[str, Any]) -> bool:
    return event.get("kind") in CONVERSION_KINDS or str(event.get("node_id", "")).startswith("pdf_")


def answer_sample(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The first-attempt sample whose tokens stand in for one large-model call."""
    llm = [e for e in events if e.get("kind") == "llm"]
    samples = [(int(m.group(1)), e) for e in llm if (m := SAMPLE_NODE.match(e.get("node_id", "")))]
    if samples:
        return min(samples, key=lambda pair: pair[0])[1]
    return llm[0] if llm else None


def counterfactual_cost(events: list[dict[str, Any]], price: ModelPrice) -> float | None:
    """Estimated cost of answering with one tier 3 call (None if no LLM call was made)."""
    sample = answer_sample(events)
    if sample is None:
        return None
    return (
        sample.get("tokens_in", 0) * price.input + sample.get("tokens_out", 0) * price.output
    ) / 1e6


@dataclass(frozen=True)
class Savings:
    actual_usd: float
    always_large_usd: float | None
    queries: int
    priced_queries: int
    tier3_model: str

    @property
    def saved_usd(self) -> float | None:
        if self.always_large_usd is None:
            return None
        return self.always_large_usd - self.actual_usd

    @property
    def saved_pct(self) -> float | None:
        if not self.always_large_usd:
            return None
        return 100 * (self.always_large_usd - self.actual_usd) / self.always_large_usd


def savings(
    queries: list[dict[str, Any]], tier3_model: str, prices: PriceTable | None = None
) -> Savings:
    """Actual routing cost vs an always-large estimate, over queries that made an LLM call.

    Conversion costs (vision, audio, PDF) are the same in both pipelines and left out of both.
    """
    prices = prices or default_price_table()
    price = prices.get(tier3_model) if tier3_model else None
    actual = 0.0
    large = 0.0
    priced = 0
    for query in queries:
        events = query.get("events") or []
        if price is None:
            continue
        estimate = counterfactual_cost(events, price)
        if estimate is None:
            continue
        conversion = sum(e.get("cost_usd", 0.0) for e in events if _is_conversion(e))
        actual += max(0.0, query.get("total_cost_usd", 0.0) - conversion)
        large += estimate
        priced += 1
    return Savings(
        actual_usd=actual,
        always_large_usd=large if price is not None else None,
        queries=len(queries),
        priced_queries=priced,
        tier3_model=tier3_model,
    )
