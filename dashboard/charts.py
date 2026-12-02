"""Benchmark charts not covered by `benchmark.plots`: escalation rate and per-category accuracy."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go

from benchmark.plots import BASELINE, FONT, GRID, HIGHLIGHT, TEXT_SECONDARY

# Sequential blue ramp (steps 100 -> 650) for accuracy magnitude.
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0f4a96"]


def _style(fig: go.Figure, title: str) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, xanchor="left", font=dict(size=16)),
        font=FONT, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        margin=dict(l=64, r=32, t=64, b=56), hoverlabel=dict(font=FONT, bgcolor="#ffffff"),
    )  # fmt: skip
    fig.update_xaxes(gridcolor=GRID, zeroline=False, linecolor=GRID,
                     tickfont=dict(color=TEXT_SECONDARY))  # fmt: skip
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=GRID,
                     tickfont=dict(color=TEXT_SECONDARY))  # fmt: skip
    return fig


def escalation_figure(metrics: dict[str, Any]) -> go.Figure:
    """Share of queries that escalated at least once, per system (fixed pipelines are 0%)."""
    names = list(metrics)
    values = [metrics[n]["overall"]["escalated_pct"] for n in names]
    fig = go.Figure(go.Bar(
        x=values, y=names, orientation="h",
        marker=dict(color=[HIGHLIGHT if n.startswith("neuroroute") else BASELINE for n in names],
                    line=dict(width=0)),
        text=[f"{v:.0f}%" for v in values], textposition="outside",
        textfont=dict(color=TEXT_SECONDARY),
        hovertemplate="<b>%{y}</b><br>escalated: %{x:.1f}%<extra></extra>",
    ))  # fmt: skip
    fig.update_layout(barcornerradius=4, bargap=0.35, height=60 + 40 * len(names))
    fig.update_xaxes(title="Queries escalated (%)", ticksuffix="%",
                     range=[0, max([*values, 10]) * 1.2])  # fmt: skip
    fig.update_yaxes(autorange="reversed")
    return _style(fig, "Escalation rate")


def category_figure(accuracy: pd.DataFrame, counts: pd.DataFrame) -> go.Figure:
    """Accuracy heatmap, categories x systems, with the value and item count in each cell."""
    z = accuracy.to_numpy(dtype=float)
    text = [
        [
            "" if pd.isna(accuracy.iloc[r, c]) else
            f"{accuracy.iloc[r, c]:.0f}%<br>n={counts.iloc[r, c]}"
            for c in range(accuracy.shape[1])
        ]
        for r in range(accuracy.shape[0])
    ]  # fmt: skip
    finite = z[~pd.isna(z)]
    low = float(finite.min()) if finite.size else 0.0
    steps = len(SEQUENTIAL) - 1
    fig = go.Figure(go.Heatmap(
        z=z, x=list(accuracy.columns), y=list(accuracy.index), text=text,
        texttemplate="%{text}", textfont=dict(size=11),
        colorscale=[[i / steps, c] for i, c in enumerate(SEQUENTIAL)],
        zmin=min(low, 100.0), zmax=100, xgap=2, ygap=2,
        colorbar=dict(title="Accuracy", ticksuffix="%", outlinewidth=0),
        hovertemplate="<b>%{y}</b> · %{x}<br>accuracy: %{z:.1f}%<extra></extra>",
    ))  # fmt: skip
    fig.update_layout(height=120 + 48 * len(accuracy.index))
    fig.update_xaxes(side="top", showgrid=False)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _style(fig, "Accuracy by category")
