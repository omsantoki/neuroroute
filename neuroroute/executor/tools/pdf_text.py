"""PDF input: extract the text layer locally (no model call, no OCR)."""

from __future__ import annotations

import io

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_CHARS = 20_000


class PdfTextError(ValueError):
    """The PDF could not be read or has no text layer."""


def extract_pdf_text(data: bytes, max_chars: int = MAX_CHARS) -> tuple[str, int]:
    """Text of every page (pages separated by blank lines) and the page count.

    The text is clipped to `max_chars`. Raises PdfTextError for unreadable,
    encrypted or image-only PDFs.
    """
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PdfTextError("PDF is encrypted")
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except PdfReadError as exc:
        raise PdfTextError(f"unreadable PDF ({exc})") from exc
    text = "\n\n".join(p for p in pages if p)
    if not text:
        raise PdfTextError("PDF has no extractable text (scanned image?)")
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + "\n[... truncated]"
    return text, len(pages)
