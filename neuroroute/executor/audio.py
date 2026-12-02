"""Audio input: local transcription with faster-whisper."""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from neuroroute.executor.runner import RunContext
from neuroroute.types import Attachment, ExecutionNode, NodeResult


class Transcriber(Protocol):
    model_ref: str

    async def transcribe(self, attachment: Attachment) -> str: ...


class WhisperTranscriber:
    """faster-whisper on CPU (int8). The model is loaded on first use, in a worker thread."""

    def __init__(self, model_size: str = "base") -> None:
        self.model_size = model_size
        self.model_ref = f"local:faster-whisper-{model_size}"
        self._model: Any | None = None
        self._lock = asyncio.Lock()

    def _load(self) -> Any:
        from faster_whisper import WhisperModel

        return WhisperModel(self.model_size, device="cpu", compute_type="int8")

    def _run(self, path: str) -> str:
        assert self._model is not None
        segments, _ = self._model.transcribe(path, beam_size=1, vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()

    async def transcribe(self, attachment: Attachment) -> str:
        async with self._lock:
            if self._model is None:
                self._model = await asyncio.to_thread(self._load)
        suffix = Path(attachment.filename).suffix or ".wav"
        with tempfile.NamedTemporaryFile(suffix=suffix) as handle:
            handle.write(attachment.data)
            handle.flush()
            return await asyncio.to_thread(self._run, handle.name)


class AudioHandler:
    """Node handler for `audio` nodes; the attachment index is in `node.params`."""

    def __init__(self, transcriber: Transcriber) -> None:
        self.transcriber = transcriber

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        attachment: Attachment = ctx.metadata["attachments"][node.params["index"]]
        text = await self.transcriber.transcribe(attachment)
        return NodeResult(
            node_id=node.id, kind=node.kind, model=self.transcriber.model_ref, output=text,
            data={"filename": attachment.filename, "label": "Audio transcript"},
        )  # fmt: skip
