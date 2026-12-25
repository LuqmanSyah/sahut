from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Select, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from .. import answers
from ..database import FailedQuestion, Handoff, KnowledgeAnswer
from ..models import Reason
from ..privacy import mask_personal_data
from .deps import CurrentSession, Services, ServicesDep, current_session
from .errors import ApiError, log_exception
from .paging import BY_TIME, decode_cursor, encode_cursor
from .schemas import DraftIn, QuestionList, QuestionOut, QuestionStatus

router = APIRouter(prefix="/failed-questions", dependencies=[Depends(current_session)])


def _query() -> Select[FailedQuestion, KnowledgeAnswer, Reason]:
    # Pengalihannya bisa sudah terhapus, sedangkan jawabannya tetap disimpan (NF-18).
    return (
        select(FailedQuestion, KnowledgeAnswer, Handoff.reason)
        .outerjoin(
            KnowledgeAnswer, KnowledgeAnswer.failed_question_id == FailedQuestion.id
        )
        .outerjoin(Handoff, FailedQuestion.handoff_id == Handoff.id)
    )


def _question_out(
    item: FailedQuestion, answer: KnowledgeAnswer | None, reason: Reason | None
) -> QuestionOut:
    return QuestionOut.model_validate(
        {
            "id": item.id,
            "status": item.status,
            "customer_message": item.question,
            "handoff_id": item.handoff_id,
            "reason": reason,
            "question": answer and answer.question,
            "draft_answer": answer and answer.draft_answer,
            "approved_answer": answer and answer.approved_answer,
            "is_active": answer is not None and answer.is_active,
            "created_at": item.created_at,
            "approved_at": answer and answer.approved_at,
        }
    )


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Pertanyaan tidak ditemukan.")


async def _lock(
    session: AsyncSession, question_id: UUID
) -> tuple[FailedQuestion, KnowledgeAnswer | None]:
    found = await answers.lock_question(session, question_id)
    if found is None:
        raise _not_found()
    return found


async def _read(services: Services, question_id: UUID) -> QuestionOut:
    async with AsyncSession(services.engine) as session:
        row = (
            await session.execute(_query().where(FailedQuestion.id == question_id))
        ).one_or_none()
    if row is None:
        raise _not_found()
    return _question_out(*row)


@router.get("", summary="Daftar pertanyaan gagal dijawab")
async def list_questions(
    services: ServicesDep,
    status: QuestionStatus = "new",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> QuestionList:
    query = _query().where(FailedQuestion.status == status)
    if cursor:
        query = query.where(
            tuple_(FailedQuestion.created_at, FailedQuestion.id)
            < tuple_(*decode_cursor(BY_TIME, cursor))
        )
    async with AsyncSession(services.engine) as session:
        rows = (
            await session.execute(
                query.order_by(
                    FailedQuestion.created_at.desc(), FailedQuestion.id.desc()
                ).limit(limit + 1)
            )
        ).all()
    following = None
    if len(rows) > limit:
        last = rows[limit - 1][0]
        following = encode_cursor(BY_TIME, (last.created_at, last.id))
    return QuestionList(
        items=[_question_out(*row) for row in rows[:limit]], next_cursor=following
    )


@router.get("/{question_id}", summary="Pertanyaan beserta draf dan jawabannya")
async def get_question(question_id: UUID, services: ServicesDep) -> QuestionOut:
    return await _read(services, question_id)


@router.put("/{question_id}/draft", summary="Simpan draf jawaban")
async def save_draft(
    question_id: UUID, payload: DraftIn, services: ServicesDep
) -> QuestionOut:
    question = mask_personal_data(payload.question.strip())
    answer = mask_personal_data(payload.answer.strip())
    if not question or not answer:
        raise ApiError(
            422, "validation_error", "Isi pertanyaan dan jawabannya lebih dulu."
        )
    if not answers.fits(services.encoder, services.settings, question, answer):
        raise ApiError(
            422,
            "message_too_long",
            "Jawabannya terlalu panjang untuk dibaca AI sekaligus. Ringkas dulu.",
        )
    async with AsyncSession(services.engine) as session, session.begin():
        item, saved = await _lock(session, question_id)
        answers.save_draft(session, item, saved, question, answer)
    return await _read(services, question_id)


@router.post("/{question_id}/approve", summary="Setujui draf dan pakai jawabannya")
async def approve(
    question_id: UUID,
    payload: DraftIn,
    current: CurrentSession,
    services: ServicesDep,
) -> QuestionOut:
    await _read(services, question_id)
    try:
        await answers.approve(
            services.engine,
            services.encoder,
            services.settings,
            question_id,
            payload.question,
            payload.answer,
            current[1].id,
        )
    except answers.InvalidState:
        raise
    except Exception as exc:
        log_exception(f"persetujuan gagal question={question_id}", exc)
        raise ApiError(
            500,
            "internal_error",
            "Jawaban belum dipakai AI karena gagal diproses. "
            "Drafnya tetap tersimpan, jadi coba setujui lagi.",
        ) from exc
    return await _read(services, question_id)


@router.post("/{question_id}/ignore", summary="Abaikan pertanyaan")
async def ignore(question_id: UUID, services: ServicesDep) -> QuestionOut:
    async with AsyncSession(services.engine) as session, session.begin():
        item, _ = await _lock(session, question_id)
        answers.ignore(item)
    return await _read(services, question_id)


@router.post("/{question_id}/restore", summary="Kembalikan pertanyaan yang diabaikan")
async def restore(question_id: UUID, services: ServicesDep) -> QuestionOut:
    async with AsyncSession(services.engine) as session, session.begin():
        answers.restore(*await _lock(session, question_id))
    return await _read(services, question_id)


@router.post("/{question_id}/deactivate", summary="Berhenti memakai jawabannya")
async def deactivate(question_id: UUID, services: ServicesDep) -> QuestionOut:
    async with AsyncSession(services.engine) as session, session.begin():
        _, answer = await _lock(session, question_id)
        await answers.deactivate(session, answer)
    return await _read(services, question_id)
