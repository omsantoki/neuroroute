"""Node handlers for the DAG runner: model samples and the self-consistency check."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from neuroroute.confidence.basic import combine_components, score_samples
from neuroroute.confidence.hard_checks import run_hard_checks
from neuroroute.executor.adapters.base import CompletionOptions, LLMAdapter
from neuroroute.executor.adapters.embeddings import Embedder
from neuroroute.executor.runner import NodeHandler, RunContext
from neuroroute.planner.policy import ConfidencePolicy
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import ExecutionNode, NodeKind, NodeResult


class AdapterSource(Protocol):
    def get(self, model: str) -> LLMAdapter: ...


CONTEXT_KINDS = (NodeKind.RAG, NodeKind.TOOL)


def context_results(ctx: RunContext, deps: Mapping[str, NodeResult]) -> list[NodeResult]:
    """Successful retrieval/tool results: this graph's deps first, then reused ones."""
    found = {k: r for k, r in ctx.shared.items() if r.kind in CONTEXT_KINDS}
    found.update({k: r for k, r in deps.items() if r.kind in CONTEXT_KINDS})
    return [r for r in found.values() if r.ok and r.output.strip()]


def build_messages(
    node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult] | None = None
) -> list[dict[str, Any]]:
    """System prompt, context from retrieval/tools, escalation context, then the query."""
    messages: list[dict[str, Any]] = []
    system_prompt = node.params.get("system_prompt")
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    for result in context_results(ctx, deps or {}):
        label = result.data.get("context_label") or result.node_id
        messages.append({"role": "system", "content": f"{label}:\n\n{result.output}"})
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
        completion = await adapter.complete(build_messages(node, ctx, deps), options)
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
        samples = [deps[d] for d in node.depends_on if deps[d].kind is NodeKind.LLM]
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
        task_type = node.params.get("task_type", "chat")
        context = context_results(ctx, deps)
        calculator = next((r for r in context if r.data.get("tool") == "calculator"), None)
        rag = next((r for r in context if r.kind is NodeKind.RAG), None)
        excerpts = [h["text"] for h in rag.data.get("hits", [])] if rag else []
        checks = []
        if chosen is not None:
            checks = await run_hard_checks(
                task_type, ctx.query, chosen.output,
                calculator_value=calculator.data.get("numeric") if calculator else None,
                excerpts=excerpts,
            )  # fmt: skip
        components = {
            "agreement": report.agreement if report.usable_samples >= 2 else None,
            "prior": float(node.params.get("prior", 0.5)),
            "format": report.format_score,
            "retrieval": rag.data.get("top_score") if rag else None,
            "hard_checks": [c.as_dict() for c in checks],
        }
        confidence = combine_components(components, self.policy) if chosen else 0.0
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
            confidence=confidence,
            data={
                **report.details(),
                "components": components,
                "chosen_node": chosen.node_id if chosen else None,
                "sample_errors": errors,
                "context_text": "\n\n".join(r.output for r in context),
            },
            error=None if chosen else "no usable sample: " + "; ".join(errors or ["empty"]),
        )


class VerifierNodeHandler:
    """Dispatches `verifier` nodes by `params["method"]` (self_consistency or llm)."""

    def __init__(self, check: NodeHandler, llm: NodeHandler | None = None) -> None:
        self.handlers: dict[str, NodeHandler] = {"self_consistency": check}
        if llm is not None:
            self.handlers["llm"] = llm

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        method = node.params.get("method", "self_consistency")
        handler = self.handlers.get(method)
        if handler is None:
            raise ValueError(f"no verifier handler for method '{method}'")
        return await handler(node, ctx, deps)
