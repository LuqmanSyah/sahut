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


def search_queries(message: str, history: list[ChatMessage]) -> list[str]:
    previous = next((m.body for m in reversed(history) if m.sender == "customer"), None)
    return [message, f"{previous} {message}"] if previous else [message]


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
        vectors = self.encoder.encode(search_queries(message, history), query=True)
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
