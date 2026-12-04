"""Builds the execution graph for one tier attempt.

[context nodes] -> N parallel samples -> check
"""

from __future__ import annotations

from typing import Any

from neuroroute.config import Settings
from neuroroute.planner.policy import Policy
from neuroroute.types import ExecutionGraph, ExecutionNode, NodeKind, QueryProfile

CHECK_METHOD = "self_consistency"

# Context node name -> (node kind, params)
CONTEXT_KINDS: dict[str, tuple[NodeKind, dict[str, str]]] = {
    "rag": (NodeKind.RAG, {}),
    "calculator": (NodeKind.TOOL, {"tool": "calculator"}),
    "web_search": (NodeKind.TOOL, {"tool": "web_search"}),
}


def tier_model(tier: int, policy: Policy, settings: Settings) -> str:
    """`provider:model-id` for a tier, resolved from settings (raises if unset)."""
    return str(settings.model_spec(policy.tiers[tier].model_setting))


def context_nodes(names: list[str], policy: Policy) -> list[ExecutionNode]:
    """Retrieval/tool nodes that run before the samples."""
    nodes = []
    for name in names:
        kind, params = CONTEXT_KINDS[name]
        extra = policy.context[name].params if name in policy.context else {}
        nodes.append(ExecutionNode(id=name, kind=kind, params={**params, **extra}))
    return nodes


def build_attempt_graph(
    tier: int,
    profile: QueryProfile,
    policy: Policy,
    settings: Settings,
    context: list[str] | None = None,
    *,
    verify: bool | None = None,
    options: dict[str, Any] | None = None,
) -> ExecutionGraph:
    """One attempt at `tier`: optional context nodes, N samples and a check node.

    `context` names the context nodes to run first (only in the first attempt; later
    attempts reuse their results through the run context). `verify` overrides the tier's
    verifier setting (high-risk plans verify every attempt); `options` are merged over the
    tier's model options (the fast lane's lighter reasoning).
    """
    pre = context_nodes(list(context or []), policy)
    pre_ids = [node.id for node in pre]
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
                "options": {**tier_policy.options, **(options or {})},
                "sample": i,
            },
            depends_on=list(pre_ids),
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
        depends_on=[*pre_ids, *(node.id for node in samples)],
    )
    nodes = [*pre, *samples, check]
    wants_verifier = tier_policy.verify if verify is None else verify
    if wants_verifier and settings.model_verifier.strip():
        verifier = ExecutionNode(
            id=f"t{tier}_verify",
            kind=NodeKind.VERIFIER,
            model=str(settings.model_spec("model_verifier")),
            tier=tier,
            params={
                "method": "llm",
                **(
                    {"reasoning_effort": options["reasoning_effort"]}
                    if options and "reasoning_effort" in options
                    else {}
                ),
            },  # fmt: skip
            depends_on=[check.id],
        )
        nodes.append(verifier)
        return ExecutionGraph(nodes=nodes, output_node=verifier.id)
    return ExecutionGraph(nodes=nodes, output_node=check.id)
