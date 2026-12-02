"""Image input: the vision model describes what is needed to answer the user's question."""

from __future__ import annotations

import base64
from collections.abc import Mapping
from typing import Any, Protocol

from neuroroute.executor.adapters.base import CompletionOptions, LLMAdapter
from neuroroute.executor.runner import RunContext
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import Attachment, ExecutionNode, NodeResult

VISION_PROMPT = (
    "You convert an image into text for another assistant that cannot see it. "
    "Transcribe all visible text exactly, then describe the layout, numbers, charts and any "
    "details relevant to the user's question. Do not answer the question yourself."
)


class AdapterSource(Protocol):
    def get(self, model: str) -> LLMAdapter: ...


def data_url(attachment: Attachment) -> str:
    mime = attachment.content_type or "image/png"
    return f"data:{mime};base64,{base64.b64encode(attachment.data).decode()}"


def vision_messages(attachment: Attachment, question: str) -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": VISION_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": f"User question: {question}"},
                {"type": "image_url", "image_url": {"url": data_url(attachment)}},
            ],
        },
    ]


class VisionHandler:
    """Node handler for `vision` nodes; the attachment index is in `node.params`."""

    def __init__(self, adapters: AdapterSource, prices: PriceTable | None = None) -> None:
        self.adapters = adapters
        self.prices = prices or default_price_table()

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        if not node.model:
            raise ValueError("vision node has no model (set MODEL_VISION)")
        attachment: Attachment = ctx.metadata["attachments"][node.params["index"]]
        options = CompletionOptions(**node.params.get("options", {}))
        completion = await self.adapters.get(node.model).complete(
            vision_messages(attachment, ctx.query), options
        )
        cost = self.prices.cost(node.model, completion.tokens_in, completion.tokens_out)
        return NodeResult(
            node_id=node.id, kind=node.kind, model=node.model, output=completion.text,
            tokens_in=completion.tokens_in, tokens_out=completion.tokens_out, cost_usd=cost.usd,
            data={"filename": attachment.filename, "label": "Image description"},
        )  # fmt: skip
