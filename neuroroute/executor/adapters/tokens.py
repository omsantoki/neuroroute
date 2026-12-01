"""Local token counting used when a provider does not report usage."""

from __future__ import annotations

import math
from collections.abc import Iterable
from functools import lru_cache
from typing import Any

_ENCODING_NAME = "o200k_base"
_PER_MESSAGE_OVERHEAD = 4


@lru_cache(maxsize=1)
def _encoding() -> Any | None:
    try:
        import tiktoken

        return tiktoken.get_encoding(_ENCODING_NAME)
    except Exception:  # offline or encoding not cached
        return None


def count_tokens(text: str) -> int:
    """Count tokens with tiktoken, or estimate as ceil(chars / 4) if unavailable."""
    if not text:
        return 0
    enc = _encoding()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    return max(1, math.ceil(len(text) / 4))


def count_message_tokens(messages: Iterable[dict[str, Any]]) -> int:
    """Approximate prompt tokens for a list of chat messages."""
    total = 0
    for message in messages:
        content = message.get("content", "")
        if isinstance(content, list):  # multi-part content: count the text parts
            content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
        total += count_tokens(str(content)) + _PER_MESSAGE_OVERHEAD
    return total
