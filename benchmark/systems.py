"""Systems under evaluation: NeuroRoute (real wiring) and the fixed baselines."""

from __future__ import annotations

import hashlib
import json
import mimetypes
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


class System(Protocol):
    name: str

    def config(self) -> dict[str, Any]: ...

    async def answer(self, item: BenchItem) -> SystemAnswer: ...


class NeuroRouteSystem:
    """The production ladder, called in-process."""

    def __init__(self, ladder: EscalationLadder, mode: RoutingMode = "balanced") -> None:
        self.ladder = ladder
        self.mode = mode
        self.name = "neuroroute" if mode == "balanced" else f"neuroroute_{mode}"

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
    names: list[str], settings: Settings, modes: list[RoutingMode] | None = None
) -> tuple[list[System], AdapterRegistry]:
    """Instantiate the requested systems. Returns them and the registry to close."""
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
    return systems, registry
