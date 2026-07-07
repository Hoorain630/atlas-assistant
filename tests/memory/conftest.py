"""Shared fixtures for memory tests."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence


class FakeEmbeddings:
    """Deterministic, dependency-free embeddings for tests.

    Each word hashes to a dimension; vectors are L2-normalized bags of
    words. Texts sharing words are cosine-similar, disjoint texts are
    (near-)orthogonal - enough structure to exercise storage, dedupe,
    retrieval ranking, and thresholds without downloading a real model.
    """

    name = "fake-bow-128"
    _DIM = 128

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self._DIM
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.md5(word.encode()).hexdigest()
            vector[int(digest, 16) % self._DIM] += 1.0
        norm = math.sqrt(sum(component * component for component in vector)) or 1.0
        return [component / norm for component in vector]
