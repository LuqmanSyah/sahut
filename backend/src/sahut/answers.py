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
    """Teks yang di-embed dan dibaca LLM. Satu jawaban selalu satu potongan."""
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


async def approve(
    engine: AsyncEngine,
    encoder: Encoder,
    settings: Settings,
    question_id: UUID,
    admin_id: UUID | None = None,
) -> None:
    """Embed draf, lalu pakai menggantikan jawaban lama dalam satu transaksi.

    Jika embedding gagal, tidak ada yang berubah dan drafnya tetap ada.
    """
    async with AsyncSession(engine) as session:
        draft = (
            await session.execute(
                select(KnowledgeAnswer.question, KnowledgeAnswer.draft_answer)
                .join(FailedQuestion)
                .where(
                    FailedQuestion.id == question_id,
                    FailedQuestion.status != "ignored",
                )
            )
        ).one_or_none()
    question, text = draft or ("", None)
    if text is None:
        raise InvalidState("Belum ada draf yang bisa disetujui.")
    content = answer_text(question, text)
    vectors = await asyncio.to_thread(encoder.encode, [content], query=False)
    async with AsyncSession(engine) as session, session.begin():
        item, answer = await lock_question(session, question_id) or (None, None)
        # Yang dipakai AI harus persis sama dengan yang tadi di-embed.
        if (
            item is None
            or answer is None
            or item.status not in ("draft", "approved")
            or (answer.question, answer.draft_answer) != (question, text)
        ):
            raise InvalidState("Draf ini baru saja berubah. Periksa lagi isinya.")
        await _stop_using(session, answer.id)
        answer.approved_answer, answer.draft_answer = text, None
        answer.approved_by, answer.approved_at = admin_id, datetime.now(UTC)
        answer.is_active = True
        item.status = "approved"
        # Database menolak potongan aktif sebelum approved_at tersimpan.
        await session.flush()
        session.add(
            KnowledgeChunk(
                knowledge_answer_id=answer.id,
                heading=question,
                content=content,
                embedding=vectors[0].tolist(),
                embedding_model=settings.embedding_model,
                is_active=True,
            )
        )
