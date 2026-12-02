"""Shared record types for the benchmark."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Category = Literal["chat", "factual", "math", "code", "rag", "reasoning", "image", "audio"]
CheckerName = Literal["exact", "numeric", "code", "judge"]


class BenchItem(BaseModel):
    """One benchmark query with what a correct answer looks like."""

    id: str
    query: str
    category: Category
    checker: CheckerName
    expected: dict[str, Any] = Field(default_factory=dict)
    source: str = "handwritten"
    placeholder: bool = False
    attachments: list[str] = Field(default_factory=list)
    split: Literal["train", "test"] = "train"


class SystemAnswer(BaseModel):
    """What a system produced for one item, before checking."""

    answer: str = ""
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    escalations: int = 0
    tiers: list[int] = Field(default_factory=list)
    stop_reason: str | None = None
    confidence: float | None = None
    calls: int = 0
    error: str | None = None


class ItemResult(SystemAnswer):
    """A checked answer: one row of the results file."""

    system: str
    item_id: str
    category: Category
    split: Literal["train", "test"] = "train"
    status: Literal["ok", "error", "skipped"] = "ok"
    correct: bool = False
    check_detail: str = ""
    cached: bool = False
