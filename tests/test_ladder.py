from __future__ import annotations

import pytest

from neuroroute.config import Settings
from neuroroute.escalation.ladder import EscalationLadder, RouterConfigError
from neuroroute.executor.nodes import LLMNodeHandler, SelfConsistencyHandler
from neuroroute.planner.policy import load_policy
from neuroroute.telemetry.cost import ModelPrice, PriceTable
from neuroroute.telemetry.store import MemoryTelemetryStore
from neuroroute.types import NodeKind
from tests.conftest import FAKE_KEY
from tests.fakes import (
    FakeAdapter,
    FakeAdapters,
    FakeEmbedder,
    last_user_and_system,
    mechanics_policy,
)

T1, T2, T3 = "openai:tier1-model", "openai:tier2-model", "openai:tier3-model"
PRICES = PriceTable(
    {
        "tier1-model": ModelPrice(input=0.05, output=0.40),
        "tier2-model": ModelPrice(input=0.25, output=2.00),
        "tier3-model": ModelPrice(input=5.00, output=30.00),
    }
)
EASY = "Who wrote Hamlet?"


def make_settings(**overrides) -> Settings:
    values = dict(
        _env_file=None, openai_api_key=FAKE_KEY,
        model_tier1=T1, model_tier2=T2, model_tier3=T3,
    )  # fmt: skip
    values.update(overrides)
    return Settings(**values)


def make_ladder(adapters: dict[str, FakeAdapter], *, settings: Settings | None = None, **kw):
    policy = mechanics_policy()
    store = MemoryTelemetryStore()
    handlers = {
        NodeKind.LLM: LLMNodeHandler(FakeAdapters(adapters), PRICES),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, FakeEmbedder(), PRICES),
    }
    ladder = EscalationLadder(
        settings or make_settings(), policy, handlers, prices=PRICES, recorder=store, **kw
    )
    return ladder, store


def adapters(t1: list, t2: list | None = None, t3: list | None = None, **kw):
    return {
        T1: FakeAdapter("tier1-model", t1, **kw),
        T2: FakeAdapter("tier2-model", t2 or ["tier two answer"], **kw),
        T3: FakeAdapter("tier3-model", t3 or ["tier three answer"], **kw),
    }


async def test_stops_when_confident_at_tier1() -> None:
    fakes = adapters(["William Shakespeare", "Shakespeare"])
    ladder, store = make_ladder(fakes)
    result = await ladder.route(EASY)
    assert result.stop_reason == "confident"
    assert result.escalations == 0
    assert result.answer == "William Shakespeare"
    assert result.path == ["t1_s1", "t1_s2", "t1_check"]
    assert fakes[T2].calls == [] and fakes[T3].calls == []
    assert result.total_cost_usd == pytest.approx(sum(n.cost_usd for n in result.nodes))
    assert result.total_cost_usd > 0
    assert len(store.events) == 3 and store.queries[0]["query_id"] == result.query_id


async def test_low_confidence_escalates_to_tier2() -> None:
    fakes = adapters(["Final answer: 41", "Final answer: 42"], ["Final answer: 42"])
    ladder, _ = make_ladder(fakes)
    result = await ladder.route("What is 6 times 7?")
    assert result.escalations == 1
    assert result.stop_reason == "confident"
    assert result.answer == "Final answer: 42"
    assert [a.tier for a in result.attempts] == [1, 2]
    assert result.attempts[0].confidence < 0.7 <= result.attempts[1].confidence


async def test_previous_attempt_is_passed_as_context() -> None:
    fakes = adapters(["Final answer: 41", "Final answer: 40"], ["Final answer: 42"])
    ladder, _ = make_ladder(fakes)
    await ladder.route("What is 6 times 7?")
    tier2_system = " ".join(m["content"] for m in fakes[T2].calls[0] if m["role"] == "system")
    assert "Final answer: 41" in tier2_system
    assert fakes[T2].calls[0][-1] == {"role": "user", "content": "What is 6 times 7?"}
    assert all(m["role"] != "system" or "previous attempt" not in m["content"].lower()
               for m in fakes[T1].calls[0])  # fmt: skip


async def test_top_tier_reached() -> None:
    fakes = adapters(["Final answer: 1", "Final answer: 2"], ["Final answer: 3", "Final answer: 4"],
                     ["I'm sorry, but I can't help with that."])  # fmt: skip
    ladder, _ = make_ladder(fakes)
    result = await ladder.route("What is 6 times 7?")
    assert result.stop_reason == "max_tier"
    assert [a.tier for a in result.attempts] == [1, 2, 3]
    assert result.answer.startswith("I'm sorry")
    assert result.escalations == 2


async def test_cost_cap_blocks_escalation() -> None:
    fakes = adapters(["Final answer: 41", "Final answer: 42"])
    # Tier 2 estimate: 2 samples x ~1000 output tokens x $2/1M = ~$0.004 > cap.
    ladder, _ = make_ladder(fakes, settings=make_settings(max_cost_per_query_usd=0.001))
    result = await ladder.route("What is 6 times 7?")
    assert result.stop_reason == "budget_cost"
    assert [a.tier for a in result.attempts] == [1]
    assert result.answer == "Final answer: 41"
    assert fakes[T2].calls == []
    assert result.total_cost_usd <= 0.001


async def test_start_tier_lowered_to_fit_cap() -> None:
    fakes = adapters(["x"], ["a"], ["b"])
    ladder, _ = make_ladder(fakes, settings=make_settings(max_cost_per_query_usd=0.001))
    hard = "Prove that there are infinitely many primes and derive the bound."
    result = await ladder.route(hard, mode="balanced")
    assert result.attempts[0].tier == 1
    assert fakes[T3].calls == []


async def test_latency_cap_blocks_escalation() -> None:
    fakes = adapters(["Final answer: 41", "Final answer: 42"], delay_s=0.05)
    settings = make_settings(max_latency_ms=1600)  # leaves < min_attempt_ms after tier 1
    ladder, _ = make_ladder(fakes, settings=settings)
    ladder.policy = ladder.policy.model_copy(update={"min_attempt_ms": 1580})
    result = await ladder.route("What is 6 times 7?")
    assert result.stop_reason == "budget_latency"
    assert fakes[T2].calls == []


async def test_failed_tier1_escalates() -> None:
    from neuroroute.executor.adapters.base import AdapterError

    fakes = adapters([AdapterError("bad request")], ["Shakespeare", "William Shakespeare"])
    ladder, _ = make_ladder(fakes)
    result = await ladder.route(EASY)
    assert result.attempts[0].error is not None
    assert result.answer == "Shakespeare"
    assert result.stop_reason == "confident"


async def test_all_attempts_fail() -> None:
    from neuroroute.executor.adapters.base import AdapterError

    err = AdapterError("down")
    ladder, store = make_ladder(adapters([err], [err], [err]))
    result = await ladder.route(EASY)
    assert result.stop_reason == "error"
    assert result.answer == ""
    assert len(result.attempts) == 3
    assert store.queries[0]["stop_reason"] == "error"


async def test_best_mode_starts_higher() -> None:
    fakes = adapters(["x"], ["Shakespeare", "Shakespeare"])
    ladder, _ = make_ladder(fakes)
    result = await ladder.route(EASY, mode="best")
    assert result.attempts[0].tier == 2
    assert fakes[T1].calls == []


async def test_missing_tier_model_raises_config_error() -> None:
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1=T1)
    ladder, _ = make_ladder(adapters(["x"]), settings=settings)
    with pytest.raises(RouterConfigError, match="MODEL_TIER2"):
        await ladder.route(EASY)


async def test_tier_options_reach_adapter() -> None:
    fakes = adapters(["Shakespeare", "Shakespeare"])
    ladder, _ = make_ladder(fakes)
    await ladder.route(EASY)
    assert fakes[T1].options[0].reasoning_effort == "low"


def verified_ladder(samples: list, *, verifier_delay_s: float = 0.0, **settings_kw):
    """Ladder whose tier 1 attempt ends with an LLM verifier node."""
    from neuroroute.confidence.verifier import LLMVerifierHandler
    from neuroroute.executor.nodes import VerifierNodeHandler

    policy = load_policy()
    verifier = FakeAdapter("verifier-model", ['{"score": 0.9, "reason": "ok"}'],
                           delay_s=verifier_delay_s)  # fmt: skip
    fakes = adapters(samples)
    handlers = {
        NodeKind.LLM: LLMNodeHandler(FakeAdapters(fakes), PRICES),
        NodeKind.VERIFIER: VerifierNodeHandler(
            SelfConsistencyHandler(policy.confidence, FakeEmbedder(), PRICES),
            LLMVerifierHandler(FakeAdapters({"openai:verifier-model": verifier}),
                               policy.confidence, PRICES),
        ),
    }  # fmt: skip
    settings = make_settings(model_verifier="openai:verifier-model", **settings_kw)
    ladder = EscalationLadder(settings, policy, handlers, prices=PRICES)
    return ladder, fakes, verifier


async def test_verifier_skipped_in_cheap_mode_when_samples_agree() -> None:
    ladder, _, verifier = verified_ladder(["William Shakespeare", "William Shakespeare"])
    result = await ladder.route(EASY, "cheap")
    assert verifier.calls == [] and result.stop_reason == "confident"
    verify = next(n for n in result.nodes if n.node_id == "t1_verify")
    assert "verifier_skipped" in verify.data and verify.cost_usd == 0


async def test_verifier_runs_in_balanced_mode() -> None:
    ladder, _, verifier = verified_ladder(["William Shakespeare", "William Shakespeare"])
    result = await ladder.route(EASY, "balanced")
    assert len(verifier.calls) == 1
    verify = next(n for n in result.nodes if n.node_id == "t1_verify")
    assert "verifier_skipped" not in verify.data


async def test_latency_cap_keeps_the_checked_answer() -> None:
    ladder, _, _ = verified_ladder(["William Shakespeare", "William Shakespeare"],
                                   verifier_delay_s=2.0, max_latency_ms=400)  # fmt: skip
    result = await ladder.route(EASY, "balanced")
    assert result.answer == "William Shakespeare"
    assert result.stop_reason == "budget_latency" and result.escalations == 0
    assert result.confidence > 0
    assert any("latency cap reached during t1_verify" in n and "t1_check" in n
               for n in result.notes)  # fmt: skip
    verify = next(n for n in result.nodes if n.node_id == "t1_verify")
    assert verify.error == "deadline exceeded"


async def test_latency_cap_with_no_finished_sample_has_no_answer() -> None:
    fakes = adapters(["slow"], delay_s=2.0)
    ladder, _ = make_ladder(fakes, settings=make_settings(max_latency_ms=300))
    result = await ladder.route(EASY)
    assert result.answer == "" and result.stop_reason == "error"


async def test_latency_cap_falls_back_to_a_finished_sample() -> None:
    import asyncio

    class SecondCallSlow(FakeAdapter):
        async def _complete(self, messages, options):
            if self.calls:  # the second sample hangs past the deadline
                await asyncio.sleep(2.0)
            return await super()._complete(messages, options)

    fakes = adapters(["William Shakespeare"])
    fakes[T1] = SecondCallSlow("tier1-model", ["William Shakespeare"])
    ladder, _ = make_ladder(fakes, settings=make_settings(max_latency_ms=400))
    result = await ladder.route(EASY)
    assert result.answer == "William Shakespeare" and result.confidence == 0.0
    assert result.stop_reason == "budget_latency"
    assert any("answer taken from t1_s1, unscored" in n for n in result.notes)


def make_real_ladder(fakes: dict[str, FakeAdapter], **kw):
    """Ladder with the bundled policy: per-query budgets, risk and fast lane on."""
    ladder, store = make_ladder(fakes, **kw)
    ladder.policy = load_policy()
    return ladder, store


async def test_plan_is_reported() -> None:
    ladder, _ = make_real_ladder(adapters(["William Shakespeare", "Shakespeare"]))
    result = await ladder.route(EASY)
    assert result.plan is not None
    # "Who wrote Hamlet?" is factual: the factual task floor sets its budget.
    factual = ladder.policy.task(result.profile.task_type)
    assert result.plan.start_tier == 1 and result.plan.budget_usd == factual.min_budget_usd
    assert result.plan.risk == "low"


class NeverCalled:
    async def suggest(self, *args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("fast lane must skip the learned router")


async def test_fast_lane_skips_router_and_keeps_factual_effort() -> None:
    fakes = adapters(["William Shakespeare", "Shakespeare"])
    ladder, _ = make_real_ladder(fakes, suggester=NeverCalled())
    result = await ladder.route(EASY)
    assert result.plan is not None and result.plan.fast_lane
    assert all(o.reasoning_effort == "low" for o in fakes[T1].options)


async def test_fast_lane_chat_uses_minimal_reasoning() -> None:
    fakes = adapters(["Hello! How can I help?", "Hi! How can I help?"])
    ladder, _ = make_real_ladder(fakes, suggester=NeverCalled())
    result = await ladder.route("Hi there!")
    assert result.plan is not None and result.plan.fast_lane
    assert all(o.reasoning_effort == "minimal" for o in fakes[T1].options)


async def test_plan_budget_blocks_escalation() -> None:
    # Difficulty-1 budget in balanced mode is $0.006; tier 3 alone is estimated above it.
    fakes = adapters(["Final answer: 1", "Final answer: 2"], ["Final answer: 3", "Final answer: 4"])
    ladder, _ = make_real_ladder(fakes)
    result = await ladder.route("What is 6 times 7?")
    assert result.stop_reason == "budget_cost"
    assert [a.tier for a in result.attempts] == [1, 2]


async def test_high_risk_starts_at_tier2_with_verifier() -> None:
    fakes = adapters(["unused"], ["Take at most 1200 mg a day.", "At most 1200 mg a day."])
    verifier_model = "openai:verifier-model"
    fakes[verifier_model] = FakeAdapter("verifier-model", ['{"score": 0.95, "reason": "ok"}'] * 4)
    settings = make_settings(model_verifier=verifier_model)
    ladder, _ = make_real_ladder(fakes, settings=settings)
    result = await ladder.route("What is the maximum safe dose of ibuprofen per day?")
    assert result.plan is not None and result.plan.risk == "high" and result.plan.verify_all
    assert result.attempts[0].tier == 2
    assert "t2_verify" in result.attempts[0].node_ids
    assert fakes[T1].calls == []


class FixedTier:
    """Learned-router stand-in that always suggests one tier and records its calls."""

    def __init__(self, tier: int) -> None:
        self.tier = tier
        self.calls: list[str] = []

    async def suggest(self, query, profile, heuristic_tier, **kwargs):
        self.calls.append(query)
        return self.tier, "learned", []


UNMATCHED = "Design a multi-region distributed rate limiter with exactly-once semantics"


async def test_unmatched_query_goes_through_the_router_with_the_default_prompt() -> None:
    fakes = adapters(["Use a token bucket per region.", "Use a token bucket per region."])
    router = FixedTier(1)
    ladder, _ = make_real_ladder(fakes, suggester=router)
    result = await ladder.route(UNMATCHED)
    assert router.calls == [UNMATCHED]
    assert result.plan is not None and not result.plan.fast_lane
    assert result.plan.budget_usd == ladder.policy.unmatched.min_budget_usd
    system = last_user_and_system(fakes[T1].calls[0])["system"]
    assert system == [ladder.policy.prompts["default"]]
    assert all(o.reasoning_effort == "low" for o in fakes[T1].options)


async def test_unmatched_query_can_escalate_to_tier3() -> None:
    # Tier 1 and tier 2 disagree with themselves; the $0.04 floor leaves room for tier 3.
    fakes = adapters(["Final answer: 1", "Final answer: 2"], ["Final answer: 3", "Final answer: 4"])
    ladder, _ = make_real_ladder(fakes, suggester=FixedTier(1))
    result = await ladder.route(UNMATCHED)
    assert [a.tier for a in result.attempts] == [1, 2, 3]


async def test_learned_tier3_is_not_stepped_down_on_an_easy_query() -> None:
    fakes = adapters(["unused"], t3=["Final answer: 42"])
    ladder, _ = make_real_ladder(fakes, suggester=FixedTier(3))
    result = await ladder.route("What is 6 times 7?")
    assert result.plan is not None and result.plan.start_tier == 3
    assert [a.tier for a in result.attempts] == [3]
    assert fakes[T1].calls == []
