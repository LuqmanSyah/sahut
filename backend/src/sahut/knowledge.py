import asyncio
import logging
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from .config import DOCUMENTS, Settings
from .database import Document, DocumentVersion, KnowledgeChunk
from .documents import document_paths, document_type, parse_content
from .embedding import Vectors
from .models import ChatMessage, Chunk, DocumentType, RetrievedChunk
from .retrieval import Encoder, search_queries

logger = logging.getLogger("sahut")
ADMIN_ANSWER = "Jawaban admin"


class TextEncoder(Encoder, Protocol):
    def count(self, text: str) -> int: ...


class PgIndex:
    def __init__(
        self, engine: AsyncEngine, encoder: Encoder, embedding_model: str
    ) -> None:
        self.engine = engine
        self.encoder = encoder
        self.embedding_model = embedding_model

    async def search(
        self, message: str, history: list[ChatMessage], top_k: int
    ) -> list[RetrievedChunk]:
        vectors = await asyncio.to_thread(
            self.encoder.encode, search_queries(message, history), query=True
        )
        # Skor potongan adalah yang tertinggi dari semua kueri, sama dengan Index.
        score = 1 - func.least(
            *(KnowledgeChunk.embedding.cosine_distance(v) for v in vectors)
        )
        statement = (
            select(
                KnowledgeChunk.id,
                KnowledgeChunk.heading,
                KnowledgeChunk.content,
                Document.type,
                Document.title,
                score.label("score"),
            )
            # Potongan tanpa dokumen berasal dari jawaban admin.
            .outerjoin(
                DocumentVersion,
                KnowledgeChunk.document_version_id == DocumentVersion.id,
            )
            .outerjoin(Document, DocumentVersion.document_id == Document.id)
            .where(
                KnowledgeChunk.is_active,
                KnowledgeChunk.embedding_model == self.embedding_model,
            )
            .order_by(score.desc(), KnowledgeChunk.id)
            .limit(top_k)
        )
        async with self.engine.connect() as connection:
            rows = (await connection.execute(statement)).all()
        return [
            RetrievedChunk(
                id=row.id,
                document_type=row.type or "admin_answer",
                document_title=row.title or ADMIN_ANSWER,
                heading=row.heading,
                content=row.content,
                embedding_model=self.embedding_model,
                score=row.score,
            )
            for row in rows
        ]


async def add_document(
    session: AsyncSession,
    filename: str,
    raw: bytes,
    kind: DocumentType,
    chunks: list[Chunk],
) -> DocumentVersion:
    """Simpan dokumen baru berstatus processing. Transaksi diselesaikan pemanggil."""
    document = Document(type=kind, title=chunks[0].document_title, is_active=False)
    session.add(document)
    await session.flush()
    return await add_version(session, document.id, filename, raw)


async def add_version(
    session: AsyncSession, document_id: UUID, filename: str, raw: bytes
) -> DocumentVersion:
    """Simpan versi berikutnya. Versi yang aktif tetap dipakai sampai ini selesai."""
    last = await session.scalar(
        select(func.max(DocumentVersion.version_no)).where(
            DocumentVersion.document_id == document_id
        )
    )
    version = DocumentVersion(
        document_id=document_id,
        version_no=(last or 0) + 1,
        filename=filename,
        content=raw.decode("utf-8-sig"),
        status="processing",
    )
    session.add(version)
    await session.flush()
    return version


async def stop_using(session: AsyncSession, document_id: UUID) -> None:
    """Matikan semua potongan dokumen. Isinya disimpan untuk sitasi yang lama."""
    versions = select(DocumentVersion.id).where(
        DocumentVersion.document_id == document_id
    )
    await session.execute(
        update(KnowledgeChunk)
        .where(KnowledgeChunk.document_version_id.in_(versions))
        .values(is_active=False)
    )


async def process_version(
    engine: AsyncEngine, encoder: TextEncoder, settings: Settings, version_id: UUID
) -> Literal["active", "failed"] | None:
    """Embed satu versi lalu aktifkan semua potongannya sekaligus."""

    def embed(
        filename: str, content: str, kind: DocumentType
    ) -> tuple[list[Chunk], Vectors]:
        chunks = parse_content(
            filename, content.encode(), kind, encoder.count, settings.chunk_max_tokens
        )
        return chunks, encoder.encode([c.content for c in chunks], query=False)

    async with AsyncSession(engine) as session:
        row = (
            await session.execute(
                select(DocumentVersion.filename, DocumentVersion.content, Document.type)
                .join(Document, DocumentVersion.document_id == Document.id)
                .where(
                    DocumentVersion.id == version_id,
                    DocumentVersion.status == "processing",
                )
            )
        ).one_or_none()
    if row is None:
        return None
    try:
        chunks, vectors = await asyncio.to_thread(embed, *row)
        async with AsyncSession(engine) as session, session.begin():
            version = await _lock(session, version_id)
            if version is None:
                return None
            await stop_using(session, version.document_id)
            await session.execute(
                update(DocumentVersion)
                .where(
                    DocumentVersion.document_id == version.document_id,
                    DocumentVersion.status == "active",
                )
                .values(status="replaced")
            )
            session.add_all(
                KnowledgeChunk(
                    document_version_id=version_id,
                    heading=chunk.heading,
                    content=chunk.content,
                    embedding=vector.tolist(),
                    embedding_model=settings.embedding_model,
                    is_active=True,
                )
                for chunk, vector in zip(chunks, vectors, strict=True)
            )
            version.status = "active"
            document = await session.get_one(Document, version.document_id)
            document.is_active = True
            document.title = chunks[0].document_title
        return "active"
    except Exception as exc:
        logger.error(
            "dokumen gagal version=%s error=%s", version_id, type(exc).__name__
        )
        reason = (
            str(exc)
            if type(exc) is ValueError
            else "Dokumen gagal diproses. Coba unggah lagi."
        )
    async with AsyncSession(engine) as session, session.begin():
        version = await _lock(session, version_id)
        if version is None:
            return None
        version.status = "failed"
        version.error_message = reason
    return "failed"


async def _lock(session: AsyncSession, version_id: UUID) -> DocumentVersion | None:
    return await session.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.id == version_id, DocumentVersion.status == "processing")
        .with_for_update()
    )


async def pending_versions(engine: AsyncEngine) -> list[UUID]:
    async with engine.connect() as connection:
        result = await connection.scalars(
            select(DocumentVersion.id)
            .where(DocumentVersion.status == "processing")
            .order_by(DocumentVersion.created_at)
        )
        return list(result)


async def add_example_documents(
    session: AsyncSession,
    encoder: TextEncoder,
    settings: Settings,
    directory: Path = DOCUMENTS,
) -> dict[str, UUID]:
    """Simpan isi folder berstatus processing. Hasilnya ID versi tiap berkas."""
    versions = {}
    for path in document_paths(directory):
        raw, kind = path.read_bytes(), document_type(path)
        chunks = parse_content(
            path.name, raw, kind, encoder.count, settings.chunk_max_tokens
        )
        version = await add_document(session, path.name, raw, kind, chunks)
        versions[path.name] = version.id
    return versions


async def replace_documents(
    engine: AsyncEngine,
    encoder: TextEncoder,
    settings: Settings,
    directory: Path = DOCUMENTS,
) -> int:
    """Kosongkan database evaluasi, muat isi folder, lalu kembalikan jumlah potongan."""
    async with engine.begin() as connection:
        name = await connection.scalar(select(func.current_database()))
        if not str(name).endswith(("_eval", "_test")):
            raise ValueError("Hanya database evaluasi yang boleh dikosongkan.")
        await connection.execute(text("TRUNCATE documents, failed_questions CASCADE"))
    async with AsyncSession(engine) as session, session.begin():
        versions = await add_example_documents(session, encoder, settings, directory)
    for name, version_id in versions.items():
        if await process_version(engine, encoder, settings, version_id) != "active":
            raise ValueError(f"Dokumen {name} gagal diproses.")
    async with engine.connect() as connection:
        return (
            await connection.scalar(select(func.count()).select_from(KnowledgeChunk))
            or 0
        )
