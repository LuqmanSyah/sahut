import asyncio
import logging
from datetime import datetime
from time import monotonic
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import Handoff, Message
from ..llm import LlmError
from ..models import ChatMessage, Reason
from ..summary import build_summary_input, shorten
from .deps import Services
from .errors import log_exception
from .events import Event

logger = logging.getLogger("sahut")


def start_summary(services: Services, handoff_id: UUID, delay: float = 0) -> None:
    """Jadwalkan ringkasan. Penundaan baru mengundur jadwal yang sudah ada."""
    scheduled = handoff_id in services.summary_due
    if delay or not scheduled:
        services.summary_due[handoff_id] = monotonic() + delay
    if not scheduled:
        services.spawn(_summarize(services, handoff_id))


async def resume_summaries(services: Services) -> None:
    """Lanjutkan ringkasan yang belum selesai saat server berhenti."""
    async with services.engine.connect() as connection:
        pending = await connection.scalars(
            select(Handoff.id)
            .where(Handoff.summary_status == "pending")
            .order_by(Handoff.created_at)
        )
        for handoff_id in pending.all():
            start_summary(services, handoff_id)


async def _summarize(services: Services, handoff_id: UUID) -> None:
    due = services.summary_due
    try:
        while True:
            turn = due[handoff_id]
            if (wait := turn - monotonic()) > 0:
                await asyncio.sleep(wait)
                continue  # Pelanggan bisa saja menulis lagi selama menunggu.
            # Satu per satu, agar banyak pengalihan tidak menghabiskan batas per menit.
            async with services.summary_lock:
                # Pelanggan bisa menulis lagi selama menunggu giliran.
                if due[handoff_id] == turn:
                    await _update(services, handoff_id, turn)
            if due[handoff_id] == turn:
                return
    except Exception as exc:
        # Statusnya tetap pending, jadi dicoba lagi saat admin membuka percakapannya.
        log_exception(f"ringkasan gagal handoff={handoff_id}", exc)
    finally:
        del due[handoff_id]


def _final(handoff: Handoff) -> bool:
    """Setelah admin membalas, ringkasan yang sudah ada tidak berubah lagi (FR-25)."""
    return bool(handoff.summary and (handoff.first_reply_at or handoff.resolved_at))


async def _update(services: Services, handoff_id: UUID, turn: float) -> None:
    async with AsyncSession(services.engine) as session:
        handoff = await session.get(Handoff, handoff_id)
        # Bisa sudah selesai jika dimulai ulang tepat saat admin membuka halamannya.
        if handoff is None or handoff.summary_status != "pending":
            return
        reason, summary = handoff.reason, handoff.summary
        final = _final(handoff)
        messages = await _messages(
            session, handoff, services.settings.history_limit + 1
        )
    if not final:
        summary = await _generate(services, handoff_id, reason, messages)
    async with AsyncSession(services.engine) as session, session.begin():
        handoff = await session.get(Handoff, handoff_id, with_for_update=True)
        if handoff is None:
            return
        if _final(handoff):
            summary = handoff.summary  # Admin membalas selama ringkasan baru dibuat.
        handoff.summary = summary
        handoff.summary_status = (
            # Ada pesan yang masuk selama ringkasan ini dibuat.
            "pending"
            if services.summary_due[handoff_id] != turn
            else "ready"
            if summary
            else "fallback"
        )
        event: Event = {
            "type": "handoff.summary_updated",
            "conversation_id": str(handoff.conversation_id),
            "data": {
                "handoff_id": str(handoff_id),
                "summary": summary,
                "summary_status": handoff.summary_status,
            },
        }
    services.hub.to_admins(event)


async def _generate(
    services: Services, handoff_id: UUID, reason: Reason, messages: list[ChatMessage]
) -> str | None:
    """Ringkasan dari LLM, atau None agar pesan pelanggan yang dikutip."""
    try:
        result = await services.summarizer.generate(
            build_summary_input(reason, messages)
        )
    except LlmError as exc:
        logger.info("ringkasan handoff=%s llm_error=%s", handoff_id, exc.kind)
        return None
    except Exception as exc:
        log_exception(f"ringkasan gagal handoff={handoff_id}", exc)
        return None
    return shorten(result.output.summary)


async def _messages(
    session: AsyncSession, handoff: Handoff, limit: int
) -> list[ChatMessage]:
    """Pesan pelanggan dan AI sejak pengalihan sebelumnya selesai sampai dibalas."""
    previous: datetime | None = await session.scalar(
        select(func.max(Handoff.resolved_at)).where(
            Handoff.conversation_id == handoff.conversation_id,
            Handoff.created_at < handoff.created_at,
        )
    )
    query = select(Message.sender, Message.body).where(
        Message.conversation_id == handoff.conversation_id,
        Message.sender.in_(("customer", "ai")),
    )
    if previous:
        query = query.where(Message.created_at > previous)
    if until := handoff.first_reply_at or handoff.resolved_at:
        query = query.where(Message.created_at <= until)
    rows = await session.execute(query.order_by(Message.seq.desc()).limit(limit))
    return [
        ChatMessage.model_validate({"sender": sender, "body": body})
        for sender, body in reversed(rows.all())
    ]
