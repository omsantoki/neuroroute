"""Node handlers for the DAG runner: model samples and the self-consistency check."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from neuroroute.confidence.basic import score_samples
from neuroroute.executor.adapters.base import CompletionOptions, LLMAdapter
from neuroroute.executor.adapters.embeddings import Embedder
from neuroroute.executor.runner import RunContext
from neuroroute.planner.policy import ConfidencePolicy
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import ExecutionNode, NodeResult


class AdapterSource(Protocol):
    def get(self, model: str) -> LLMAdapter: ...


def build_messages(node: ExecutionNode, ctx: RunContext) -> list[dict[str, Any]]:
    """System prompt, then any escalation context, then the user's query."""
    messages: list[dict[str, Any]] = []
    system_prompt = node.params.get("system_prompt")
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(ctx.extra_messages)
    messages.append({"role": "user", "content": ctx.query})
    return messages


class LLMNodeHandler:
    """Runs one model sample through the adapter for `node.model`."""

    def __init__(self, adapters: AdapterSource, prices: PriceTable | None = None) -> None:
        self.adapters = adapters
        self.prices = prices or default_price_table()

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        if not node.model:
            raise ValueError(f"node '{node.id}' has no model")
        adapter = self.adapters.get(node.model)
        options = CompletionOptions(**node.params.get("options", {}))
        completion = await adapter.complete(build_messages(node, ctx), options)
        cost = self.prices.cost(
            node.model, completion.tokens_in, completion.tokens_out, completion.cached_tokens_in
        )
        return NodeResult(
            node_id=node.id,
            kind=node.kind,
            model=node.model,
            output=completion.text,
            tokens_in=completion.tokens_in,
            tokens_out=completion.tokens_out,
            cost_usd=cost.usd,
            latency_ms=completion.latency_ms,
            data={
                "finish_reason": completion.finish_reason,
                "attempts": completion.attempts,
                "usage_estimated": completion.usage_estimated,
                "priced": cost.priced,
            },
        )


class SelfConsistencyHandler:
    """Scores the samples a check node depends on and picks the answer."""

    def __init__(
        self,
        policy: ConfidencePolicy,
        embedder: Embedder | None = None,
        prices: PriceTable | None = None,
    ) -> None:
        self.policy = policy
        self.embedder = embedder
        self.prices = prices or default_price_table()

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        samples = [deps[dep_id] for dep_id in node.depends_on]
        texts = [s.output if s.ok and s.output.strip() else None for s in samples]
        reasons = [s.data.get("finish_reason") for s in samples]
        report = await score_samples(
            texts,
            task_type=node.params.get("task_type", "chat"),
            prior=float(node.params.get("prior", 0.5)),
            policy=self.policy,
            embedder=self.embedder,
            finish_reasons=reasons,
        )
        chosen = samples[report.chosen_index] if report.chosen_index is not None else None
        cost = 0.0
        if report.embedding_model and report.embedding_tokens:
            cost = self.prices.cost(report.embedding_model, report.embedding_tokens, 0).usd
        errors = [f"{s.node_id}: {s.error}" for s in samples if s.error]
        return NodeResult(
            node_id=node.id,
            kind=node.kind,
            model=report.embedding_model,
            output=chosen.output if chosen else "",
            tokens_in=report.embedding_tokens,
            cost_usd=cost,
            confidence=report.score,
            data={
                **report.details(),
                "chosen_node": chosen.node_id if chosen else None,
                "sample_errors": errors,
            },
            error=None if chosen else "no usable sample: " + "; ".join(errors or ["empty"]),
        )
