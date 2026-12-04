"""LLM verifier: a second model estimates whether the chosen answer is correct."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from neuroroute.confidence.basic import combine_components
from neuroroute.executor.adapters.base import AdapterError, CompletionOptions, LLMAdapter
from neuroroute.executor.runner import RunContext
from neuroroute.planner.policy import ConfidencePolicy
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import ExecutionNode, NodeResult

VERIFIER_PROMPT = (
    "You check answers written by another assistant. Estimate the probability that the "
    "ANSWER is correct and complete for the QUESTION. Use the CONTEXT if it is given. "
    "Check facts, arithmetic and code logic carefully. Reply with JSON only: "
    '{"score": <number from 0 to 1>, "reason": "<one short sentence>"}'
)
_NUMBER = re.compile(r"\d*\.?\d+")


class AdapterSource(Protocol):
    def get(self, model: str) -> LLMAdapter: ...


@dataclass
class Verdict:
    score: float
    reason: str
    tokens_in: int
    tokens_out: int


def parse_score(text: str) -> tuple[float | None, str]:
    """Score in 0..1 from the verifier's JSON (tolerates surrounding text)."""
    try:
        data = json.loads(text[text.index("{") : text.rindex("}") + 1])
        score = float(data.get("score"))
        return max(0.0, min(1.0, score)), str(data.get("reason", ""))
    except (ValueError, TypeError, json.JSONDecodeError):
        match = _NUMBER.search(text)
        if match and 0 <= float(match.group()) <= 1:
            return float(match.group()), "unparsed verdict"
        return None, "unreadable verdict"


async def verify_answer(
    adapter: LLMAdapter,
    question: str,
    answer: str,
    context: str = "",
    *,
    reasoning_effort: str = "low",
) -> Verdict | None:
    prompt = f"QUESTION:\n{question}\n\nANSWER:\n{answer}"
    if context:
        prompt = f"CONTEXT:\n{context[:6000]}\n\n{prompt}"
    result = await adapter.complete(
        [{"role": "system", "content": VERIFIER_PROMPT}, {"role": "user", "content": prompt}],
        CompletionOptions(reasoning_effort=reasoning_effort, max_output_tokens=2000,
                          response_format={"type": "json_object"}),
    )  # fmt: skip
    score, reason = parse_score(result.text)
    if score is None:
        return None
    return Verdict(score, reason, result.tokens_in, result.tokens_out)


class LLMVerifierHandler:
    """`verifier` node with method "llm": scores the check node's answer and recombines."""

    def __init__(
        self,
        adapters: AdapterSource,
        policy: ConfidencePolicy,
        prices: PriceTable | None = None,
    ) -> None:
        self.adapters = adapters
        self.policy = policy
        self.prices = prices or default_price_table()

    def _not_decisive(self, components: dict[str, Any], threshold: float | None) -> str | None:
        """Why the verifier can be skipped, or None if its score could change the decision.

        Confidence rises monotonically with the verifier score, so the scores 0 and 1 bound
        it. If both bounds are on the same side of the threshold, the ladder stops (or
        escalates) whatever the verifier says, and the confidence without it lies between
        the bounds, so it lands on the same side.
        """
        if threshold is None:
            return None
        low = combine_components({**components, "verifier": 0.0}, self.policy)
        high = combine_components({**components, "verifier": 1.0}, self.policy)
        if (low >= threshold) != (high >= threshold):
            return None
        outcome = "stops" if low >= threshold else "escalates"
        return (
            f"not decisive: confidence would be {low:.2f}-{high:.2f} against the threshold "
            f"{threshold:.2f}, so the attempt {outcome} either way"
        )

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        check = deps[node.depends_on[0]]
        base: dict[str, Any] = {"node_id": node.id, "kind": node.kind, "model": node.model}
        if not check.ok or not check.output.strip():
            return NodeResult(**base, error=check.error or "no answer to verify")
        components = dict(check.data.get("components", {}))
        skip = self._not_decisive(components, ctx.metadata.get("threshold"))
        if skip is not None:
            return NodeResult(**base, output=check.output, confidence=check.confidence,
                              data={**check.data, "verifier_skipped": skip})  # fmt: skip
        context = "\n\n".join(r.output for r in ctx.shared.values() if r.ok and r.output)
        context = check.data.get("context_text", context)
        try:
            verdict = await verify_answer(
                self.adapters.get(node.model or ""), ctx.query, check.output, context,
                reasoning_effort=node.params.get("reasoning_effort", "low"),
            )  # fmt: skip
        except AdapterError as exc:
            verdict, failure = None, str(exc)
        else:
            failure = "" if verdict else "unreadable verdict"
        if verdict is None:  # keep the confidence computed without the verifier
            return NodeResult(**base, output=check.output, confidence=check.confidence,
                              data={**check.data, "verifier_error": failure})  # fmt: skip
        components["verifier"] = verdict.score
        confidence = combine_components(components, self.policy)
        cost = self.prices.cost(node.model or "", verdict.tokens_in, verdict.tokens_out).usd
        return NodeResult(
            **base, output=check.output, confidence=confidence, cost_usd=cost,
            tokens_in=verdict.tokens_in, tokens_out=verdict.tokens_out,
            data={**check.data, "components": components, "verifier_reason": verdict.reason},
        )  # fmt: skip
