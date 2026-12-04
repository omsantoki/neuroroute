"""Systems under evaluation: NeuroRoute (real wiring) and the fixed baselines."""

from __future__ import annotations

import hashlib
import json
import mimetypes
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from benchmark.baselines import FixedLargeFullBaseline, FixedTierBaseline
from benchmark.retrieval import Retriever, load_corpus
from benchmark.schema import BenchItem, SystemAnswer
from neuroroute.api.main import build_router
from neuroroute.config import Settings
from neuroroute.escalation.ladder import EscalationLadder
from neuroroute.executor.adapters.registry import AdapterRegistry
from neuroroute.executor.audio import AudioHandler, WhisperTranscriber
from neuroroute.executor.multimodal import AttachmentConverter
from neuroroute.executor.vision import VisionHandler
from neuroroute.planner.graph_builder import tier_model
from neuroroute.planner.policy import Policy, cached_policy
from neuroroute.telemetry.store import MemoryTelemetryStore
from neuroroute.types import Attachment, NodeKind, RoutingMode

ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = ROOT / "benchmark" / "corpus" / "fastapi"
CACHE_DIR = ROOT / "benchmark" / "cache"

ALL_SYSTEMS = (
    "neuroroute", "fixed_small", "fixed_mid", "fixed_large", "fixed_large_full",
)  # fmt: skip


# Ablations: the default policy with one stage switched off.
def _no_verifier(p: Policy) -> Policy:
    tiers = {n: t.model_copy(update={"verify": False}) for n, t in p.tiers.items()}
    risk = p.risk.model_copy(update={"verify_all": False})
    return p.model_copy(update={"tiers": tiers, "risk": risk})


def _no_escalation(p: Policy) -> Policy:
    modes = {n: m.model_copy(update={"threshold": 0.0}) for n, m in p.modes.items()}
    risk = p.risk.model_copy(update={"min_threshold": 0.0})
    return p.model_copy(update={"modes": modes, "risk": risk})


def _no_hard_checks(p: Policy) -> Policy:
    confidence = p.confidence.model_copy(update={"hard_check_weight": 0.0, "hard_fail_cap": 1.0})
    return p.model_copy(update={"confidence": confidence})


def _no_context(p: Policy) -> Policy:
    context = {n: c.model_copy(update={"enabled": False}) for n, c in p.context.items()}
    tasks = {n: t.model_copy(update={"lookup_on_escalation": False}) for n, t in p.tasks.items()}
    return p.model_copy(update={"context": context, "tasks": tasks})


def _no_fast_lane(p: Policy) -> Policy:
    return p.model_copy(update={"fast_lane": p.fast_lane.model_copy(update={"enabled": False})})


def _no_task_policy(p: Policy) -> Policy:
    return p.model_copy(update={"tasks": {}})


VARIANTS: dict[str, Callable[[Policy], Policy]] = {
    "no_verifier": _no_verifier,
    "no_escalation": _no_escalation,
    "no_hard_checks": _no_hard_checks,
    "no_context": _no_context,
    "no_fast_lane": _no_fast_lane,
    "no_task_policy": _no_task_policy,
}


def with_threshold(p: Policy, threshold: float, mode: str = "balanced") -> Policy:
    """The policy with another confidence bar for `mode` (the cost/accuracy dial)."""
    modes = dict(p.modes)
    modes[mode] = modes[mode].model_copy(update={"threshold": threshold})
    return p.model_copy(update={"modes": modes})


class System(Protocol):
    name: str

    def config(self) -> dict[str, Any]: ...

    async def answer(self, item: BenchItem) -> SystemAnswer: ...


class NeuroRouteSystem:
    """The production ladder, called in-process."""

    def __init__(
        self, ladder: EscalationLadder, mode: RoutingMode = "balanced", name: str | None = None
    ) -> None:
        self.ladder = ladder
        self.mode = mode
        self.name = name or ("neuroroute" if mode == "balanced" else f"neuroroute_{mode}")

    def config(self) -> dict[str, Any]:
        tiers = {t: tier_model(t, self.ladder.policy, self.ladder.settings)
                 for t in self.ladder.policy.tiers}  # fmt: skip
        return {
            "type": "neuroroute", "mode": self.mode, "tiers": tiers,
            "embedding": self.ladder.settings.embedding_model,
            "policy": self.ladder.policy.model_dump(mode="json"),
            "max_cost": self.ladder.settings.max_cost_per_query_usd,
            "max_latency_ms": self.ladder.settings.max_latency_ms,
        }  # fmt: skip

    async def answer(self, item: BenchItem) -> SystemAnswer:
        result = await self.ladder.route(item.query, self.mode, load_attachments(item) or None)
        llm_calls = sum(1 for n in result.nodes if n.kind.value == "llm")
        return SystemAnswer(
            answer=result.answer,
            cost_usd=result.total_cost_usd,
            latency_ms=result.total_latency_ms,
            escalations=result.escalations,
            tiers=[a.tier for a in result.attempts],
            stop_reason=result.stop_reason,
            confidence=result.confidence,
            calls=llm_calls,
            error="all attempts failed" if result.stop_reason == "error" else None,
        )


def load_attachments(item: BenchItem) -> list[Attachment]:
    """Read an item's media files (paths are relative to the repository root)."""
    return [
        Attachment(
            filename=Path(rel).name,
            content_type=mimetypes.guess_type(rel)[0] or "",
            data=(ROOT / rel).read_bytes(),
        )
        for rel in item.attachments
    ]


def config_hash(config: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()[:16]


def build_systems(
    names: list[str],
    settings: Settings,
    modes: list[RoutingMode] | None = None,
    variants: list[str] | None = None,
    thresholds: list[float] | None = None,
) -> tuple[list[System], AdapterRegistry]:
    """Instantiate the requested systems. Returns them and the registry to close.

    `variants` (names in VARIANTS) and `thresholds` add NeuroRoute systems built from the
    default policy with one stage off or another confidence bar.
    """
    policy: Policy = cached_policy(settings.policies_path)
    registry = AdapterRegistry(settings)
    vision_model = str(settings.model_spec("model_vision")) if settings.model_vision else None
    converter = AttachmentConverter(
        {
            NodeKind.VISION: VisionHandler(registry),
            NodeKind.AUDIO: AudioHandler(WhisperTranscriber(settings.whisper_model)),
        },
        vision_model,
    )
    systems: list[System] = []
    for name in names:
        if name == "neuroroute":
            ladder, _ = build_router(settings, MemoryTelemetryStore())
            systems.extend(NeuroRouteSystem(ladder, mode) for mode in modes or ["balanced"])
        elif name in ("fixed_small", "fixed_mid", "fixed_large"):
            tier = {"fixed_small": 1, "fixed_mid": 2, "fixed_large": 3}[name]
            model = tier_model(tier, policy, settings)
            systems.append(
                FixedTierBaseline(name, tier, model, registry, policy, converter=converter)
            )
        elif name == "fixed_large_full":
            embedder = registry.embedder()
            if embedder is None:
                raise ValueError("fixed_large_full needs EMBEDDING_MODEL")
            chunks = load_corpus(CORPUS_DIR)
            if not chunks:
                raise ValueError(f"no corpus in {CORPUS_DIR}; run benchmark.datasets.build")
            retriever = Retriever(chunks, embedder, CACHE_DIR / "corpus_vectors.json")
            systems.append(
                FixedLargeFullBaseline(
                    name,
                    tier_model(3, policy, settings),
                    str(settings.model_spec("model_verifier")),
                    registry,
                    policy,
                    retriever,
                    converter=converter,
                )  # fmt: skip
            )
        else:
            raise ValueError(f"unknown system '{name}' (choose from {', '.join(ALL_SYSTEMS)})")
    for variant in variants or []:
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant '{variant}' (choose from {', '.join(VARIANTS)})")
        ladder, _ = build_router(settings, MemoryTelemetryStore(), policy=VARIANTS[variant](policy))
        systems.append(NeuroRouteSystem(ladder, name=f"neuroroute-{variant}"))
    for threshold in thresholds or []:
        ladder, _ = build_router(
            settings, MemoryTelemetryStore(), policy=with_threshold(policy, threshold)
        )
        systems.append(NeuroRouteSystem(ladder, name=f"neuroroute-bar{threshold:.2f}"))
    return systems, registry
