"""Fixed pipelines that NeuroRoute is compared against.

All baselines use the same task-type system prompts as NeuroRoute (picked by the
same heuristic analyzer), so differences come from routing, not from prompt wording.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Protocol

from benchmark.retrieval import Retriever
from benchmark.schema import BenchItem, SystemAnswer
from neuroroute.analyzer.heuristics import analyze
from neuroroute.executor.adapters.base import CompletionOptions, LLMAdapter
from neuroroute.executor.multimodal import AttachmentConverter
from neuroroute.planner.policy import Policy
from neuroroute.telemetry.cost import PriceTable, default_price_table

VERIFIER_SYSTEM = (
    "You review an answer for correctness and completeness. Reply with JSON only: "
    '{"approve": true or false, "feedback": "<what is wrong, empty if approved>"}'
)
REVISE_TEMPLATE = (
    "A reviewer rejected your previous answer with this feedback:\n{feedback}\n\n"
    "Previous answer:\n{answer}\n\nGive a corrected, complete answer."
)


class AdapterSource(Protocol):
    def get(self, model: str) -> LLMAdapter: ...


class Usage:
    """Accumulates cost and call count across the calls of one answer."""

    def __init__(self, prices: PriceTable) -> None:
        self.prices = prices
        self.cost_usd = 0.0
        self.calls = 0

    def add(self, model: str, tokens_in: int, tokens_out: int, cached: int = 0) -> None:
        self.cost_usd += self.prices.cost(model, tokens_in, tokens_out, cached).usd
        self.calls += 1


class FixedTierBaseline:
    """Every query goes to one tier's model, once."""

    def __init__(
        self,
        name: str,
        tier: int,
        model: str,
        adapters: AdapterSource,
        policy: Policy,
        prices: PriceTable | None = None,
        converter: AttachmentConverter | None = None,
    ) -> None:
        self.name = name
        self.tier = tier
        self.model = model
        self.adapters = adapters
        self.policy = policy
        self.prices = prices or default_price_table()
        self.converter = converter

    def config(self) -> dict[str, Any]:
        return {
            "type": "fixed", "tier": self.tier, "model": self.model,
            "options": self.policy.tiers[self.tier].options,
        }  # fmt: skip

    def cache_tag(self, item: BenchItem) -> str:
        """Hash of the system prompt this item gets, so the response cache is invalidated
        only for items whose prompt changed (the prompts dict is not in `config`)."""
        prompt = self._system_prompt(item.query)
        return hashlib.sha256(prompt.encode()).hexdigest()[:12]

    def _options(self) -> CompletionOptions:
        return CompletionOptions(**self.policy.tiers[self.tier].options)

    def _system_prompt(self, query: str) -> str:
        return self.policy.prompt(analyze(query).task_type)

    async def _prepare(self, item: BenchItem, usage: Usage) -> str:
        """The query text, with image descriptions / transcripts added for media items."""
        if not item.attachments or self.converter is None:
            return item.query
        from benchmark.systems import load_attachments

        conversion = await self.converter.convert(item.query, load_attachments(item))
        usage.cost_usd += conversion.cost_usd
        usage.calls += sum(1 for r in conversion.results.values() if r.cost_usd > 0)
        return conversion.query

    async def _call(self, messages: list[dict[str, Any]], usage: Usage) -> tuple[str, str | None]:
        result = await self.adapters.get(self.model).complete(messages, self._options())
        usage.add(self.model, result.tokens_in, result.tokens_out, result.cached_tokens_in)
        return result.text, result.finish_reason

    async def answer(self, item: BenchItem) -> SystemAnswer:
        start = time.perf_counter()
        usage = Usage(self.prices)
        query = await self._prepare(item, usage)
        messages = [
            {"role": "system", "content": self._system_prompt(query)},
            {"role": "user", "content": query},
        ]
        text, _ = await self._call(messages, usage)
        return SystemAnswer(
            answer=text, cost_usd=usage.cost_usd, calls=usage.calls, tiers=[self.tier],
            latency_ms=(time.perf_counter() - start) * 1000,
        )  # fmt: skip


class FixedLargeFullBaseline(FixedTierBaseline):
    """Always: retrieve context -> tier 3 answer -> verifier -> one revision if rejected."""

    def __init__(
        self,
        name: str,
        model: str,
        verifier_model: str,
        adapters: AdapterSource,
        policy: Policy,
        retriever: Retriever,
        *,
        top_k: int = 4,
        prices: PriceTable | None = None,
        converter: AttachmentConverter | None = None,
    ) -> None:
        super().__init__(name, 3, model, adapters, policy, prices, converter)
        self.verifier_model = verifier_model
        self.retriever = retriever
        self.top_k = top_k

    def config(self) -> dict[str, Any]:
        return {
            "type": "fixed_full", "tier": 3, "model": self.model,
            "verifier": self.verifier_model, "top_k": self.top_k,
            "embedder": self.retriever.embedder.model_ref,
            "options": self.policy.tiers[3].options,
        }  # fmt: skip

    async def _verify(self, item: BenchItem, answer: str, usage: Usage) -> tuple[bool, str]:
        adapter = self.adapters.get(self.verifier_model)
        result = await adapter.complete(
            [
                {"role": "system", "content": VERIFIER_SYSTEM},
                {"role": "user", "content": f"QUESTION:\n{item.query}\n\nANSWER:\n{answer}"},
            ],
            CompletionOptions(reasoning_effort="low", max_output_tokens=2000,
                              response_format={"type": "json_object"}),
        )  # fmt: skip
        usage.add(self.verifier_model, result.tokens_in, result.tokens_out)
        try:
            data = json.loads(result.text[result.text.index("{") : result.text.rindex("}") + 1])
        except (ValueError, json.JSONDecodeError):
            return True, ""  # unreadable verdict: keep the answer
        return bool(data.get("approve", True)), str(data.get("feedback", ""))

    async def answer(self, item: BenchItem) -> SystemAnswer:
        start = time.perf_counter()
        usage = Usage(self.prices)
        query = await self._prepare(item, usage)
        hits, query_tokens = await self.retriever.search(query, self.top_k)
        usage.cost_usd += self.prices.cost(self.retriever.embedder.model_ref, query_tokens, 0).usd
        context = "\n\n---\n\n".join(f"[{c.source}]\n{c.text}" for c, _ in hits)
        system = (
            f"{self._system_prompt(query)}\n\nThe following documentation excerpts may help. "
            f"Use them only if they are relevant to the question.\n\n{context}"
        )
        messages = [{"role": "system", "content": system}, {"role": "user", "content": query}]
        text, _ = await self._call(messages, usage)
        approved, feedback = await self._verify(item, text, usage)
        tiers = [3]
        if not approved:
            revise = REVISE_TEMPLATE.format(feedback=feedback or "(none)", answer=text)
            text, _ = await self._call([*messages, {"role": "user", "content": revise}], usage)
            tiers.append(3)
        return SystemAnswer(
            answer=text, cost_usd=usage.cost_usd, calls=usage.calls, tiers=tiers,
            latency_ms=(time.perf_counter() - start) * 1000,
            stop_reason="approved" if approved else "revised",
        )  # fmt: skip
