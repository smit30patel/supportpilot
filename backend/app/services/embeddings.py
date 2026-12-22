"""Turn text into vectors, locally and for free."""

import hashlib
import math
import re
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

from app.config import get_settings

DIMENSIONS = 384


class Embedder(Protocol):
    name: str

    def passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def query(self, text: str) -> list[float]: ...


class FastEmbedder:
    """BAAI/bge-small-en-v1.5 on the CPU. All vectors have length 1."""

    name = "BAAI/bge-small-en-v1.5"

    def __init__(self, cache_dir: str | None = None):
        from fastembed import TextEmbedding  # slow import, so only when needed

        self._model = TextEmbedding(self.name, cache_dir=cache_dir)

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(list(texts))]

    def query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class FakeEmbedder:
    """Counts words into buckets. Texts that share words score higher. For tests: no download."""

    name = "fake-words"

    def query(self, text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
        length = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / length for x in vector]

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.query(t) for t in texts]


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    if settings.embedder == "fake":
        return FakeEmbedder()
    return FastEmbedder(settings.embedding_cache_dir or None)
