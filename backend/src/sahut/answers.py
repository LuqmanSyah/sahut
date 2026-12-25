"""Jawaban admin: satu-satunya jalur ke knowledge base selain dokumen (AB-08)."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from .config import Settings
from .database import FailedQuestion, KnowledgeAnswer, KnowledgeChunk
from .knowledge import ADMIN_ANSWER, TextEncoder
from .retrieval import Encoder


class InvalidState(Exception):
    """Aksi tidak cocok dengan status pertanyaannya. Pesannya ditampilkan ke admin."""


def answer_text(question: str, answer: str) -> str:
    """Teks yang dibaca LLM. Satu jawaban selalu satu potongan."""
    return f"{ADMIN_ANSWER}\n{question}\n{answer}"


def fits(encoder: TextEncoder, settings: Settings, question: str, answer: str) -> bool:
    text = "passage: " + answer_text(question, answer)
    return encoder.count(text) <= settings.chunk_max_tokens


async def lock_question(
    session: AsyncSession, question_id: UUID
) -> tuple[FailedQuestion, KnowledgeAnswer | None] | None:
    """Pertanyaan beserta jawabannya, dikunci sampai transaksi pemanggil selesai."""
    item = await session.get(FailedQuestion, question_id, with_for_update=True)
    if item is None:
        return None
    return item, await session.scalar(
        select(KnowledgeAnswer).where(KnowledgeAnswer.failed_question_id == item.id)
    )


def save_draft(
    session: AsyncSession,
    item: FailedQuestion,
    saved: KnowledgeAnswer | None,
    question: str,
    answer: str,
) -> None:
    """Simpan draf. Jawaban yang sudah disetujui tetap dipakai AI apa adanya."""
    if item.status == "ignored":
        raise InvalidState("Kembalikan dulu pertanyaan ini sebelum menulis jawaban.")
    if saved is None:
        saved = KnowledgeAnswer(failed_question_id=item.id, is_active=False)
        session.add(saved)
    saved.question, saved.draft_answer = question, answer
    if item.status == "new":
        item.status = "draft"


def ignore(item: FailedQuestion) -> None:
    if item.status not in ("new", "draft"):
        raise InvalidState("Hanya pertanyaan yang belum disetujui yang bisa diabaikan.")
    item.status = "ignored"


def restore(item: FailedQuestion, answer: KnowledgeAnswer | None) -> None:
    if item.status != "ignored":
        raise InvalidState("Pertanyaan ini tidak sedang diabaikan.")
    item.status = "draft" if answer else "new"


async def deactivate(session: AsyncSession, answer: KnowledgeAnswer | None) -> None:
    if answer is None or not answer.is_active:
        raise InvalidState("Jawaban ini sudah tidak dipakai AI.")
    answer.is_active = False
    await _stop_using(session, answer.id)


async def _stop_using(session: AsyncSession, answer_id: UUID) -> None:
    await session.execute(
        update(KnowledgeChunk)
        .where(KnowledgeChunk.knowledge_answer_id == answer_id)
        .values(is_active=False)
    )


async def _lock_draft(
    session: AsyncSession, question_id: UUID, question: str, answer: str
) -> tuple[FailedQuestion, KnowledgeAnswer]:
    """Draf yang isinya masih sama dengan yang diperiksa admin."""
    item, saved = await lock_question(session, question_id) or (None, None)
    if (
        item is None
        or item.status == "ignored"
        or saved is None
        or saved.draft_answer is None
    ):
        raise InvalidState("Belum ada draf yang bisa disetujui.")
    if (saved.question, saved.draft_answer) != (question, answer):
        raise InvalidState(
            "Draf yang tersimpan berbeda dari yang kamu lihat. Periksa lagi, lalu setujui."
        )
    return item, saved


async def approve(
    engine: AsyncEngine,
    encoder: Encoder,
    settings: Settings,
    question_id: UUID,
    question: str,
    answer: str,
    admin_id: UUID | None = None,
) -> None:
    """Embed draf, lalu pakai menggantikan jawaban lama dalam satu transaksi.

    `question` dan `answer` adalah draf yang dilihat admin. Jika embedding gagal,
    tidak ada yang berubah dan drafnya tetap ada.
    """
    async with AsyncSession(engine) as session:
        await _lock_draft(session, question_id, question, answer)
    # Yang dicocokkan dengan pesan pelanggan hanya pertanyaannya. Judul "Jawaban admin"
    # dan isi jawabannya membuat potongan ini kalah dari dokumen yang tidak relevan.
    vectors = await asyncio.to_thread(encoder.encode, [question], query=False)
    async with AsyncSession(engine) as session, session.begin():
        # Drafnya bisa berubah selama di-embed.
        item, saved = await _lock_draft(session, question_id, question, answer)
        await _stop_using(session, saved.id)
        saved.approved_answer, saved.draft_answer = answer, None
        saved.approved_by, saved.approved_at = admin_id, datetime.now(UTC)
        saved.is_active = True
        item.status = "approved"
        # Database menolak potongan aktif sebelum approved_at tersimpan.
        await session.flush()
        session.add(
            KnowledgeChunk(
                knowledge_answer_id=saved.id,
                heading=question,
                content=answer_text(question, answer),
                embedding=vectors[0].tolist(),
                embedding_model=settings.embedding_model,
                is_active=True,
            )
        )
