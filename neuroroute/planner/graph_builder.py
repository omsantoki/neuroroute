"""Builds the execution graph for one tier attempt: parallel samples -> confidence check."""

from __future__ import annotations

from neuroroute.config import Settings
from neuroroute.planner.policy import Policy
from neuroroute.types import ExecutionGraph, ExecutionNode, NodeKind, QueryProfile

CHECK_METHOD = "self_consistency"


def tier_model(tier: int, policy: Policy, settings: Settings) -> str:
    """`provider:model-id` for a tier, resolved from settings (raises if unset)."""
    return str(settings.model_spec(policy.tiers[tier].model_setting))


def build_attempt_graph(
    tier: int, profile: QueryProfile, policy: Policy, settings: Settings
) -> ExecutionGraph:
    """One attempt at `tier`: N independent sample nodes and a check node over them."""
    tier_policy = policy.tiers[tier]
    model = tier_model(tier, policy, settings)
    system_prompt = policy.prompt(profile.task_type)
    samples = [
        ExecutionNode(
            id=f"t{tier}_s{i}",
            kind=NodeKind.LLM,
            model=model,
            tier=tier,
            params={
                "system_prompt": system_prompt,
                "options": dict(tier_policy.options),
                "sample": i,
            },
        )
        for i in range(1, tier_policy.samples + 1)
    ]
    check = ExecutionNode(
        id=f"t{tier}_check",
        kind=NodeKind.VERIFIER,
        model=settings.embedding_model or None,
        tier=tier,
        params={
            "method": CHECK_METHOD,
            "task_type": profile.task_type.value,
            "prior": tier_policy.prior,
        },
        depends_on=[node.id for node in samples],
    )
    return ExecutionGraph(nodes=[*samples, check], output_node=check.id)
