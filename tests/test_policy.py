from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from neuroroute.config import Settings
from neuroroute.planner.graph_builder import build_attempt_graph
from neuroroute.planner.policy import DEFAULT_POLICY_PATH, load_policy, select_route
from neuroroute.types import ExecutionGraph, NodeKind, QueryProfile, TaskType


@pytest.fixture
def policy():
    return load_policy()


def profile(difficulty: int, task: TaskType = TaskType.CHAT) -> QueryProfile:
    return QueryProfile(difficulty=difficulty, task_type=task)


def test_bundled_policy_loads(policy) -> None:
    assert set(policy.modes) == {"cheap", "balanced", "best"}
    assert set(policy.tiers) == {1, 2, 3}
    assert policy.tiers[1].samples == 2


def test_easy_balanced_starts_at_tier1(policy) -> None:
    plan = select_route(profile(1), "balanced", policy)
    assert plan.start_tier == 1
    assert plan.max_tier == 3
    assert plan.threshold == policy.modes["balanced"].threshold


def test_best_mode_shifts_up(policy) -> None:
    assert select_route(profile(1), "best", policy).start_tier == 2


def test_cheap_mode_caps_tier(policy) -> None:
    plan = select_route(profile(5, TaskType.MATH), "cheap", policy)
    assert plan.max_tier == policy.modes["cheap"].max_tier
    assert plan.start_tier <= plan.max_tier
    assert plan.tiers() == list(range(plan.start_tier, plan.max_tier + 1))


def test_first_matching_rule_wins(policy) -> None:
    plan = select_route(profile(4, TaskType.CODE), "balanced", policy)
    assert plan.rule == "hard-proof-or-code"
    assert plan.start_tier == 3
    assert select_route(profile(3, TaskType.MATH), "balanced", policy).start_tier == 2
    assert select_route(profile(3, TaskType.FACTUAL), "balanced", policy).start_tier == 1


def _write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "policy.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_rule_with_undefined_tier_is_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load(DEFAULT_POLICY_PATH.read_text())
    del data["tiers"][3]
    data["modes"]["balanced"]["max_tier"] = 2
    data["modes"]["best"]["max_tier"] = 2
    with pytest.raises(ValidationError, match="undefined tier 3"):
        load_policy(_write(tmp_path, data))


def test_unknown_model_setting_is_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load(DEFAULT_POLICY_PATH.read_text())
    data["tiers"][1]["model_setting"] = "model_tier9"
    with pytest.raises(ValidationError, match="unknown model setting"):
        load_policy(_write(tmp_path, data))


def test_missing_mode_is_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load(DEFAULT_POLICY_PATH.read_text())
    del data["modes"]["best"]
    with pytest.raises(ValidationError, match="missing modes"):
        load_policy(_write(tmp_path, data))


def test_tier1_graph_shape(policy, settings: Settings) -> None:
    graph = build_attempt_graph(1, profile(1, TaskType.MATH), policy, settings)
    samples = [n for n in graph.nodes if n.kind is NodeKind.LLM]
    check = graph.node(graph.output_node)
    assert len(samples) == 2
    assert all(n.depends_on == [] for n in samples)
    assert all(n.model == "openai:tier1-model" for n in samples)
    assert check.kind is NodeKind.VERIFIER
    assert sorted(check.depends_on) == sorted(n.id for n in samples)
    assert "Final answer" in samples[0].params["system_prompt"]
    assert graph.topological_order() == [["t1_s1", "t1_s2"], ["t1_check"]]


def test_tier3_has_single_sample(policy, settings: Settings) -> None:
    graph = build_attempt_graph(3, profile(5), policy, settings)
    assert [n.id for n in graph.nodes] == ["t3_s1", "t3_check"]
    assert graph.nodes[0].model == "openai:tier3-model"


def test_graph_json_round_trip(policy, settings: Settings) -> None:
    graph = build_attempt_graph(2, profile(3), policy, settings)
    assert ExecutionGraph.model_validate_json(graph.model_dump_json()) == graph


def test_unset_tier_model_fails(policy) -> None:
    bare = Settings(_env_file=None, openai_api_key="k", model_tier1="openai:m")
    with pytest.raises(ValueError, match="MODEL_TIER2"):
        build_attempt_graph(2, profile(3), policy, bare)


def test_budget_follows_difficulty_and_mode(policy) -> None:
    easy = select_route(profile(1), "balanced", policy)
    assert (easy.budget_usd, easy.budget_ms) == (0.006, 18000)
    hard = select_route(profile(4, TaskType.CODE), "balanced", policy)
    assert hard.budget_usd > easy.budget_usd and hard.budget_ms > easy.budget_ms
    best = select_route(profile(1), "best", policy)
    assert best.budget_usd >= 0.035  # room for a tier-3 attempt even on easy queries


def test_budget_never_exceeds_caps(policy) -> None:
    plan = select_route(profile(5), "best", policy, max_usd=0.02, max_ms=10_000)
    assert plan.budget_usd == 0.02 and plan.budget_ms == 10_000


def test_high_risk_starts_higher_and_verifies(policy) -> None:
    risky = QueryProfile(difficulty=1, task_type=TaskType.CHAT, risk="high",
                         risk_domains=["medical"])  # fmt: skip
    plan = select_route(risky, "balanced", policy)
    assert plan.start_tier == 2
    assert plan.threshold >= policy.risk.min_threshold
    assert plan.verify_all and plan.risk == "high"
    low = select_route(QueryProfile(difficulty=1, task_type=TaskType.CHAT), "balanced", policy)
    assert plan.budget_usd == pytest.approx(low.budget_usd * policy.budgets.high_risk_scale)


def test_high_risk_respects_mode_cap(policy) -> None:
    risky = QueryProfile(difficulty=1, task_type=TaskType.FACTUAL, risk="high")
    plan = select_route(risky, "cheap", policy)
    assert plan.start_tier == plan.max_tier == policy.modes["cheap"].max_tier


def test_fast_lane_only_for_easy_low_risk_text(policy) -> None:
    assert select_route(profile(1), "balanced", policy).fast_lane
    assert not select_route(profile(1), "best", policy).fast_lane
    assert not select_route(profile(2), "balanced", policy).fast_lane
    assert not select_route(profile(1, TaskType.MATH), "balanced", policy).fast_lane
    tool = QueryProfile(difficulty=1, task_type=TaskType.FACTUAL, needs_tools=["web_search"])
    assert not select_route(tool, "balanced", policy).fast_lane


def test_verify_override_adds_verifier_on_top_tier(policy, settings: Settings) -> None:
    settings = settings.model_copy(update={"model_verifier": "openai:verifier"})
    plain = build_attempt_graph(3, profile(5), policy, settings)
    forced = build_attempt_graph(3, profile(5), policy, settings, verify=True)
    assert plain.output_node == "t3_check"
    assert forced.output_node == "t3_verify"


def test_option_override_reaches_samples(policy, settings: Settings) -> None:
    graph = build_attempt_graph(
        1, profile(1), policy, settings, options={"reasoning_effort": "minimal"}
    )
    samples = [n for n in graph.nodes if n.kind is NodeKind.LLM]
    assert all(n.params["options"]["reasoning_effort"] == "minimal" for n in samples)
    assert all(n.params["options"]["max_output_tokens"] == 4096 for n in samples)


def test_option_override_reaches_verifier(policy, settings: Settings) -> None:
    settings = settings.model_copy(update={"model_verifier": "openai:verifier"})
    graph = build_attempt_graph(
        1, profile(1), policy, settings, options={"reasoning_effort": "minimal"}
    )
    verifier = next(n for n in graph.nodes if n.id == "t1_verify")
    assert verifier.params["reasoning_effort"] == "minimal"
    plain = build_attempt_graph(1, profile(1), policy, settings)
    assert "reasoning_effort" not in next(n for n in plain.nodes if n.id == "t1_verify").params


def suggested(difficulty: int, task: TaskType, tier: int) -> QueryProfile:
    return QueryProfile(
        difficulty=difficulty, task_type=task, suggested_tier=tier, source="learned"
    )


def test_difficulty_floor_keeps_the_rule_tier(policy) -> None:
    floor = policy.model_copy(update={"start_from_difficulty": True})
    plan = select_route(suggested(4, TaskType.MATH, 1), "balanced", floor)
    assert plan.start_tier == 3 and plan.rule == "hard-proof-or-code"


def test_learned_suggestion_raises_above_the_floor(policy) -> None:
    floor = policy.model_copy(update={"start_from_difficulty": True})
    plan = select_route(suggested(1, TaskType.CHAT, 2), "balanced", floor)
    assert plan.start_tier == 2 and plan.rule == "learned-suggestion"


def test_without_floor_the_suggestion_replaces_the_rule(policy) -> None:
    no_floor = policy.model_copy(update={"start_from_difficulty": False})
    plan = select_route(suggested(4, TaskType.MATH, 1), "balanced", no_floor)
    assert plan.start_tier == 1 and plan.rule == "learned-suggestion"


def test_task_minimum_raises_the_budget(policy) -> None:
    factual = select_route(profile(1, TaskType.FACTUAL), "balanced", policy)
    chat = select_route(profile(1, TaskType.CHAT), "balanced", policy)
    task = policy.task(TaskType.FACTUAL)
    assert factual.budget_usd == task.min_budget_usd > chat.budget_usd
    assert factual.budget_ms == task.min_budget_ms > chat.budget_ms


def test_task_minimum_never_exceeds_the_caps(policy) -> None:
    plan = select_route(profile(1, TaskType.FACTUAL), "balanced", policy, max_usd=0.01, max_ms=5000)
    assert (plan.budget_usd, plan.budget_ms) == (0.01, 5000)


def unmatched(difficulty: int = 1, **kw) -> QueryProfile:
    return QueryProfile(difficulty=difficulty, task_type=TaskType.CHAT, unmatched=True, **kw)


def test_unmatched_query_skips_fast_lane_with_room_for_tier3(policy) -> None:
    plan = select_route(unmatched(), "balanced", policy)
    assert not plan.fast_lane
    assert plan.budget_usd == policy.unmatched.min_budget_usd == 0.04
    assert plan.budget_ms == policy.unmatched.min_budget_ms
    greeting = select_route(profile(1), "balanced", policy)
    assert greeting.fast_lane and greeting.budget_usd == 0.006


def test_unmatched_query_uses_the_default_prompt(policy, settings: Settings) -> None:
    assert policy.prompt_for(unmatched()) == policy.prompts["default"]
    assert policy.prompt_for(profile(1)) == policy.prompts["chat"]
    graph = build_attempt_graph(1, unmatched(), policy, settings)
    sample = next(n for n in graph.nodes if n.id == "t1_s1")
    assert sample.params["system_prompt"] == policy.prompts["default"]


def test_unmatched_minimum_never_exceeds_the_caps(policy) -> None:
    plan = select_route(unmatched(), "balanced", policy, max_usd=0.01, max_ms=5_000)
    assert (plan.budget_usd, plan.budget_ms) == (0.01, 5_000)


def test_learned_tier3_on_easy_query_gets_a_tier3_budget(policy) -> None:
    plan = select_route(suggested(1, TaskType.MATH, 3), "balanced", policy)
    floor = policy.budgets.min_by_start_tier[3]
    assert plan.start_tier == 3
    assert (plan.budget_usd, plan.budget_ms) == (floor.usd, floor.ms)
    tier2 = select_route(suggested(1, TaskType.MATH, 2), "balanced", policy)
    assert tier2.start_tier == 2 and tier2.budget_usd == policy.budgets.min_by_start_tier[2].usd


def test_start_tier_floor_follows_the_mode_offset(policy) -> None:
    # Cheap mode shifts a learned tier 3 down to tier 2: the tier-2 floor applies.
    plan = select_route(suggested(1, TaskType.MATH, 3), "cheap", policy)
    assert plan.start_tier == 2
    assert plan.budget_usd == policy.budgets.min_by_start_tier[2].usd
    capped = select_route(suggested(1, TaskType.MATH, 3), "balanced", policy, max_usd=0.02)
    assert capped.budget_usd == 0.02
