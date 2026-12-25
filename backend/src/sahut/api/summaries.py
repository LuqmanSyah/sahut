import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import Handoff, Message
from ..llm import LlmError
from ..models import ChatMessage
from ..summary import build_summary_input, shorten
from .deps import Services
from .errors import log_exception

logger = logging.getLogger("sahut")


def start_summary(services: Services, handoff_id: UUID) -> None:
    if handoff_id not in services.summarizing:
        services.summarizing.add(handoff_id)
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
    try:
        # Satu per satu, agar banyak pengalihan tidak menghabiskan batas per menit.
        async with services.summary_lock:
            summary = await _generate(services, handoff_id)
            async with AsyncSession(services.engine) as session, session.begin():
                handoff = await session.get(Handoff, handoff_id, with_for_update=True)
                if handoff is None:
                    return
                handoff.summary = summary
                handoff.summary_status = "ready" if summary else "fallback"
                conversation_id = handoff.conversation_id
                status = handoff.summary_status
        services.hub.to_admins(
            {
                "type": "handoff.summary_updated",
                "conversation_id": str(conversation_id),
                "data": {
                    "handoff_id": str(handoff_id),
                    "summary": summary,
                    "summary_status": status,
                },
            }
        )
    except Exception as exc:
        # Statusnya tetap pending, jadi dicoba lagi saat admin membuka percakapannya.
        log_exception(f"ringkasan gagal handoff={handoff_id}", exc)
    finally:
        services.summarizing.discard(handoff_id)


async def _generate(services: Services, handoff_id: UUID) -> str | None:
    """Ringkasan dari LLM, atau None agar pesan pelanggan yang dikutip."""
    async with AsyncSession(services.engine) as session:
        handoff = await session.get(Handoff, handoff_id)
        if handoff is None:
            return None
        reason = handoff.reason
        messages = await _messages(
            session, handoff, services.settings.history_limit + 1
        )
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
    """Pesan pelanggan dan AI sejak pengalihan sebelumnya ditandai selesai."""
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
    if handoff.resolved_at:
        query = query.where(Message.created_at <= handoff.resolved_at)
    rows = await session.execute(query.order_by(Message.seq.desc()).limit(limit))
    return [
        ChatMessage.model_validate({"sender": sender, "body": body})
        for sender, body in reversed(rows.all())
    ]
