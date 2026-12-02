from __future__ import annotations

from neuroroute.config import Settings
from neuroroute.escalation.ladder import EscalationLadder
from neuroroute.executor.audio import AudioHandler
from neuroroute.executor.multimodal import (
    AttachmentConverter,
    attachment_kind,
    augment_query,
    conversion_graph,
)
from neuroroute.executor.nodes import LLMNodeHandler, SelfConsistencyHandler
from neuroroute.executor.vision import VisionHandler, data_url
from neuroroute.planner.policy import load_policy
from neuroroute.types import Attachment, NodeKind, NodeResult
from tests.conftest import FAKE_KEY
from tests.fakes import FakeAdapter, FakeAdapters, FakeEmbedder

PNG = Attachment(filename="receipt.png", content_type="image/png", data=b"\x89PNG fake")
WAV = Attachment(filename="note.wav", data=b"RIFF fake")
TXT = Attachment(filename="notes.txt", content_type="text/plain", data=b"hello")


class FakeTranscriber:
    model_ref = "local:fake-whisper"

    async def transcribe(self, attachment: Attachment) -> str:
        return "Please book the room for Thursday."


def test_attachment_kinds_and_graph() -> None:
    assert [attachment_kind(a) for a in (PNG, WAV, TXT)] == ["image", "audio", None]
    graph, notes = conversion_graph([PNG, WAV, TXT], "openai:vision")
    assert [n.id for n in graph.nodes] == ["vision_0", "audio_1"]
    assert notes == ["ignored notes.txt: unsupported file type"]
    assert conversion_graph([PNG], None)[0] is None


def test_data_url_and_augment() -> None:
    assert data_url(PNG).startswith("data:image/png;base64,")
    result = NodeResult(node_id="audio_0", kind=NodeKind.AUDIO, output="hi there",
                        data={"label": "Audio transcript", "filename": "a.wav"})  # fmt: skip
    assert augment_query("Q?", {"audio_0": result}) == "Q?\n\n[Audio transcript: a.wav]\nhi there"


def _handlers(vision: FakeAdapter):
    return {
        NodeKind.VISION: VisionHandler(FakeAdapters({"openai:vision": vision})),
        NodeKind.AUDIO: AudioHandler(FakeTranscriber()),
    }


async def test_converter_runs_vision_and_audio() -> None:
    vision = FakeAdapter("vision", ["TOTAL $9.75"])
    conversion = await AttachmentConverter(_handlers(vision), "openai:vision").convert(
        "What is the total?", [PNG, WAV]
    )
    assert "TOTAL $9.75" in conversion.query and "Thursday" in conversion.query
    assert conversion.kinds == ["audio", "image"] and conversion.cost_usd >= 0
    image_part = vision.calls[0][1]["content"][1]
    assert image_part["type"] == "image_url"


async def test_ladder_converts_then_routes() -> None:
    policy = load_policy()
    vision = FakeAdapter("vision", ["Receipt. TOTAL $9.75"])
    t1 = FakeAdapter("t1", ["Final answer: 9.75"])
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                        model_tier2="openai:t2", model_tier3="openai:t3",
                        model_vision="openai:vision")  # fmt: skip
    handlers = {
        **_handlers(vision),
        NodeKind.LLM: LLMNodeHandler(FakeAdapters({"openai:t1": t1, "openai:vision": vision})),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, FakeEmbedder()),
    }
    ladder = EscalationLadder(settings, policy, handlers)
    result = await ladder.route("What is the total on this receipt?", attachments=[PNG, TXT])
    assert result.path[0] == "vision_0"
    assert "image" in result.profile.modality
    assert result.notes == ["ignored notes.txt: unsupported file type"]
    assert "TOTAL $9.75" in t1.calls[0][-1]["content"]
    assert result.answer == "Final answer: 9.75"
