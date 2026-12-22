import asyncio
from pathlib import Path
from typing import Protocol

import numpy as np

from .config import DOCUMENTS, Settings
from .documents import parse_document
from .embedding import Embedder, Vectors
from .models import ChatMessage, Chunk, RetrievedChunk


class Encoder(Protocol):
    def encode(self, texts: list[str], *, query: bool) -> Vectors: ...


class Index:
    def __init__(self, chunks: list[Chunk], encoder: Encoder) -> None:
        if not chunks:
            raise ValueError("Tidak ada potongan dokumen.")
        self.chunks = chunks
        self.encoder = encoder
        self.vectors = encoder.encode([c.content for c in chunks], query=False)

    def search_sync(
        self, message: str, history: list[ChatMessage], top_k: int
    ) -> list[RetrievedChunk]:
        previous = next(
            (m.body for m in reversed(history) if m.sender == "customer"), None
        )
        queries = [message]
        if previous:
            queries.append(f"{previous} {message}")
        vectors = self.encoder.encode(queries, query=True)
        scores = (vectors @ self.vectors.T).max(axis=0)
        return [
            RetrievedChunk(
                **self.chunks[i].model_dump(exclude={"score"}), score=float(scores[i])
            )
            for i in np.argsort(-scores, stable=True)[:top_k]
        ]

    async def search(
        self, message: str, history: list[ChatMessage], top_k: int
    ) -> list[RetrievedChunk]:
        return await asyncio.to_thread(self.search_sync, message, history, top_k)


def build_index(settings: Settings, directory: Path = DOCUMENTS) -> Index:
    encoder = Embedder(settings)
    chunks = []
    for path in sorted(directory.iterdir()):
        if path.is_file() and not path.name.startswith("."):
            for chunk in parse_document(path, encoder.count, settings.chunk_max_tokens):
                chunk.embedding_model = settings.embedding_model
                chunks.append(chunk)
    return Index(chunks, encoder)
