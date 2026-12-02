"""Turn attachments into text before routing.

Images -> description (vision model), audio -> transcript (local whisper),
PDF -> text layer (local, no model call).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePath

from neuroroute.executor.runner import DagRunner, EventSink, NodeHandler, RunContext
from neuroroute.types import Attachment, ExecutionGraph, ExecutionNode, NodeKind, NodeResult

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm", ".aac", ".aiff"}


def attachment_kind(attachment: Attachment) -> str | None:
    mime = attachment.content_type.lower()
    suffix = PurePath(attachment.filename.lower()).suffix
    if mime.startswith("image/") or suffix in IMAGE_EXT:
        return "image"
    if mime.startswith("audio/") or suffix in AUDIO_EXT:
        return "audio"
    if mime == "application/pdf" or suffix == ".pdf":
        return "pdf"
    return None


def conversion_graph(
    attachments: list[Attachment], vision_model: str | None
) -> tuple[ExecutionGraph | None, list[str]]:
    """One independent node per supported attachment; notes for the ignored ones."""
    nodes: list[ExecutionNode] = []
    notes: list[str] = []
    for index, attachment in enumerate(attachments):
        kind = attachment_kind(attachment)
        if kind == "image" and vision_model:
            nodes.append(ExecutionNode(id=f"vision_{index}", kind=NodeKind.VISION,
                                       model=vision_model, params={"index": index}))  # fmt: skip
        elif kind == "image":
            notes.append(f"ignored {attachment.filename}: no vision model configured")
        elif kind == "audio":
            nodes.append(ExecutionNode(id=f"audio_{index}", kind=NodeKind.AUDIO,
                                       params={"index": index}))  # fmt: skip
        elif kind == "pdf":
            nodes.append(ExecutionNode(id=f"pdf_{index}", kind=NodeKind.TOOL,
                                       params={"tool": "pdf_text", "index": index}))  # fmt: skip
        else:
            notes.append(f"ignored {attachment.filename}: unsupported file type")
    return (ExecutionGraph(nodes=nodes) if nodes else None), notes


def augment_query(query: str, results: Mapping[str, NodeResult]) -> str:
    parts = [query]
    for result in results.values():
        if result.ok and result.output.strip():
            label = result.data.get("label", "Attachment")
            parts.append(f"[{label}: {result.data.get('filename', '')}]\n{result.output.strip()}")
    return "\n\n".join(parts)


@dataclass
class Conversion:
    query: str
    results: dict[str, NodeResult] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)

    @property
    def cost_usd(self) -> float:
        return sum(r.cost_usd for r in self.results.values())


class AttachmentConverter:
    """Runs the conversion graph with the vision/audio handlers that are available."""

    def __init__(self, handlers: Mapping[NodeKind, NodeHandler], vision_model: str | None) -> None:
        self.handlers = dict(handlers)
        self.vision_model = vision_model if NodeKind.VISION in self.handlers else None

    async def convert(
        self,
        query: str,
        attachments: list[Attachment],
        *,
        query_id: str = "",
        sink: EventSink | None = None,
        deadline_s: float | None = None,
    ) -> Conversion:
        graph, notes = conversion_graph(attachments, self.vision_model)
        for kind, label, missing in (
            (NodeKind.AUDIO, "audio", "no transcriber"),
            (NodeKind.TOOL, "pdf", "no PDF reader"),
        ):
            if kind in self.handlers or graph is None:
                continue
            notes += [f"ignored {label} attachment {n.params['index']}: {missing}"
                      for n in graph.nodes if n.kind is kind]  # fmt: skip
            kept = [n for n in graph.nodes if n.kind is not kind]
            graph = ExecutionGraph(nodes=kept) if kept else None
        kinds = sorted({k for a in attachments if (k := attachment_kind(a))})
        if graph is None:
            return Conversion(query=query, notes=notes, kinds=kinds)
        ctx = RunContext(query_id=query_id, query=query, metadata={"attachments": attachments})
        results = await DagRunner(self.handlers, sink=sink).run(graph, ctx, deadline_s=deadline_s)
        notes += [f"{r.node_id} failed: {r.error}" for r in results.values() if r.error]
        return Conversion(augment_query(query, results), results, notes, kinds)
