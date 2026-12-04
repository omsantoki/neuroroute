from __future__ import annotations

import pytest

from neuroroute.confidence.basic import combine_components
from neuroroute.confidence.verifier import LLMVerifierHandler, parse_score
from neuroroute.executor.adapters.base import AdapterError
from neuroroute.executor.nodes import SelfConsistencyHandler, VerifierNodeHandler
from neuroroute.executor.runner import RunContext
from neuroroute.planner.policy import ConfidencePolicy
from neuroroute.types import ExecutionNode, NodeKind, NodeResult
from tests.fakes import FakeAdapter, FakeAdapters, FakeEmbedder

POLICY = ConfidencePolicy()
BASE = {"agreement": 1.0, "prior": 0.5, "format": 1.0}


def test_missing_components_drop_out() -> None:
    assert combine_components(BASE, POLICY) == pytest.approx(1.0)
    single = combine_components({"agreement": None, "prior": 0.5, "format": 1.0}, POLICY)
    assert single == pytest.approx((0.8 * 0.5 + 0.2 * 1.0) / 1.0)


def test_verifier_lowers_confident_agreement() -> None:
    with_verifier = combine_components({**BASE, "verifier": 0.0}, POLICY)
    assert with_verifier < combine_components(BASE, POLICY)


def test_failed_hard_check_caps_confidence() -> None:
    failed = {**BASE, "hard_checks": [{"name": "code", "status": "fail", "detail": ""}]}
    assert combine_components(failed, POLICY) == pytest.approx(POLICY.hard_fail_cap)
    passed = {**BASE, "hard_checks": [{"name": "code", "status": "pass", "detail": ""}]}
    assert combine_components(passed, POLICY) == pytest.approx(1.0)


def test_retrieval_is_rescaled() -> None:
    low = combine_components({**BASE, "retrieval": 0.1}, POLICY)
    high = combine_components({**BASE, "retrieval": 0.9}, POLICY)
    assert low < high == pytest.approx(1.0)


def test_parse_score() -> None:
    assert parse_score('{"score": 0.8, "reason": "ok"}') == (0.8, "ok")
    assert parse_score('{"score": 7}')[0] == 1.0
    assert parse_score("probably 0.3")[0] == 0.3
    assert parse_score("no idea")[0] is None


CHECK = NodeResult(node_id="t1_check", kind=NodeKind.VERIFIER, output="Paris", confidence=1.0,
                   data={"components": dict(BASE)})  # fmt: skip
NODE = ExecutionNode(id="t1_verify", kind=NodeKind.VERIFIER, model="openai:verifier",
                     params={"method": "llm"}, depends_on=["t1_check"])  # fmt: skip


async def test_verifier_handler_recombines() -> None:
    adapter = FakeAdapter("verifier", ['{"score": 0.0, "reason": "wrong city"}'])
    handler = LLMVerifierHandler(FakeAdapters({"openai:verifier": adapter}), POLICY)
    result = await handler(NODE, RunContext("q", "Capital of Italy?"), {"t1_check": CHECK})
    assert result.output == "Paris" and result.confidence < 1.0
    assert result.data["components"]["verifier"] == 0.0 and result.cost_usd >= 0
    assert "Capital of Italy?" in adapter.calls[0][1]["content"]


async def test_verifier_failure_keeps_previous_confidence() -> None:
    adapter = FakeAdapter("verifier", [AdapterError("down")])
    handler = LLMVerifierHandler(FakeAdapters({"openai:verifier": adapter}), POLICY)
    result = await handler(NODE, RunContext("q", "Q"), {"t1_check": CHECK})
    assert result.ok and result.confidence == 1.0 and "down" in result.data["verifier_error"]


async def test_check_handler_runs_hard_checks() -> None:
    query = "Write add.\nassert add(1, 2) == 3"
    wrong = "```python\ndef add(a, b):\n    return a - b\n```"
    samples = {
        f"s{i}": NodeResult(node_id=f"s{i}", kind=NodeKind.LLM, output=wrong) for i in (1, 2)
    }
    node = ExecutionNode(id="check", kind=NodeKind.VERIFIER, depends_on=["s1", "s2"],
                         params={"task_type": "code", "prior": 0.5})  # fmt: skip
    handler = VerifierNodeHandler(SelfConsistencyHandler(POLICY, FakeEmbedder()))
    result = await handler(node, RunContext("q", query), samples)
    assert result.data["components"]["hard_checks"][0]["status"] == "fail"
    assert result.confidence == pytest.approx(POLICY.hard_fail_cap)


async def test_dispatcher_rejects_unknown_method() -> None:
    handler = VerifierNodeHandler(SelfConsistencyHandler(POLICY))
    node = ExecutionNode(id="v", kind=NodeKind.VERIFIER, params={"method": "llm"})
    with pytest.raises(ValueError, match="no verifier handler"):
        await handler(node, RunContext("q", "Q"), {})


def handler_with(
    reply: str = '{"score": 0.0, "reason": "x"}',
) -> tuple[LLMVerifierHandler, FakeAdapter]:
    adapter = FakeAdapter("verifier", [reply])
    return LLMVerifierHandler(FakeAdapters({"openai:verifier": adapter}), POLICY), adapter


def ctx_with(threshold: float | None) -> RunContext:
    metadata = {} if threshold is None else {"threshold": threshold}
    return RunContext("q", "Capital of France?", metadata=metadata)


async def test_verifier_skipped_when_attempt_stops_anyway() -> None:
    handler, adapter = handler_with()
    result = await handler(NODE, ctx_with(0.2165), {"t1_check": CHECK})
    assert adapter.calls == [] and result.cost_usd == 0
    assert result.output == "Paris" and result.confidence == CHECK.confidence
    assert "stops either way" in result.data["verifier_skipped"]


async def test_verifier_skipped_when_attempt_escalates_anyway() -> None:
    handler, adapter = handler_with()
    disagree = CHECK.model_copy(update={
        "confidence": 0.07, "data": {"components": {**BASE, "agreement": 0.0}}})  # fmt: skip
    result = await handler(NODE, ctx_with(0.8889), {"t1_check": disagree})
    assert adapter.calls == [] and "escalates either way" in result.data["verifier_skipped"]


async def test_verifier_runs_when_decisive_or_threshold_unknown() -> None:
    for threshold in (0.8889, None):
        handler, adapter = handler_with()
        result = await handler(NODE, ctx_with(threshold), {"t1_check": CHECK})
        assert len(adapter.calls) == 1 and "verifier_skipped" not in result.data


def test_skipping_never_changes_the_decision() -> None:
    handler, _ = handler_with()
    hard = [[], [{"status": "pass"}], [{"status": "fail", "blocking": True}]]
    for agreement in (0.0, 0.3, 0.6, 1.0, None):
        for checks in hard:
            components = {**BASE, "agreement": agreement, "hard_checks": checks}
            without = combine_components(components, POLICY)
            for threshold in (0.1, 0.2165, 0.5, 0.7, 0.8889, 0.99):
                if handler._not_decisive(components, threshold) is None:
                    continue
                for score in (0.0, 0.25, 0.5, 0.75, 1.0):
                    with_score = combine_components({**components, "verifier": score}, POLICY)
                    assert (with_score >= threshold) == (without >= threshold)


async def test_verifier_effort_comes_from_node_params() -> None:
    adapter = FakeAdapter("verifier", ['{"score": 1.0, "reason": "ok"}'] * 2)
    handler = LLMVerifierHandler(FakeAdapters({"openai:verifier": adapter}), POLICY)
    await handler(NODE, RunContext("q", "Capital of France?"), {"t1_check": CHECK})
    fast = NODE.model_copy(update={"params": {"method": "llm", "reasoning_effort": "minimal"}})
    await handler(fast, RunContext("q", "Capital of France?"), {"t1_check": CHECK})
    assert [o.reasoning_effort for o in adapter.options] == ["low", "minimal"]
