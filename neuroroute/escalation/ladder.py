"""Escalation ladder: run tier attempts upward until confident or out of budget."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from neuroroute.analyzer.heuristics import analyze
from neuroroute.analyzer.learned import TierSuggester
from neuroroute.cache.semantic import Lookup, SemanticCache, is_cacheable
from neuroroute.config import Settings
from neuroroute.executor.adapters.base import AdapterError
from neuroroute.executor.adapters.embeddings import EmbeddingResult
from neuroroute.executor.adapters.tokens import count_tokens
from neuroroute.executor.multimodal import AttachmentConverter, Conversion
from neuroroute.executor.runner import DEADLINE_ERROR, DagRunner, NodeHandler, RunContext
from neuroroute.planner.graph_builder import CONTEXT_KINDS, build_attempt_graph, tier_model
from neuroroute.planner.policy import Policy, RoutePlan, rule_tier, select_route
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import (
    Attachment,
    AttemptSummary,
    ExecutionGraph,
    NodeKind,
    NodeResult,
    QueryProfile,
    RouteResult,
    RoutingMode,
    StopReason,
    TelemetryEvent,
)

logger = logging.getLogger(__name__)

_MESSAGE_OVERHEAD_TOKENS = 12


class RouteRecorder(Protocol):
    async def record_route(
        self, result: RouteResult, events: list[TelemetryEvent], query: str
    ) -> None: ...


class RouterConfigError(ValueError):
    """A model the plan needs is not configured."""


class EscalationLadder:
    """Analyze -> plan -> run attempt graphs from the start tier upward."""

    def __init__(
        self,
        settings: Settings,
        policy: Policy,
        handlers: Mapping[NodeKind, NodeHandler],
        *,
        prices: PriceTable | None = None,
        recorder: RouteRecorder | None = None,
        suggester: TierSuggester | None = None,
        cache: SemanticCache | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.settings = settings
        self.policy = policy
        self.handlers = dict(handlers)
        self.prices = prices or default_price_table()
        self.recorder = recorder
        self.suggester = suggester
        self.cache = cache
        self.clock = clock

    # -- planning helpers -------------------------------------------------

    def plan(self, profile: QueryProfile, mode: RoutingMode) -> RoutePlan:
        return select_route(
            profile, mode, self.policy,
            max_usd=self.settings.max_cost_per_query_usd, max_ms=self.settings.max_latency_ms,
        )  # fmt: skip

    async def _suggest_tier(
        self,
        query: str,
        profile: QueryProfile,
        result: RouteResult,
        events: list[Any],
        embedding: EmbeddingResult | None = None,
    ) -> float:
        """Let the learned router (and the LLM tie-break) pick the base tier. Returns cost."""
        assert self.suggester is not None
        heuristic = rule_tier(profile, self.policy)
        try:
            tier, source, nodes = await self.suggester.suggest(
                query, profile, heuristic, embedding=embedding,
                raise_only=self.policy.start_from_difficulty,
            )  # fmt: skip
        except AdapterError as exc:
            result.notes.append(f"learned router unavailable ({exc}); using policy rules")
            return 0.0
        profile.suggested_tier = tier
        profile.source = source  # type: ignore[assignment]
        result.nodes.extend(nodes)
        result.path.extend(n.node_id for n in nodes)
        events.extend(TelemetryEvent.from_result(result.query_id, n) for n in nodes)
        return sum(n.cost_usd for n in nodes)

    async def _convert(
        self, query: str, attachments: list[Attachment], query_id: str, events: list[Any]
    ) -> Conversion:
        vision_model = None
        if self.settings.model_vision.strip():
            vision_model = str(self.settings.model_spec("model_vision"))
        converter = AttachmentConverter(self.handlers, vision_model)
        return await converter.convert(
            query, attachments, query_id=query_id, sink=events.append,
            deadline_s=self.settings.max_latency_ms / 1000,
        )  # fmt: skip

    def context_for(self, profile: QueryProfile) -> list[str]:
        """Context nodes this query needs and this ladder can run."""
        wanted: list[str] = []
        if profile.needs_retrieval and self.settings.rag_enabled:
            wanted.append("rag")
        wanted += [t for t in ("calculator", "web_search") if t in profile.needs_tools]
        return self._available_context(wanted)

    def _available_context(self, wanted: list[str]) -> list[str]:
        """The context nodes in `wanted` that are enabled and have a handler."""
        names = []
        for name in wanted:
            kind = CONTEXT_KINDS[name][0]
            handler = self.handlers.get(kind)
            supports = getattr(handler, "supports", None)
            if (
                handler is not None
                and self.policy.context_enabled(name)
                and (supports is None or supports(name))
            ):
                names.append(name)
        return names

    def _tiers(self, plan: RoutePlan) -> list[int]:
        return [t for t in plan.tiers() if t in self.policy.tiers]

    def _prompt_tokens(self, profile: QueryProfile, query: str, extra: list[dict[str, Any]]) -> int:
        text = self.policy.prompt(profile.task_type) + query
        text += "".join(str(m.get("content", "")) for m in extra)
        return count_tokens(text) + _MESSAGE_OVERHEAD_TOKENS * (2 + len(extra))

    def estimate_cost(self, tier: int, prompt_tokens: int) -> float:
        """Expected cost of one attempt at `tier` from the price table."""
        tier_policy = self.policy.tiers[tier]
        model = tier_model(tier, self.policy, self.settings)
        per_sample = self.prices.cost(model, prompt_tokens, tier_policy.expected_output_tokens)
        return tier_policy.samples * per_sample.usd

    def _escalation_messages(self, answer: str, confidence: float) -> list[dict[str, Any]]:
        template = self.policy.prompts.get("escalation")
        if not template:
            return []
        clipped = answer[: self.policy.context_max_chars]
        return [
            {"role": "system", "content": template.format(answer=clipped, confidence=confidence)}
        ]

    # -- routing ----------------------------------------------------------

    async def _check_cache(
        self, query: str, mode: RoutingMode, result: RouteResult, events: list[Any]
    ) -> Lookup:
        assert self.cache is not None
        lookup = await self.cache.lookup(query, mode)
        node = lookup.node()
        event = TelemetryEvent.from_result(result.query_id, node)
        event.cache_hit = lookup.hit is not None
        result.nodes.append(node)
        result.path.append(node.node_id)
        events.append(event)
        return lookup

    async def _finish(
        self, result: RouteResult, events: list[TelemetryEvent], query: str, start: float
    ) -> RouteResult:
        result.total_latency_ms = (self.clock() - start) * 1000
        if self.recorder is not None:
            try:
                await self.recorder.record_route(result, events, query)
            except Exception:  # telemetry must never fail a route
                logger.exception("failed to record route telemetry")
        return result

    async def route(
        self,
        query: str,
        mode: RoutingMode = "balanced",
        attachments: list[Attachment] | None = None,
        *,
        use_cache: bool = True,
    ) -> RouteResult:
        """Route one query. Raises RouterConfigError if a needed tier model is not set.

        Attachments are converted to text first (image description, audio transcript);
        the combined text is analyzed and answered. Without attachments, the cache (if
        any) is checked first and a confident answer is stored afterwards.
        """
        start = self.clock()
        events: list[TelemetryEvent] = []
        result = RouteResult(answer="", mode=mode)
        conversion = Conversion(query=query)
        if attachments:
            conversion = await self._convert(query, attachments, result.query_id, events)
        routed_query = conversion.query
        profile = analyze(routed_query)
        for kind in conversion.kinds:
            if kind not in profile.modality:
                profile.modality.append(kind)  # type: ignore[arg-type]
        result.profile = profile
        result.notes.extend(conversion.notes)
        result.nodes.extend(conversion.results.values())
        result.path.extend(conversion.results.keys())
        pre_cost = conversion.cost_usd
        lookup: Lookup | None = None
        if self.cache is not None and use_cache and not attachments:
            lookup = await self._check_cache(routed_query, mode, result, events)
            pre_cost += lookup.cost_usd
            if lookup.hit is not None:
                hit = lookup.hit
                how = "exact match" if hit.exact else f"similarity {hit.similarity:.3f}"
                result.answer = hit.entry.answer
                result.confidence = hit.entry.confidence
                result.cache_hit = True
                result.cached_from = hit.entry.query_id
                result.stop_reason = "confident"
                result.total_cost_usd = pre_cost
                result.notes.append(
                    f"served from cache ({how}); the original route cost ${hit.entry.cost_usd:.6f}"
                )
                return await self._finish(result, events, query, start)
        # Fast lane: easy, low-risk queries go straight to tier 1 without the learned router.
        fast_lane = self.policy.fast_lane.applies(profile, mode)
        if self.suggester is not None and not fast_lane:
            pre_cost += await self._suggest_tier(
                routed_query, profile, result, events, lookup.embedding if lookup else None
            )
        plan = self.plan(profile, mode)
        result.plan = plan.summary()
        tiers = self._tiers(plan)
        for tier in tiers:  # fail fast before spending anything
            try:
                tier_model(tier, self.policy, self.settings)
            except ValueError as exc:
                raise RouterConfigError(str(exc)) from exc

        cap = plan.budget_usd  # this query's compute budget, not just the global cap
        base_tokens = self._prompt_tokens(profile, routed_query, [])
        # Tier 1 always runs; higher start tiers step down until their estimate fits.
        while tiers[0] > 1 and self.estimate_cost(tiers[0], base_tokens) > cap:
            logger.info("tier %d estimate exceeds cost cap; starting lower", tiers[0])
            tiers = [max(t for t in self.policy.tiers if t < tiers[0]), *tiers]

        runner = DagRunner(self.handlers, sink=events.append)
        spent = pre_cost
        extra: list[dict[str, Any]] = []
        context = self.context_for(profile)
        task = self.policy.task(profile.task_type)
        if task.skip_escalation_tiers:  # the starting tier always runs
            tiers = [tiers[0], *(t for t in tiers[1:] if t not in task.skip_escalation_tiers)]
        # An escalated attempt looks the facts up first when the task asks for it.
        lookup_nodes = (
            self._available_context(["web_search"])
            if task.lookup_on_escalation and "web_search" not in context
            else []
        )
        shared: dict[str, NodeResult] = {}
        best: AttemptSummary | None = None
        stop_reason: StopReason | None = None

        for index, tier in enumerate(tiers):
            remaining_ms = plan.budget_ms - (self.clock() - start) * 1000
            if index > 0:
                if remaining_ms < self.policy.min_attempt_ms:
                    stop_reason = "budget_latency"
                    break
                estimate = self.estimate_cost(
                    tier, self._prompt_tokens(profile, routed_query, extra)
                )
                if spent + estimate > cap:
                    stop_reason = "budget_cost"
                    break

            first = index == 0
            pre = context if first else (lookup_nodes or None)
            graph = build_attempt_graph(
                tier, profile, self.policy, self.settings, pre,
                verify=True if plan.verify_all else None,
                options=(
                    self.policy.fast_lane.options_for(profile)
                    if plan.fast_lane and tier == 1 else None
                ),
            )  # fmt: skip
            ctx = RunContext(
                query_id=result.query_id, query=routed_query, extra_messages=extra,
                metadata={"mode": mode, "tier": tier, "threshold": plan.threshold},
                shared=dict(shared),
            )  # fmt: skip
            attempt_start = self.clock()
            node_results = await runner.run(graph, ctx, deadline_s=max(remaining_ms, 0) / 1000)
            attempt, fallback_note = self._summarize(tier, graph, node_results)
            if fallback_note:
                result.notes.append(fallback_note)
            attempt.latency_ms = (self.clock() - attempt_start) * 1000
            if first:
                shared = {name: node_results[name] for name in context if name in node_results}
            elif lookup_nodes:  # the lookup runs once; later attempts reuse it
                shared.update({n: node_results[n] for n in lookup_nodes if n in node_results})
                lookup_nodes = []
            spent += attempt.cost_usd
            result.attempts.append(attempt)
            result.nodes.extend(node_results.values())
            result.path.extend(node_results.keys())

            if attempt.error is None and attempt.answer.strip():
                best = attempt
                extra = self._escalation_messages(attempt.answer, attempt.confidence)
                if fallback_note:  # cut off by the latency cap: never reported as confident
                    stop_reason = "budget_latency"
                    break
                if attempt.confidence >= plan.threshold:
                    stop_reason = "confident"
                    break
        else:
            stop_reason = "max_tier"

        if best is None:
            stop_reason = "error"
        result.answer = best.answer if best else ""
        result.confidence = best.confidence if best else 0.0
        result.escalations = max(0, len(result.attempts) - 1)
        result.total_cost_usd = spent
        result.stop_reason = stop_reason or "max_tier"
        if lookup is not None and self.cache is not None and is_cacheable(result, profile):
            await self.cache.store(routed_query, mode, result, lookup.vector)
        return await self._finish(result, events, query, start)

    @staticmethod
    def _deadline_fallback(
        tier: int, graph: ExecutionGraph, results: dict[str, NodeResult], output_id: str
    ) -> tuple[NodeResult, float] | None:
        """The best answer an attempt already has when its output node was cut off:
        the self-consistency check (scored), else the first finished sample (unscored)."""
        check_id = f"t{tier}_check"
        check = results.get(check_id) if check_id != output_id else None
        if check is not None and check.ok and check.output.strip():
            return check, check.confidence or 0.0
        for node in graph.nodes:
            sample = results.get(node.id)
            if node.kind is NodeKind.LLM and sample and sample.ok and sample.output.strip():
                return sample, 0.0
        return None

    @classmethod
    def _summarize(
        cls, tier: int, graph: ExecutionGraph, results: dict[str, NodeResult]
    ) -> tuple[AttemptSummary, str | None]:
        """The attempt's answer and, if it came from a fallback, a note saying so."""
        output_id = graph.output_node or graph.nodes[-1].id
        check = results[output_id]
        answer, confidence, error, note = check.output, check.confidence or 0.0, check.error, None
        if check.error == DEADLINE_ERROR:
            fallback = cls._deadline_fallback(tier, graph, results, output_id)
            if fallback is not None:
                node, confidence = fallback
                answer, error = node.output, None
                scored = "" if node.kind is NodeKind.VERIFIER else ", unscored"
                note = (
                    f"latency cap reached during {output_id}; answer taken from "
                    f"{node.node_id}{scored}"
                )
        models = [r.model for r in results.values() if r.kind is NodeKind.LLM and r.model]
        summary = AttemptSummary(
            tier=tier,
            model=models[0] if models else "",
            graph=graph,
            node_ids=list(results.keys()),
            answer=answer,
            confidence=confidence,
            cost_usd=sum(r.cost_usd for r in results.values()),
            error=error,
        )
        return summary, note
