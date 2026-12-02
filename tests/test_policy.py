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
