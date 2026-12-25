import asyncio
from pathlib import Path
from uuid import UUID

import pytest
from encoders import FakeEncoder
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from sahut.answers import approve, save_draft
from sahut.config import DOCUMENTS, Settings
from sahut.database import FailedQuestion
from sahut.documents import parse_content, parse_document
from sahut.knowledge import (
    PgIndex,
    add_document,
    pending_versions,
    process_version,
    replace_documents,
)
from sahut.models import ChatMessage
from sahut.retrieval import Index

FAQ = b"# FAQ Toko\n\n## Bisa COD?\nTidak menerima COD.\n\n## Lama kirim\nDua hari.\n"
MODEL = "intfloat/multilingual-e5-small"


async def add(engine: AsyncEngine, raw: bytes = FAQ) -> UUID:
    chunks = parse_content("faq.md", raw, "faq", FakeEncoder().count)
    async with AsyncSession(engine) as session, session.begin():
        return (await add_document(session, "faq.md", raw, "faq", chunks)).id


async def row(engine: AsyncEngine, query: str) -> tuple[object, ...]:
    async with engine.connect() as connection:
        return tuple((await connection.execute(text(query))).one())


STATE = (
    "SELECT v.status, v.error_message, d.is_active, "
    "(SELECT count(*) FROM knowledge_chunks) "
    "FROM document_versions v JOIN documents d ON d.id = v.document_id"
)


@pytest.mark.parametrize(
    "history",
    [
        [],
        [
            ChatMessage(sender="customer", body="Berapa harga Outer Rajut Petang?"),
            ChatMessage(sender="ai", body="Harganya Rp249.000."),
        ],
    ],
)
def test_same_result_as_memory_index(
    engine: AsyncEngine, settings: Settings, history: list[ChatMessage]
) -> None:
    encoder = FakeEncoder()
    memory = Index(
        [
            chunk
            for path in sorted(DOCUMENTS.iterdir())
            for chunk in parse_document(path, encoder.count)
        ],
        encoder,
    )

    async def scenario() -> None:
        total = await replace_documents(engine, encoder, settings)
        assert total == len(memory.chunks)
        index = PgIndex(engine, encoder, MODEL)
        expected = memory.search_sync("kalau warnanya ada apa aja?", history, 6)
        found = await index.search("kalau warnanya ada apa aja?", history, 6)
        assert [c.score for c in found] == pytest.approx(
            [c.score for c in expected], abs=1e-5
        )
        assert found[0].content == expected[0].content
        assert found[0].label == expected[0].label
        assert all(c.id for c in found)

    asyncio.run(scenario())


def test_document_is_used_only_when_active(
    engine: AsyncEngine, settings: Settings
) -> None:
    async def scenario() -> None:
        encoder = FakeEncoder()
        index = PgIndex(engine, encoder, MODEL)
        version = await add(engine)
        assert await index.search("COD", [], 6) == []
        assert await pending_versions(engine) == [version]
        assert await process_version(engine, encoder, settings, version) == "active"
        assert await row(engine, STATE) == ("active", None, True, 2)
        assert (await index.search("COD", [], 6))[0].heading == "Bisa COD?"
        # Pemrosesan kedua tidak boleh menggandakan potongan.
        assert await process_version(engine, encoder, settings, version) is None
        assert await pending_versions(engine) == []
        assert await PgIndex(engine, encoder, "model-lain").search("COD", [], 6) == []
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE knowledge_chunks SET is_active = false")
            )
        assert await index.search("COD", [], 6) == []

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (RuntimeError("rincian internal"), "Dokumen gagal diproses. Coba unggah lagi."),
        (ValueError("Baris 3: terlalu panjang."), "Baris 3: terlalu panjang."),
    ],
)
def test_failure_leaves_no_chunks(
    engine: AsyncEngine, settings: Settings, error: Exception, message: str
) -> None:
    async def scenario() -> None:
        encoder = FakeEncoder()
        encoder.error = error
        version = await add(engine)
        assert await process_version(engine, encoder, settings, version) == "failed"
        assert await row(engine, STATE) == ("failed", message, False, 0)

    asyncio.run(scenario())


def test_interrupted_document_stays_pending(
    engine: AsyncEngine, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        version = await add(engine)

        async def cancelled(*_: object) -> None:
            raise asyncio.CancelledError

        with monkeypatch.context() as patch:
            patch.setattr(asyncio, "to_thread", cancelled)
            with pytest.raises(asyncio.CancelledError):
                await process_version(engine, FakeEncoder(), settings, version)
        assert await pending_versions(engine) == [version]
        assert (
            await process_version(engine, FakeEncoder(), settings, version) == "active"
        )

    asyncio.run(scenario())


def test_replace_refuses_main_database(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock, MagicMock

    engine = MagicMock()
    connection = engine.begin.return_value.__aenter__.return_value
    connection.scalar = AsyncMock(return_value="sahut")
    connection.execute = AsyncMock()
    with pytest.raises(ValueError, match="evaluasi"):
        asyncio.run(replace_documents(engine, FakeEncoder(), settings, tmp_path))
    connection.execute.assert_not_awaited()


async def add_answer(
    engine: AsyncEngine, encoder: FakeEncoder, settings: Settings
) -> None:
    async with AsyncSession(engine) as session, session.begin():
        item = FailedQuestion(question="Lokasi toko?", status="new")
        session.add(item)
        await session.flush()
        uid = item.id
        save_draft(session, item, None, item.question, "Toko ada di Jalan Senja.")
    await approve(
        engine, encoder, settings, uid, "Lokasi toko?", "Toko ada di Jalan Senja."
    )


def test_search_includes_only_active_admin_answers(
    engine: AsyncEngine, settings: Settings
) -> None:
    async def scenario() -> None:
        encoder = FakeEncoder()
        index = PgIndex(engine, encoder, MODEL)
        await process_version(engine, encoder, settings, await add(engine))
        await add_answer(engine, encoder, settings)
        found = await index.search("Lokasi toko?", [], 6)
        (answer,) = [chunk for chunk in found if chunk.document_type == "admin_answer"]
        assert answer.label == "Jawaban admin" and "Jalan Senja" in answer.content
        assert sum(chunk.document_type == "faq" for chunk in found) == 2
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE knowledge_chunks SET is_active = false WHERE knowledge_answer_id IS NOT NULL"
                )
            )
        remaining = await index.search("Lokasi toko?", [], 6)
        assert [chunk.document_type for chunk in remaining] == ["faq", "faq"]

    asyncio.run(scenario())


def test_replace_documents_clears_previous_answers(
    engine: AsyncEngine, settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        encoder = FakeEncoder()
        await add_answer(engine, encoder, settings)
        assert await replace_documents(engine, encoder, settings, tmp_path) == 0
        assert await row(engine, "SELECT count(*) FROM knowledge_answers") == (0,)
        assert await row(engine, "SELECT count(*) FROM failed_questions") == (0,)

    asyncio.run(scenario())
