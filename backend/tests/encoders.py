import hashlib

import numpy as np

from sahut.embedding import Vectors


class FakeEncoder:
    """Vektor kantong kata 384 dimensi: kata yang sama membuat teks berdekatan."""

    def __init__(self) -> None:
        self.error: Exception | None = None

    def count(self, text: str) -> int:
        return len(text.split())

    def encode(self, texts: list[str], *, query: bool) -> Vectors:
        if self.error:
            raise self.error
        vectors = np.full((len(texts), 384), 1e-3, dtype=np.float32)
        for row, text in zip(vectors, texts, strict=True):
            for word in text.casefold().replace("?", " ").split():
                row[int(hashlib.sha256(word.encode()).hexdigest(), 16) % 384] += 1
        return np.asarray(
            vectors / np.linalg.norm(vectors, axis=1, keepdims=True), dtype=np.float32
        )
