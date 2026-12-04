from __future__ import annotations

import numpy as np
import pytest

from neuroroute.analyzer.heuristics import analyze
from neuroroute.analyzer.learned import (
    LearnedRouter,
    TierSuggester,
    cheapest_correct_tiers,
    feature_vector,
    fit,
    parse_tier,
    train,
)
from neuroroute.config import Settings
from neuroroute.escalation.ladder import EscalationLadder
from neuroroute.executor.adapters.base import AdapterError
from neuroroute.executor.nodes import LLMNodeHandler, SelfConsistencyHandler
from neuroroute.planner.graph_builder import build_attempt_graph
from neuroroute.planner.policy import load_policy
from neuroroute.telemetry.store import MemoryTelemetryStore
from neuroroute.types import NodeKind, QueryProfile
from tests.conftest import FAKE_KEY
from tests.fakes import FakeAdapter, FakeAdapters, FakeEmbedder, mechanics_policy

EASY, HARD = [1.0, 0.0], [0.0, 1.0]


def _router(tmp_path) -> LearnedRouter:
    """A tiny router: EASY-like embeddings -> tier 1, HARD-like -> tier 3."""
    profile = analyze("hello")
    x = np.stack([feature_vector(EASY, profile)] * 10 + [feature_vector(HARD, profile)] * 10)
    y = np.array([1] * 10 + [3] * 10)
    router = LearnedRouter(fit(x, y), {"embedding_model": "openai:text-embedding-3-small"})
    router.save(tmp_path / "router.pkl")
    return LearnedRouter.load(tmp_path / "router.pkl")


def test_labels_are_cheapest_correct_tier() -> None:
    rows = []
    for item, flags in {"a": (1, 1, 1), "b": (0, 1, 1), "c": (0, 0, 1), "d": (0, 0, 0)}.items():
        for system, ok in zip(("fixed_small", "fixed_mid", "fixed_large"), flags, strict=True):
            rows.append({"system": system, "item_id": item, "correct": bool(ok)})
    rows.append({"system": "neuroroute", "item_id": "a", "correct": False})
    assert cheapest_correct_tiers({"records": rows}) == {"a": 1, "b": 2, "c": 3, "d": 1}
    assert cheapest_correct_tiers({"records": rows}, unsolved=3)["d"] == 3


def test_missing_model_file_loads_none(tmp_path) -> None:
    assert LearnedRouter.load(tmp_path / "nope.pkl") is None


def test_predict(tmp_path) -> None:
    router = _router(tmp_path)
    assert router.predict(EASY, analyze("hello"))[0] == 1
    assert router.predict(HARD, analyze("hello"))[0] == 3


def test_parse_tier() -> None:
    assert parse_tier('{"tier": 3}', (1, 3)) == 3
    assert parse_tier('{"tier": 2}', (1, 3)) is None
    assert parse_tier("tier 1 is enough", (1, 3)) == 1


async def test_agreement_makes_no_llm_call(tmp_path) -> None:
    tiebreak = FakeAdapter("t1", ['{"tier": 3}'])
    suggester = TierSuggester(_router(tmp_path), FakeEmbedder(default=EASY), tiebreak)
    tier, source, nodes = await suggester.suggest("hi", analyze("hi"), heuristic_tier=1)
    assert (tier, source) == (1, "learned") and tiebreak.calls == []
    assert [n.node_id for n in nodes] == ["router"]


async def test_disagreement_uses_llm(tmp_path) -> None:
    tiebreak = FakeAdapter("t1", ['{"tier": 3}'])
    suggester = TierSuggester(_router(tmp_path), FakeEmbedder(default=EASY), tiebreak)
    tier, source, nodes = await suggester.suggest("prove it", analyze("x"), heuristic_tier=3)
    assert (tier, source) == (3, "llm") and len(tiebreak.calls) == 1
    assert "between tier 1 and tier 3" in tiebreak.calls[0][0]["content"]
    assert nodes[-1].node_id == "router_tiebreak"


async def test_tiebreak_failure_falls_back_to_heuristic(tmp_path) -> None:
    tiebreak = FakeAdapter("t1", [AdapterError("down")])
    suggester = TierSuggester(_router(tmp_path), FakeEmbedder(default=EASY), tiebreak)
    tier, _, nodes = await suggester.suggest("q", analyze("q"), heuristic_tier=3)
    assert tier == 3 and "tie-break failed" in nodes[-1].data["note"]


async def test_raise_only_skips_tiebreak_for_a_lower_prediction(tmp_path) -> None:
    tiebreak = FakeAdapter("t1", ['{"tier": 1}'])
    suggester = TierSuggester(_router(tmp_path), FakeEmbedder(default=EASY), tiebreak)
    tier, source, nodes = await suggester.suggest(
        "prove it", analyze("x"), heuristic_tier=3, raise_only=True
    )
    assert (tier, source) == (3, "heuristic") and tiebreak.calls == []
    assert [n.node_id for n in nodes] == ["router"]


async def test_raise_only_still_tiebreaks_a_higher_prediction(tmp_path) -> None:
    tiebreak = FakeAdapter("t1", ['{"tier": 3}'])
    suggester = TierSuggester(_router(tmp_path), FakeEmbedder(default=HARD), tiebreak)
    tier, source, _ = await suggester.suggest("q", analyze("q"), heuristic_tier=1, raise_only=True)
    assert (tier, source) == (3, "llm") and len(tiebreak.calls) == 1


class RecordingSuggester:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    async def suggest(self, query, profile, heuristic_tier, **kwargs):
        self.kwargs = kwargs
        return heuristic_tier, "heuristic", []


@pytest.mark.parametrize("floor", [True, False])
async def test_ladder_passes_the_difficulty_floor(floor: bool) -> None:
    policy = mechanics_policy(calibration=False).model_copy(update={"start_from_difficulty": floor})
    t1 = FakeAdapter("t1", ["William Shakespeare"])
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                        model_tier2="openai:t1", model_tier3="openai:t1")  # fmt: skip
    handlers = {
        NodeKind.LLM: LLMNodeHandler(FakeAdapters({"openai:t1": t1})),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, FakeEmbedder()),
    }
    suggester = RecordingSuggester()
    ladder = EscalationLadder(settings, policy, handlers, suggester=suggester)  # type: ignore[arg-type]
    await ladder.route("Who wrote Hamlet?")
    assert suggester.kwargs["raise_only"] is floor


async def test_train_writes_model_and_reports_accuracy(tmp_path) -> None:
    items, rows = [], []
    for i in range(30):
        hard = i % 2 == 0
        item_id = f"q{i}"
        items.append({"id": item_id, "query": f"{'hard' if hard else 'easy'} {i}",
                      "split": "train" if i < 20 else "test"})  # fmt: skip
        for system, ok in (
            ("fixed_small", not hard),
            ("fixed_mid", not hard),
            ("fixed_large", True),
        ):
            rows.append({"system": system, "item_id": item_id, "correct": ok})
    embedder = FakeEmbedder({f"{'hard' if i % 2 == 0 else 'easy'} {i}": HARD if i % 2 == 0 else EASY
                             for i in range(30)})  # fmt: skip
    meta = await train({"records": rows}, items, embedder, tmp_path / "r.pkl")
    assert meta["train_size"] == 20 and meta["test_size"] == 10
    assert meta["test_accuracy"] == 1.0
    assert LearnedRouter.load(tmp_path / "r.pkl").meta["label_counts_train"] == {1: 10, 3: 10}


async def test_train_adds_feedback_and_scores_baseline(tmp_path) -> None:
    items = [{"id": f"q{i}", "query": f"q {i}", "split": "train" if i < 8 else "test"}
             for i in range(12)]  # fmt: skip
    rows = [{"system": s, "item_id": f"q{i}", "correct": i % 2 == 0 or s == "fixed_large"}
            for i in range(12) for s in ("fixed_small", "fixed_mid", "fixed_large")]  # fmt: skip
    vectors = {f"q {i}": EASY if i % 2 == 0 else HARD for i in range(12)}
    vectors |= {"new hard": HARD, "new easy": EASY}
    extra = [("new hard", 3), ("new easy", 1), ("q 0", 2), ("q 9", 1)]  # q 9 is a test item
    meta = await train({"records": rows}, items, FakeEmbedder(vectors), tmp_path / "r.pkl",
                       extra=extra, baseline=_router(tmp_path))  # fmt: skip
    assert meta["feedback_labels"] == 3 and meta["train_size"] == 10
    assert meta["label_counts_train"] == {1: 4, 2: 1, 3: 5}
    assert meta["test_size"] == 4 and meta["baseline_test_accuracy"] == 1.0


async def test_suggester_reuses_a_matching_embedding(tmp_path) -> None:
    embedder = FakeEmbedder(default=EASY)
    suggester = TierSuggester(_router(tmp_path), embedder, None)
    shared = await embedder.embed(["hi"])
    tier, _, nodes = await suggester.suggest("hi", analyze("hi"), 1, embedding=shared)
    assert tier == 1 and embedder.calls == 1  # only the call above
    assert nodes[0].cost_usd == 0 and nodes[0].tokens_in == 0
    assert nodes[0].data["embedding_reused"] is True
    other = shared.model_copy(update={"model": "another-model"})
    await suggester.suggest("hi", analyze("hi"), 1, embedding=other)
    assert embedder.calls == 2


async def test_ladder_uses_suggested_tier(tmp_path) -> None:
    policy = mechanics_policy(calibration=False)
    t3 = FakeAdapter("t3", ["William Shakespeare"])
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                        model_tier2="openai:t2", model_tier3="openai:t3")  # fmt: skip
    handlers = {
        NodeKind.LLM: LLMNodeHandler(FakeAdapters({"openai:t3": t3})),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, FakeEmbedder()),
    }
    suggester = TierSuggester(_router(tmp_path), FakeEmbedder(default=HARD), None)
    recorder = MemoryTelemetryStore()
    ladder = EscalationLadder(settings, policy, handlers, recorder=recorder, suggester=suggester)
    result = await ladder.route("Who wrote Hamlet?")
    assert result.path[0] == "router" and result.attempts[0].tier == 3
    assert sorted(e["node_id"] for e in recorder.events) == sorted(result.path)
    assert result.profile.suggested_tier == 3 and result.profile.source == "learned"


def test_verify_node_is_output_when_enabled() -> None:
    policy = load_policy(calibration=False)
    policy.tiers[1].verify = True
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                        model_verifier="openai:v")  # fmt: skip
    graph = build_attempt_graph(1, QueryProfile(difficulty=1), policy, settings)
    assert graph.output_node == "t1_verify"
    assert graph.node("t1_verify").depends_on == ["t1_check"]
    assert graph.node("t1_verify").model == "openai:v"
    policy.tiers[1].verify = False
    assert (
        build_attempt_graph(1, QueryProfile(difficulty=1), policy, settings).output_node
        == "t1_check"
    )


@pytest.mark.parametrize("bad", ["", "{}", '{"tier": "x"}'])
def test_parse_tier_garbage(bad: str) -> None:
    assert parse_tier(bad, (1, 2)) is None


async def test_train_without_train_split_labels_fails_clearly(tmp_path) -> None:
    items = [{"id": f"q{i}", "query": f"q {i}", "split": "test"} for i in range(4)]
    rows = [{"system": s, "item_id": f"q{i}", "correct": True}
            for i in range(4) for s in ("fixed_small", "fixed_mid", "fixed_large")]  # fmt: skip
    embedder = FakeEmbedder()
    with pytest.raises(ValueError, match="only the test split"):
        await train({"records": rows}, items, embedder, tmp_path / "r.pkl")
    assert embedder.calls == 0
