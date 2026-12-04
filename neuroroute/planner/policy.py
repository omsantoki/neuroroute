"""Routing policy table: profile + mode -> starting tier, highest tier and threshold."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from neuroroute.config import MODEL_SETTING_NAMES
from neuroroute.types import PlanSummary, QueryProfile, RoutingMode, TaskType

DEFAULT_POLICY_PATH = Path(__file__).with_name("policies.yaml")
CALIBRATION_NAME = "calibration.yaml"
TIER_NUMBERS = (1, 2, 3)


class ModePolicy(BaseModel):
    threshold: float = Field(ge=0, le=1)
    tier_offset: int = Field(default=0, ge=-2, le=2)
    max_tier: int = Field(default=3, ge=1, le=3)


class TierPolicy(BaseModel):
    model_setting: str
    samples: int = Field(default=1, ge=1, le=5)
    prior: float = Field(default=0.5, ge=0, le=1)
    expected_output_tokens: int = Field(default=800, gt=0)
    options: dict[str, Any] = Field(default_factory=dict)
    verify: bool = False  # add an LLM verifier node after the check

    @field_validator("model_setting")
    @classmethod
    def _known_setting(cls, value: str) -> str:
        if value not in MODEL_SETTING_NAMES:
            raise ValueError(f"unknown model setting '{value}'")
        return value


class RoutingRule(BaseModel):
    name: str
    difficulty: tuple[int, int]
    task_types: list[TaskType] | None = None
    tier: int = Field(ge=1, le=3)

    @field_validator("difficulty")
    @classmethod
    def _valid_range(cls, value: tuple[int, int]) -> tuple[int, int]:
        low, high = value
        if not 1 <= low <= high <= 5:
            raise ValueError(f"difficulty range {value} must satisfy 1 <= min <= max <= 5")
        return value

    def matches(self, profile: QueryProfile) -> bool:
        low, high = self.difficulty
        if not low <= profile.difficulty <= high:
            return False
        return self.task_types is None or profile.task_type in self.task_types


class ConfidencePolicy(BaseModel):
    agreement_weight: float = Field(default=0.8, ge=0)
    format_weight: float = Field(default=0.2, ge=0)
    verifier_weight: float = Field(default=1.0, ge=0)
    retrieval_weight: float = Field(default=0.2, ge=0)
    hard_check_weight: float = Field(default=0.3, ge=0)
    hard_fail_cap: float = Field(default=0.3, ge=0, le=1)
    retrieval_low: float = Field(default=0.25, ge=-1, le=1)
    retrieval_high: float = Field(default=0.6, ge=-1, le=1)
    sim_low: float = Field(default=0.55, ge=-1, le=1)
    sim_high: float = Field(default=0.9, ge=-1, le=1)
    short_answer_words: int = Field(default=12, ge=1)

    @model_validator(mode="after")
    def _check(self) -> ConfidencePolicy:
        if self.agreement_weight + self.format_weight <= 0:
            raise ValueError("confidence weights must not both be zero")
        if self.sim_low >= self.sim_high:
            raise ValueError("sim_low must be below sim_high")
        return self


class ContextPolicy(BaseModel):
    """A context node (retrieval or tool) that runs before the samples."""

    enabled: bool = True
    params: dict[str, Any] = Field(default_factory=dict)


CONTEXT_NODES = ("rag", "calculator", "web_search")


class BudgetStep(BaseModel):
    usd: float = Field(gt=0)
    ms: int = Field(gt=0)


class TaskPolicy(BaseModel):
    """Escalation path and budget floor for one task type."""

    skip_escalation_tiers: list[int] = Field(default_factory=list)
    lookup_on_escalation: bool = False  # web search before an escalated attempt
    min_budget_usd: float = Field(default=0.0, ge=0)
    min_budget_ms: int = Field(default=0, ge=0)


class UnmatchedPolicy(TaskPolicy):
    """Queries typed chat only because nothing matched: their prompt and budget floor."""

    prompt: str = "default"


class BudgetPolicy(BaseModel):
    """Per-query compute budget: base by difficulty, scaled by mode and risk."""

    by_difficulty: dict[int, BudgetStep] = Field(default_factory=dict)
    mode_scale: dict[str, float] = Field(default_factory=dict)
    high_risk_scale: float = Field(default=1.0, ge=1)
    # Floor per planned start tier, so a tier picked by the learned router fits the budget.
    min_by_start_tier: dict[int, BudgetStep] = Field(default_factory=dict)

    @field_validator("by_difficulty")
    @classmethod
    def _all_levels(cls, value: dict[int, BudgetStep]) -> dict[int, BudgetStep]:
        if value and set(value) != {1, 2, 3, 4, 5}:
            raise ValueError("budgets.by_difficulty must define difficulties 1 to 5")
        return value


class RiskPolicy(BaseModel):
    """How high-risk queries are planned."""

    min_start_tier: int = Field(default=2, ge=1, le=3)
    min_threshold: float = Field(default=0.9, ge=0, le=1)
    verify_all: bool = True


class FastLanePolicy(BaseModel):
    """Easy, low-risk queries: no learned-router call, lighter tier-1 options."""

    enabled: bool = False
    max_difficulty: int = Field(default=1, ge=1, le=5)
    task_types: list[TaskType] = Field(default_factory=list)
    modes: list[str] = Field(default_factory=list)
    task_options: dict[TaskType, dict[str, Any]] = Field(default_factory=dict)

    def options_for(self, profile: QueryProfile) -> dict[str, Any]:
        """Tier-1 option overrides for a fast-lane query of this task type."""
        return dict(self.task_options.get(profile.task_type, {}))

    def applies(self, profile: QueryProfile, mode: str) -> bool:
        return (
            self.enabled
            and mode in self.modes
            and profile.risk == "low"
            and profile.difficulty <= self.max_difficulty
            and profile.task_type in self.task_types
            and not profile.unmatched
            and not profile.needs_retrieval
            and not profile.needs_tools
            and profile.modality == ["text"]
        )


class Policy(BaseModel):
    modes: dict[str, ModePolicy]
    tiers: dict[int, TierPolicy]
    rules: list[RoutingRule]
    min_attempt_ms: int = Field(default=1500, ge=0)
    context_max_chars: int = Field(default=4000, gt=0)
    confidence: ConfidencePolicy = Field(default_factory=ConfidencePolicy)
    prompts: dict[str, str] = Field(default_factory=dict)
    context: dict[str, ContextPolicy] = Field(default_factory=dict)
    budgets: BudgetPolicy = Field(default_factory=BudgetPolicy)
    risk: RiskPolicy = Field(default_factory=RiskPolicy)
    fast_lane: FastLanePolicy = Field(default_factory=FastLanePolicy)
    # On: the first matching difficulty rule is the lowest start tier and the learned
    # router can only raise it. Off: the learned suggestion replaces the rule tier.
    start_from_difficulty: bool = False
    tasks: dict[TaskType, TaskPolicy] = Field(default_factory=dict)
    unmatched: UnmatchedPolicy = Field(default_factory=UnmatchedPolicy)

    @model_validator(mode="after")
    def _cross_references(self) -> Policy:
        unknown = set(self.context) - set(CONTEXT_NODES)
        if unknown:
            raise ValueError(f"unknown context nodes {sorted(unknown)}")
        missing_modes = {"cheap", "balanced", "best"} - set(self.modes)
        if missing_modes:
            raise ValueError(f"policy is missing modes {sorted(missing_modes)}")
        for number in self.tiers:
            if number not in TIER_NUMBERS:
                raise ValueError(f"tier {number} is not one of {TIER_NUMBERS}")
        if 1 not in self.tiers:
            raise ValueError("tier 1 must be defined")
        for rule in self.rules:
            if rule.tier not in self.tiers:
                raise ValueError(f"rule '{rule.name}' uses undefined tier {rule.tier}")
        for name, mode in self.modes.items():
            if mode.max_tier not in self.tiers:
                raise ValueError(f"mode '{name}' max_tier {mode.max_tier} is not defined")
        if not self.rules:
            raise ValueError("policy needs at least one rule")
        return self

    def task(self, task_type: TaskType) -> TaskPolicy:
        return self.tasks.get(task_type) or TaskPolicy()

    def task_for(self, profile: QueryProfile) -> TaskPolicy:
        """The task policy for this profile (the unmatched policy for unmatched queries)."""
        return self.unmatched if profile.unmatched else self.task(profile.task_type)

    def prompt_for(self, profile: QueryProfile) -> str:
        """The system prompt for this profile (the unmatched prompt for unmatched queries)."""
        return self.prompt(self.unmatched.prompt if profile.unmatched else profile.task_type)

    def context_enabled(self, name: str) -> bool:
        entry = self.context.get(name)
        return entry is not None and entry.enabled

    def prompt(self, task_type: TaskType | str) -> str:
        key = task_type.value if isinstance(task_type, TaskType) else task_type
        return self.prompts.get(key) or self.prompts.get("default", "")


class RoutePlan(BaseModel):
    """What the planner decided for one query."""

    mode: RoutingMode
    rule: str
    start_tier: int = Field(ge=1, le=3)
    max_tier: int = Field(ge=1, le=3)
    threshold: float = Field(ge=0, le=1)
    budget_usd: float = Field(default=0.05, ge=0)
    budget_ms: int = Field(default=30_000, ge=0)
    risk: Literal["low", "high"] = "low"
    verify_all: bool = False
    fast_lane: bool = False

    def tiers(self) -> list[int]:
        return list(range(self.start_tier, self.max_tier + 1))

    def summary(self) -> PlanSummary:
        return PlanSummary(**self.model_dump(exclude={"mode"}))


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_policy(
    path: Path | str | None = None, calibration: Path | str | None | bool = None
) -> Policy:
    """Load and validate a policy file (the bundled one by default).

    A calibration file (default: `calibration.yaml` next to the policy) is merged on top;
    pass `calibration=False` to ignore it. Only its `confidence`, `modes` and `tiers`
    sections are applied; `meta` is informational.
    """
    policy_path = Path(path or DEFAULT_POLICY_PATH)
    data = yaml.safe_load(policy_path.read_text()) or {}
    if calibration is not False:
        overlay_path = Path(calibration) if calibration else policy_path.with_name(CALIBRATION_NAME)
        if overlay_path.exists():
            overlay = yaml.safe_load(overlay_path.read_text()) or {}
            applied = {k: v for k, v in overlay.items() if k in ("confidence", "modes", "tiers")}
            data = deep_merge(data, applied)
    return Policy.model_validate(data)


@lru_cache(maxsize=4)
def cached_policy(path: str | None = None) -> Policy:
    return load_policy(path)


def rule_tier(profile: QueryProfile, policy: Policy) -> int:
    """Tier of the first matching policy rule (the heuristic suggestion)."""
    rule = next((r for r in policy.rules if r.matches(profile)), None)
    return rule.tier if rule else 1


def allocate_budget(
    profile: QueryProfile,
    mode: RoutingMode,
    policy: Policy,
    max_usd: float = 0.05,
    max_ms: int = 30_000,
    start_tier: int | None = None,
) -> tuple[float, int]:
    """(usd, ms) for one query: difficulty base x mode scale x risk scale, raised to the
    task's minimum and to the start tier's minimum, capped."""
    step = policy.budgets.by_difficulty.get(profile.difficulty)
    if step is None:
        return max_usd, max_ms
    scale = policy.budgets.mode_scale.get(mode, 1.0)
    if profile.risk == "high":
        scale *= policy.budgets.high_risk_scale
    task = policy.task_for(profile)
    usd = max(round(step.usd * scale, 6), task.min_budget_usd)
    ms = max(int(step.ms * scale), task.min_budget_ms)
    floor = policy.budgets.min_by_start_tier.get(start_tier) if start_tier else None
    if floor is not None:
        usd, ms = max(usd, floor.usd), max(ms, floor.ms)
    return min(max_usd, usd), min(max_ms, ms)


def select_route(
    profile: QueryProfile,
    mode: RoutingMode,
    policy: Policy,
    *,
    max_usd: float = 0.05,
    max_ms: int = 30_000,
) -> RoutePlan:
    """Apply the first matching rule (or the learned suggestion), the mode's offset and cap,
    risk and the budget. With `start_from_difficulty` the suggestion can only raise the rule."""
    mode_policy = policy.modes[mode]
    rule = next((r for r in policy.rules if r.matches(profile)), None)
    base_tier = rule.tier if rule else 1
    rule_name = rule.name if rule else "default"
    suggested = profile.suggested_tier
    if suggested is not None and (not policy.start_from_difficulty or suggested > base_tier):
        base_tier, rule_name = suggested, f"{profile.source}-suggestion"
    defined = sorted(t for t in policy.tiers if t <= mode_policy.max_tier)
    max_tier = defined[-1]
    start = max(1, min(max_tier, base_tier + mode_policy.tier_offset))
    threshold = mode_policy.threshold
    high_risk = profile.risk == "high"
    if high_risk:
        start = max(start, min(policy.risk.min_start_tier, max_tier))
        threshold = max(threshold, policy.risk.min_threshold)
    # Snap to a defined tier at or below the computed start.
    start = max(t for t in defined if t <= start)
    budget_usd, budget_ms = allocate_budget(profile, mode, policy, max_usd, max_ms, start)
    return RoutePlan(
        mode=mode,
        rule=rule_name,
        start_tier=start,
        max_tier=max_tier,
        threshold=threshold,
        budget_usd=budget_usd,
        budget_ms=budget_ms,
        risk=profile.risk,
        verify_all=high_risk and policy.risk.verify_all,
        fast_lane=policy.fast_lane.applies(profile, mode),
    )
