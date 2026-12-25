import asyncio
import logging
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from time import monotonic
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..config import Settings
from ..database import (
    AiDecision,
    Conversation,
    FailedQuestion,
    Handoff,
    Message,
    MessageSource,
)
from ..hours import business_hours, handoff_notice
from ..limits import Limit
from ..models import ChatMessage, Decision, Reason
from ..privacy import mask_personal_data
from .deps import Services, hash_token
from .errors import ApiError, log_exception, unauthorized
from .events import Event
from .schemas import ConversationStatus, MessageOut
from .summaries import start_summary

logger = logging.getLogger("sahut")
RESEND_WINDOW = timedelta(minutes=10)
# Alasan yang berarti dokumennya kurang lengkap (FR-17). Komplain, pesanan, permintaan
# bicara dengan admin, dan gangguan AI tidak bisa diperbaiki dengan menulis jawaban.
UNANSWERED: frozenset[Reason] = frozenset(
    {"not_found", "conflicting_sources", "unverified_answer"}
)


def clean_body(settings: Settings, body: str) -> str:
    """Periksa panjang pesan asli, lalu samarkan data pribadinya."""
    body = body.strip()
    if not body:
        raise ApiError(422, "validation_error", "Pesan tidak boleh kosong.")
    if len(body) > settings.message_max_chars:
        raise ApiError(
            422,
            "message_too_long",
            f"Pesan maksimal {settings.message_max_chars} karakter.",
        )
    return mask_personal_data(body)


def message_out(message: Message, sources: list[str] | None = None) -> MessageOut:
    return MessageOut.model_validate(
        {
            "id": message.id,
            "seq": message.seq,
            "sender": message.sender,
            "body": message.body,
            "sources": sources or [],
            "created_at": message.created_at,
        }
    )


def _ip_checks(settings: Settings, ip: str) -> list[tuple[str, Limit]]:
    return [
        (f"ip-minute:{ip}", Limit(settings.ip_messages_per_minute, 60)),
        (f"ip-day:{ip}", Limit(settings.ip_messages_per_day, 86400)),
    ]


def _conversation_check(settings: Settings, conversation_id: UUID) -> tuple[str, Limit]:
    return (
        f"conversation:{conversation_id}",
        Limit(settings.conversation_messages_per_minute, 60),
    )


async def start_conversation(
    services: Services, ip: str, client_message_id: UUID, body: str
) -> tuple[Conversation, str, Message]:
    received = monotonic()
    settings = services.settings
    body = clean_body(settings, body)
    token = token_urlsafe(32)
    async with (
        AsyncSession(services.engine, expire_on_commit=False) as session,
        session.begin(),
    ):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": str(client_message_id)},
        )
        # Balasan pertama bisa hilang di jaringan beserta tokennya. Pengiriman ulang
        # mendapat token baru untuk percakapan yang sama.
        resent = (
            await session.execute(
                select(Conversation, Message)
                .join(Message, Message.conversation_id == Conversation.id)
                .where(
                    Message.client_message_id == client_message_id,
                    Message.seq == 1,
                    Message.body == body,
                    Conversation.created_at > func.now() - RESEND_WINDOW,
                )
                .with_for_update(of=Conversation)
            )
        ).first()
        if resent:
            conversation, message = resent
            conversation.token_hash = hash_token(token)
            return conversation, token, message
        checks = _ip_checks(settings, ip)
        new = [(f"ip-new:{ip}", Limit(settings.ip_conversations_per_hour, 3600))]
        services.check_rate(checks, "pesan")
        services.check_rate(new, "percakapan baru")
        conversation = Conversation(
            token_hash=hash_token(token),
            status="ai_active",
            last_message_at=datetime.now(UTC),
        )
        session.add(conversation)
        # Tidak ada await sejak pengecekan, jadi permintaan bersamaan tidak lolos.
        services.rates.record(checks + new)
        await session.flush()
        message = Message(
            conversation_id=conversation.id,
            seq=1,
            sender="customer",
            client_message_id=client_message_id,
            body=body,
        )
        session.add(message)
        services.rates.record([_conversation_check(settings, conversation.id)])
        await session.flush()
    publish_message(services, conversation.id, message_out(message))
    start_reply(services, conversation.id, message.id, received)
    return conversation, token, message


async def send_message(
    services: Services,
    ip: str,
    conversation_id: UUID,
    client_message_id: UUID,
    body: str,
) -> Message:
    received = monotonic()
    settings = services.settings
    body = clean_body(settings, body)
    async with (
        AsyncSession(services.engine, expire_on_commit=False) as session,
        session.begin(),
    ):
        conversation = await session.get(
            Conversation, conversation_id, with_for_update=True
        )
        if conversation is None:
            raise unauthorized("Percakapan tidak tersedia.")
        existing = await session.scalar(
            select(Message).where(
                Message.conversation_id == conversation_id,
                Message.client_message_id == client_message_id,
            )
        )
        if existing:
            return existing
        if conversation.status == "ai_active" and (
            pending := await _undecided(session, conversation_id)
        ):
            # Tugasnya bisa hilang jika database sempat putus. Mulai lagi di sini.
            start_reply(services, conversation_id, pending, received)
            raise ApiError(
                409, "message_in_progress", "Pesan sebelumnya masih diproses."
            )
        checks = [
            _conversation_check(settings, conversation_id),
            *_ip_checks(settings, ip),
        ]
        services.check_rate(checks, "pesan")
        services.rates.record(checks)
        reopened = conversation.status == "resolved"
        if reopened:
            conversation.status = "ai_active"
        conversation.last_message_at = datetime.now(UTC)
        message = Message(
            conversation_id=conversation_id,
            seq=await next_seq(session, conversation_id),
            sender="customer",
            client_message_id=client_message_id,
            body=body,
        )
        session.add(message)
        await session.flush()
        ai_active = conversation.status == "ai_active"
        if conversation.status == "waiting_admin":
            # Ringkasannya belum memuat pesan ini (FR-25).
            handoff_id = await session.scalar(
                update(Handoff)
                .where(
                    Handoff.conversation_id == conversation_id,
                    Handoff.resolved_at.is_(None),
                )
                .values(summary_status="pending")
                .returning(Handoff.id)
            )
            if handoff_id:
                start_summary(services, handoff_id, settings.summary_refresh_seconds)
    publish_message(services, conversation_id, message_out(message))
    if reopened:
        publish_status(services, conversation_id, "ai_active")
    if ai_active:
        start_reply(services, conversation_id, message.id, received)
    return message


def start_reply(
    services: Services, conversation_id: UUID, message_id: UUID, received: float
) -> None:
    if message_id not in services.replying:
        services.replying.add(message_id)
        services.spawn(_reply(services, conversation_id, message_id, received))


async def resume_replies(services: Services) -> None:
    """Lanjutkan pesan yang belum terjawab saat server berhenti."""
    async with AsyncSession(services.engine) as session:
        conversations = await session.scalars(
            select(Conversation.id).where(Conversation.status == "ai_active")
        )
        for conversation_id in conversations.all():
            if message_id := await _undecided(session, conversation_id):
                start_reply(services, conversation_id, message_id, monotonic())


async def _undecided(session: AsyncSession, conversation_id: UUID) -> UUID | None:
    """ID pesan pelanggan terakhir jika belum punya keputusan."""
    row = (
        await session.execute(
            select(Message.id, AiDecision.id)
            .outerjoin(AiDecision, AiDecision.message_id == Message.id)
            .where(
                Message.conversation_id == conversation_id, Message.sender == "customer"
            )
            .order_by(Message.seq.desc())
            .limit(1)
        )
    ).one_or_none()
    return row[0] if row and row[1] is None else None


async def next_seq(session: AsyncSession, conversation_id: UUID) -> int:
    last = await session.scalar(
        select(func.max(Message.seq)).where(Message.conversation_id == conversation_id)
    )
    return (last or 0) + 1


async def _reply(
    services: Services, conversation_id: UUID, message_id: UUID, received: float
) -> None:
    typing: Event = {"type": "ai.typing", "conversation_id": str(conversation_id)}
    services.hub.to_widget(conversation_id, typing | {"data": {"is_typing": True}})
    reply: MessageOut | None = None
    handoff: Handoff | None = None
    question: FailedQuestion | None = None
    try:
        decision = await _decide(services, message_id, received)
        reply, handoff, question = await _save(
            services, conversation_id, message_id, decision
        )
        logger.info(
            "keputusan message=%s outcome=%s reason=%s rule=%s llm_error=%s ms=%d",
            message_id,
            decision.outcome,
            decision.reason,
            decision.matched_rule,
            decision.llm_error,
            decision.latency_ms,
        )
    except Exception as exc:
        log_exception(f"balasan gagal message={message_id}", exc)
    finally:
        services.replying.discard(message_id)
    services.hub.to_widget(conversation_id, typing | {"data": {"is_typing": False}})
    if reply:
        publish_message(services, conversation_id, reply)
    if handoff:
        publish_status(services, conversation_id, "waiting_admin")
        services.hub.to_admins(
            {
                "type": "handoff.created",
                "conversation_id": str(conversation_id),
                "data": {
                    "handoff_id": str(handoff.id),
                    "reason": handoff.reason,
                    "summary_status": handoff.summary_status,
                    "created_at": handoff.created_at.astimezone(UTC)
                    .isoformat()
                    .replace("+00:00", "Z"),
                },
            }
        )
        # Pengalihan tidak menunggu ringkasan. Hasilnya menyusul lewat event.
        start_summary(services, handoff.id)
        if question:
            services.hub.to_admins(
                {
                    "type": "failed_question.created",
                    "conversation_id": str(conversation_id),
                    "data": {
                        "failed_question_id": str(question.id),
                        "handoff_id": str(handoff.id),
                        "reason": handoff.reason,
                    },
                }
            )


async def _decide(services: Services, message_id: UUID, received: float) -> Decision:
    """Minta keputusan ke Pipeline. Gangguan apa pun berakhir sebagai pengalihan."""
    decision = Decision(outcome="handoff", reason="ai_unavailable")
    remaining = services.settings.reply_deadline_seconds - (monotonic() - received)
    try:
        async with asyncio.timeout(remaining):
            body, history = await _load(
                services.engine, message_id, services.settings.history_limit
            )
            return await services.pipeline.ask(body, history)
    except TimeoutError:
        decision.llm_error = "timeout"
    except Exception as exc:
        log_exception(f"pipeline gagal message={message_id}", exc)
    decision.latency_ms = round((monotonic() - received) * 1000)
    return decision


async def _load(
    engine: AsyncEngine, message_id: UUID, limit: int
) -> tuple[str, list[ChatMessage]]:
    """Isi pesan dan riwayat sejak percakapan terakhir ditandai selesai."""
    async with AsyncSession(engine) as session:
        message = await session.get_one(Message, message_id)
        resolved_at = await session.scalar(
            select(func.max(Handoff.resolved_at)).where(
                Handoff.conversation_id == message.conversation_id
            )
        )
        query = select(Message.sender, Message.body).where(
            Message.conversation_id == message.conversation_id,
            Message.seq < message.seq,
            Message.sender.in_(("customer", "ai")),
        )
        if resolved_at:
            query = query.where(Message.created_at > resolved_at)
        rows = (
            await session.execute(query.order_by(Message.seq.desc()).limit(limit))
        ).all()
    history = [
        ChatMessage.model_validate({"sender": sender, "body": body})
        for sender, body in reversed(rows)
    ]
    return message.body, history


async def _save(
    services: Services, conversation_id: UUID, message_id: UUID, decision: Decision
) -> tuple[MessageOut | None, Handoff | None, FailedQuestion | None]:
    async with (
        AsyncSession(services.engine, expire_on_commit=False) as session,
        session.begin(),
    ):
        conversation = await session.get(
            Conversation, conversation_id, with_for_update=True
        )
        if conversation is None or await session.scalar(
            select(AiDecision.id).where(AiDecision.message_id == message_id)
        ):
            return None, None, None
        session.add(
            AiDecision(
                message_id=message_id,
                **decision.model_dump(
                    include={
                        "matched_rule",
                        "top_score",
                        "intent",
                        "answer_status",
                        "outcome",
                        "reason",
                        "model",
                        "latency_ms",
                        "raw_output",
                        "verification_error",
                        "llm_error",
                    }
                ),
            )
        )
        reason = decision.reason or "ai_unavailable"
        handed_off = decision.outcome == "handoff"
        message = Message(
            conversation_id=conversation_id,
            seq=await next_seq(session, conversation_id),
            sender="system" if handed_off else "ai",
            body=handoff_notice(services.settings, reason)
            if handed_off
            else decision.answer or "",
        )
        session.add(message)
        conversation.last_message_at = datetime.now(UTC)
        handoff = question = None
        if handed_off:
            conversation.status = "waiting_admin"
            handoff = Handoff(
                conversation_id=conversation_id,
                trigger_message_id=message_id,
                reason=reason,
                summary_status="pending",
            )
            session.add(handoff)
        await session.flush()
        if handoff and reason in UNANSWERED:
            asked = await session.get_one(Message, message_id)
            question = FailedQuestion(
                handoff_id=handoff.id, question=asked.body, status="new"
            )
            session.add(question)
        session.add_all(
            MessageSource(
                message_id=message.id,
                position=position,
                chunk_id=chunk.id,
                source_label=chunk.label,
                score=chunk.score,
            )
            for position, chunk in enumerate(decision.cited, 1)
        )
    return message_out(message, decision.sources), handoff, question


async def read_messages(
    session: AsyncSession, conversation_id: UUID, after_seq: int
) -> tuple[str, list[MessageOut]]:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None:
        raise unauthorized("Percakapan tidak tersedia.")
    messages = (
        await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.seq > after_seq)
            .order_by(Message.seq)
        )
    ).all()
    labels: dict[UUID, list[str]] = {}
    for message_id, label in await session.execute(
        select(MessageSource.message_id, MessageSource.source_label)
        .where(MessageSource.message_id.in_([m.id for m in messages]))
        .order_by(MessageSource.position)
    ):
        known = labels.setdefault(message_id, [])
        if label not in known:
            known.append(label)
    return conversation.status, [message_out(m, labels.get(m.id)) for m in messages]


def publish_message(
    services: Services, conversation_id: UUID, message: MessageOut
) -> None:
    services.hub.to_all(
        conversation_id,
        {
            "type": "message.created",
            "conversation_id": str(conversation_id),
            "data": message.model_dump(mode="json"),
        },
    )


def publish_status(
    services: Services, conversation_id: UUID, status: ConversationStatus
) -> None:
    data: Event = {"status": status}
    if status == "waiting_admin":
        data["business_hours"] = business_hours(services.settings).model_dump()
    services.hub.to_all(
        conversation_id,
        {
            "type": "conversation.status_changed",
            "conversation_id": str(conversation_id),
            "data": data,
        },
    )
