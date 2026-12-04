"""Test doubles for adapters and embedders. Nothing here touches the network."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from neuroroute.executor.adapters.base import (
    AdapterError,
    CompletionOptions,
    LLMAdapter,
    Message,
    RawCompletion,
)
from neuroroute.executor.adapters.embeddings import Embedder

Reply = str | Exception | Callable[[list[Message]], str]


class FakeAdapter(LLMAdapter):
    """Returns scripted replies in order (the last one repeats); records every call."""

    provider = "openai"

    def __init__(
        self,
        model: str,
        replies: list[Reply],
        *,
        delay_s: float = 0.0,
        tokens: tuple[int, int] = (100, 50),
    ) -> None:
        super().__init__(model, max_attempts=1, timeout_s=5)
        self.replies = list(replies)
        self.delay_s = delay_s
        self.tokens = tokens
        self.calls: list[list[Message]] = []
        self.options: list[CompletionOptions] = []

    async def _complete(self, messages: list[Message], options: CompletionOptions) -> RawCompletion:
        self.calls.append(messages)
        self.options.append(options)
        reply = self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if isinstance(reply, Exception):
            raise reply
        text = reply(messages) if callable(reply) else reply
        return RawCompletion(
            text=text, tokens_in=self.tokens[0], tokens_out=self.tokens[1], finish_reason="stop"
        )


class FakeAdapters:
    """AdapterSource keyed by `provider:model-id`."""

    def __init__(self, adapters: dict[str, FakeAdapter]) -> None:
        self.adapters = adapters

    def get(self, model: str) -> LLMAdapter:
        return self.adapters[model]


class FakeEmbedder(Embedder):
    """Maps known texts to fixed vectors; unknown texts get a default vector."""

    provider = "openai"

    def __init__(
        self,
        vectors: dict[str, list[float]] | None = None,
        *,
        default: list[float] | None = None,
        fail: bool = False,
    ) -> None:
        super().__init__("text-embedding-3-small")
        self.vectors = vectors or {}
        self.default = default or [1.0, 0.0]
        self.fail = fail
        self.calls = 0

    async def _embed(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        self.calls += 1
        if self.fail:
            raise AdapterError("embedding down", provider="openai")
        return [self.vectors.get(t, self.default) for t in texts], 10 * len(texts)


def last_user_and_system(messages: list[Message]) -> dict[str, Any]:
    return {
        "system": [m["content"] for m in messages if m["role"] == "system"],
        "user": [m["content"] for m in messages if m["role"] == "user"],
    }


def make_pdf(*pages: str) -> bytes:
    """A minimal valid PDF with one line of Helvetica text per page ("" = blank page)."""
    objects: list[bytes] = []
    kids = []
    font_id = 3 + 2 * len(pages)
    for index, text in enumerate(pages):
        page_id, content_id = 3 + 2 * index, 4 + 2 * index
        kids.append(f"{page_id} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode() if text else b""
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    header = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode(),
    ]
    objects = header + objects + [b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref,
    )  # fmt: skip
    return bytes(out)


def mechanics_policy(**kwargs: Any) -> Any:
    """The bundled policy without per-query budgets, the fast lane or task policies, for
    tests of the ladder's mechanics (the global caps apply, every query uses the learned
    router and the full tier ladder)."""
    from neuroroute.planner.policy import BudgetPolicy, FastLanePolicy, load_policy

    policy = load_policy(**kwargs)
    return policy.model_copy(
        update={"budgets": BudgetPolicy(), "fast_lane": FastLanePolicy(), "tasks": {}}
    )
