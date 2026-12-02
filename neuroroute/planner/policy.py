"""Routing policy table: profile + mode -> starting tier, highest tier and threshold."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from neuroroute.config import MODEL_SETTING_NAMES
from neuroroute.types import QueryProfile, RoutingMode, TaskType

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


class Policy(BaseModel):
    modes: dict[str, ModePolicy]
    tiers: dict[int, TierPolicy]
    rules: list[RoutingRule]
    min_attempt_ms: int = Field(default=1500, ge=0)
    context_max_chars: int = Field(default=4000, gt=0)
    confidence: ConfidencePolicy = Field(default_factory=ConfidencePolicy)
    prompts: dict[str, str] = Field(default_factory=dict)
    context: dict[str, ContextPolicy] = Field(default_factory=dict)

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

    def tiers(self) -> list[int]:
        return list(range(self.start_tier, self.max_tier + 1))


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


def select_route(profile: QueryProfile, mode: RoutingMode, policy: Policy) -> RoutePlan:
    """Apply the first matching rule, then the mode's offset and cap."""
    mode_policy = policy.modes[mode]
    rule = next((r for r in policy.rules if r.matches(profile)), None)
    base_tier = rule.tier if rule else 1
    rule_name = rule.name if rule else "default"
    if profile.suggested_tier is not None:
        base_tier, rule_name = profile.suggested_tier, f"{profile.source}-suggestion"
    defined = sorted(t for t in policy.tiers if t <= mode_policy.max_tier)
    max_tier = defined[-1]
    start = max(1, min(max_tier, base_tier + mode_policy.tier_offset))
    # Snap to a defined tier at or below the computed start.
    start = max(t for t in defined if t <= start)
    return RoutePlan(
        mode=mode,
        rule=rule_name,
        start_tier=start,
        max_tier=max_tier,
        threshold=mode_policy.threshold,
    )
