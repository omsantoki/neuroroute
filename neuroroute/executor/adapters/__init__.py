"""Async provider adapters behind one LLMAdapter interface."""

from neuroroute.executor.adapters.base import (
    AdapterError,
    AdapterTimeoutError,
    CompletionOptions,
    CompletionResult,
    LLMAdapter,
    RawCompletion,
    TransientAdapterError,
)
from neuroroute.executor.adapters.embeddings import Embedder, EmbeddingResult, OpenAIEmbedder
from neuroroute.executor.adapters.registry import AdapterRegistry, ProviderNotConfiguredError

__all__ = [
    "AdapterError",
    "AdapterRegistry",
    "AdapterTimeoutError",
    "CompletionOptions",
    "CompletionResult",
    "Embedder",
    "EmbeddingResult",
    "LLMAdapter",
    "OpenAIEmbedder",
    "ProviderNotConfiguredError",
    "RawCompletion",
    "TransientAdapterError",
]
