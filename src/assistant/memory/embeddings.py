"""The embeddings abstraction and its default local implementation.

The vector store never chooses an embedding model itself - it receives an
:class:`EmbeddingProvider`, so the backing model is swappable (local ONNX
today; an API-backed provider would be a new class, not a refactor).

Swapping models invalidates existing vectors: embeddings from different
models are not comparable, so a model change requires re-embedding the
store (delete ``data/chroma`` and let consolidation rebuild it).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Turns texts into fixed-dimension vectors, batch at a time."""

    name: str
    """Identifies the backing model (stored alongside vectors for sanity checks)."""

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per input text, in order."""
        ...


class LocalOnnxEmbeddings:
    """Chroma's bundled all-MiniLM-L6-v2 ONNX model.

    Fully local - no API calls, keys, or per-token cost; the model
    (~80 MB) is downloaded once to the user cache on first use. Inference
    is synchronous CPU work, so it runs on a worker thread.
    """

    name = "onnx-minilm-l6-v2"

    def __init__(self) -> None:
        self._function: Any = None

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self._embed_sync, list(texts))

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        if self._function is None:
            # Imported lazily: pulling in chromadb's ONNX stack at app startup
            # would slow every boot, including ones that never embed.
            from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

            self._function = ONNXMiniLM_L6_V2()
        vectors = self._function(texts)
        return [[float(value) for value in vector] for vector in vectors]
