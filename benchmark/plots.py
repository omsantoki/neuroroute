"""Benchmark charts: cost vs accuracy (with the Pareto front), latency bars and confidence
vs correctness.

Figure builders return plotly figures so the dashboard can reuse them;
`write_plots` saves them as HTML next to a results file.

    uv run python -m benchmark.plots benchmark/results/<stamp>.json
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import plotly.graph_objects as go

# Reference palette: categorical slot 1 for NeuroRoute, neutral gray for baselines,
# an ordinal blue pair (steps 250 / 550) for p50 / p95. Identity is carried by
# direct labels, never by color alone.
HIGHLIGHT = "#257de0"
BASELINE = "#8a8a8a"
P50 = "#84b9f3"
P95 = "#1b64be"
TEXT = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e6e6e6"
FONT = dict(family="Inter, system-ui, -apple-system, Segoe UI, sans-serif", size=13, color=TEXT)


def _layout(fig: go.Figure, title: str) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, xanchor="left", font=dict(size=16)),
        font=FONT, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        margin=dict(l=64, r=32, t=64, b=56), hoverlabel=dict(font=FONT, bgcolor="#ffffff"),
    )  # fmt: skip
    fig.update_xaxes(
        gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=TEXT_SECONDARY)
    )
    fig.update_yaxes(
        gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=TEXT_SECONDARY)
    )
    return fig


def pareto_front(points: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    """Points (name, cost, accuracy) not dominated by a cheaper-or-equal, more-accurate point."""
    front: list[tuple[str, float, float]] = []
    best = -1.0
    for name, cost, acc in sorted(points, key=lambda p: (p[1], -p[2])):
        if acc > best:
            front.append((name, cost, acc))
            best = acc
    return front


def _overall(report: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(name, m["overall"]) for name, m in report["metrics"].items()]


def cost_accuracy_figure(report: dict[str, Any]) -> go.Figure:
    rows = _overall(report)
    points = [(n, max(o["avg_cost_usd"], 1e-7), 100 * o["accuracy"]) for n, o in rows]
    fig = go.Figure()
    front = pareto_front(points)
    if len(front) > 1:
        fig.add_trace(go.Scatter(
            x=[p[1] for p in front], y=[p[2] for p in front], mode="lines",
            line=dict(color="#c4c4c4", width=2, dash="dot"), name="Pareto front",
            hoverinfo="skip", showlegend=False,
        ))  # fmt: skip
    max_cost = max((p[1] for p in points), default=0.0)
    for name, cost, acc in points:
        highlight = name.startswith("neuroroute")
        position = "top left" if cost == max_cost and len(points) > 1 else "top center"
        fig.add_trace(go.Scatter(
            x=[cost], y=[acc], mode="markers+text", name=name, text=[name],
            textposition=position, textfont=dict(color=TEXT if highlight else TEXT_SECONDARY),
            marker=dict(size=12 if highlight else 10, color=HIGHLIGHT if highlight else BASELINE,
                        line=dict(color="#ffffff", width=2)),
            hovertemplate=f"<b>{name}</b><br>avg cost/query: $%{{x:.5f}}<br>"
                          "accuracy: %{y:.1f}%<extra></extra>",
            showlegend=False,
        ))  # fmt: skip
    costs = [p[1] for p in points]
    accs = [p[2] for p in points]
    if points:
        lo, hi = math.log10(min(costs)), math.log10(max(costs))
        pad = max(0.15, 0.08 * (hi - lo))
        fig.update_xaxes(range=[lo - pad, hi + pad])
        fig.update_yaxes(range=[min(accs) - 1, max(accs) + 1])
    fig.update_xaxes(type="log", title="Average cost per query (USD, log scale)")
    fig.update_yaxes(title="Accuracy (%)", ticksuffix="%")
    fig.update_layout(showlegend=False)
    return _layout(fig, "Cost vs accuracy (dotted line: Pareto front)")


def latency_figure(report: dict[str, Any]) -> go.Figure:
    rows = _overall(report)
    names = [n for n, _ in rows]
    fig = go.Figure()
    for label, key, color in (("p50", "p50_latency_ms", P50), ("p95", "p95_latency_ms", P95)):
        values = [o[key] / 1000 for _, o in rows]
        fig.add_trace(go.Bar(
            x=names, y=values, name=label, marker=dict(color=color, line=dict(width=0)),
            hovertemplate=f"<b>%{{x}}</b><br>{label} latency: %{{y:.2f}}s<extra></extra>",
        ))  # fmt: skip
    fig.update_layout(barmode="group", bargap=0.35, bargroupgap=0.08, barcornerradius=4,
                      legend=dict(orientation="h", x=0, y=1.08, title=None))  # fmt: skip
    fig.update_yaxes(title="Latency (seconds)", rangemode="tozero")
    return _layout(fig, "Latency per query")


def calibration_figure(report: dict[str, Any], system: str = "neuroroute") -> go.Figure | None:
    """Reported confidence against observed accuracy per bucket (None without buckets)."""
    buckets = ((report.get("analysis") or {}).get("calibration") or {}).get(system)
    if not buckets:
        return None
    labels = [f"{b['low']:.1f}-{b['high']:.1f}" for b in buckets]
    fig = go.Figure(go.Bar(
        x=labels, y=[100 * b["accuracy"] for b in buckets],
        text=[f"{100 * b['accuracy']:.0f}% of {b['n']}" for b in buckets], textposition="outside",
        marker=dict(color=HIGHLIGHT, line=dict(width=0)),
        hovertemplate="<b>confidence %{x}</b><br>correct: %{y:.0f}%<extra></extra>",
    ))  # fmt: skip
    fig.update_layout(bargap=0.35, barcornerradius=4, showlegend=False)
    fig.update_xaxes(title="Reported confidence")
    fig.update_yaxes(title="Answers correct (%)", range=[0, 110])
    return _layout(fig, f"Confidence vs correctness ({system})")


def write_plots(report: dict[str, Any], out_dir: Path, stamp: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    figures = (("cost_accuracy", cost_accuracy_figure), ("latency", latency_figure),
               ("calibration", calibration_figure))  # fmt: skip
    for suffix, figure in figures:
        fig = figure(report)
        if fig is None:
            continue
        path = out_dir / f"{stamp}_{suffix}.html"
        fig.write_html(path, include_plotlyjs="cdn", full_html=True)
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        raise SystemExit("usage: python -m benchmark.plots <results.json>")
    path = Path(args[0])
    report = json.loads(path.read_text())
    for written in write_plots(report, path.parent, path.stem):
        print(written)


if __name__ == "__main__":
    main()
