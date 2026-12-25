from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, TypeAdapter
from sqlalchemy import Row, Select, case, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import Conversation, Handoff, Message, snapshot
from ..privacy import mask_personal_data
from .chat import (
    message_out,
    next_seq,
    publish_message,
    publish_status,
    read_messages,
)
from .deps import CurrentSession, ServicesDep, current_session
from .errors import ApiError
from .paging import BY_TIME, decode_cursor, encode_cursor
from .schemas import (
    HandoffItem,
    HandoffList,
    HandoffOut,
    MessageIn,
    ResolvedHandoff,
    ResolveIn,
    SentMessage,
)
from .summaries import start_summary

router = APIRouter(prefix="/handoffs", dependencies=[Depends(current_session)])
REPLY_MAX_CHARS = 2000
# Pengganti "tidak sedang menunggu" saat mengurutkan antrean.
_NEVER = datetime(9000, 1, 1, tzinfo=UTC)
_BY_WAITING = TypeAdapter(tuple[AwareDatetime, AwareDatetime, UUID])

_last_reply = (
    select(func.coalesce(func.max(Message.seq), 0))
    .where(
        Message.conversation_id == Handoff.conversation_id, Message.sender == "admin"
    )
    .correlate(Handoff)
    .scalar_subquery()
)
_first_unanswered = (
    select(func.min(Message.created_at))
    .where(
        Message.conversation_id == Handoff.conversation_id,
        Message.sender == "customer",
        Message.seq > _last_reply,
    )
    .correlate(Handoff)
    .scalar_subquery()
)
_waiting_since = case(
    (Handoff.resolved_at.is_not(None), None),
    (Conversation.status == "waiting_admin", Handoff.created_at),
    else_=_first_unanswered,
)
_customer_message = (
    select(Message.body)
    .where(
        Message.conversation_id == Handoff.conversation_id,
        Message.sender == "customer",
        Message.created_at <= func.coalesce(Handoff.resolved_at, _NEVER),
    )
    .order_by(Message.seq.desc())
    .limit(1)
    .correlate(Handoff)
    .scalar_subquery()
)
_waiting_order = func.coalesce(_waiting_since, _NEVER)


def _query() -> Select[Handoff, str, Any, Any]:
    """Pengalihan beserta keadaan yang dihitung dari pesan-pesannya."""
    return select(
        Handoff,
        Conversation.status.label("status"),
        _waiting_since.label("waiting_since"),
        _customer_message.label("customer_message"),
    ).join(Conversation, Handoff.conversation_id == Conversation.id)


def _fields(row: Row[Handoff, str, Any, Any]) -> dict[str, object]:
    handoff = row[0]
    return {
        "id": handoff.id,
        "conversation_id": handoff.conversation_id,
        # Percakapan yang sama bisa sudah dialihkan lagi, jadi statusnya dibedakan.
        "status": "resolved" if handoff.resolved_at else row.status,
        "reason": handoff.reason,
        "summary": handoff.summary,
        "summary_status": handoff.summary_status,
        "customer_message": row.customer_message,
        "needs_reply": row.waiting_since is not None,
        "waiting_since": row.waiting_since,
        "created_at": handoff.created_at,
        "resolved_at": handoff.resolved_at,
    }


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Percakapan tidak ditemukan.")


@router.get("", summary="Antrean, atau riwayat yang sudah selesai")
async def list_handoffs(
    services: ServicesDep,
    status: Literal["open", "resolved"] = "open",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> HandoffList:
    if status == "open":
        # Yang paling lama menunggu di urutan teratas (FR-12).
        query = (
            _query()
            .where(Handoff.resolved_at.is_(None))
            .order_by(_waiting_order, Handoff.created_at, Handoff.id)
        )
        if cursor:
            query = query.where(
                tuple_(_waiting_order, Handoff.created_at, Handoff.id)
                > tuple_(*decode_cursor(_BY_WAITING, cursor))
            )
    else:
        query = (
            _query()
            .where(Handoff.resolved_at.is_not(None))
            .order_by(Handoff.resolved_at.desc(), Handoff.id.desc())
        )
        if cursor:
            query = query.where(
                tuple_(Handoff.resolved_at, Handoff.id)
                < tuple_(*decode_cursor(BY_TIME, cursor))
            )
    async with AsyncSession(services.engine) as session:
        rows = (await session.execute(query.limit(limit + 1))).all()
    items = [HandoffItem.model_validate(_fields(row)) for row in rows[:limit]]
    following = None
    if len(rows) > limit:
        last = items[-1]
        following = (
            encode_cursor(BY_TIME, (last.resolved_at, last.id))
            if last.resolved_at
            else encode_cursor(
                _BY_WAITING, (last.waiting_since or _NEVER, last.created_at, last.id)
            )
        )
    return HandoffList(items=items, next_cursor=following)


@router.get("/{handoff_id}", summary="Ringkasan, alasan, dan seluruh pesan")
async def get_handoff(handoff_id: UUID, services: ServicesDep) -> HandoffOut:
    async with snapshot(services.engine) as session:
        row = (
            await session.execute(_query().where(Handoff.id == handoff_id))
        ).one_or_none()
        if row is None:
            raise _not_found()
        fields = _fields(row)
        _, messages = await read_messages(session, row[0].conversation_id, 0)
    if fields["summary_status"] == "pending":
        # Tugasnya bisa hilang jika database sempat putus. Mulai lagi di sini.
        start_summary(services, handoff_id)
    return HandoffOut.model_validate(fields | {"messages": messages})


async def _lock(
    session: AsyncSession, handoff_id: UUID
) -> tuple[Conversation, Handoff]:
    """Kunci percakapan lebih dulu, urutannya sama dengan pesan pelanggan."""
    conversation_id = await session.scalar(
        select(Handoff.conversation_id).where(Handoff.id == handoff_id)
    )
    if conversation_id is None:
        raise _not_found()
    conversation = await session.get(
        Conversation, conversation_id, with_for_update=True
    )
    handoff = await session.get(Handoff, handoff_id, with_for_update=True)
    if conversation is None or handoff is None:
        raise _not_found()
    return conversation, handoff


def _require_open(handoff: Handoff) -> None:
    if handoff.resolved_at:
        raise ApiError(409, "invalid_state", "Percakapan ini sudah ditandai selesai.")


@router.post("/{handoff_id}/messages", status_code=201, summary="Balas pelanggan")
async def reply(
    handoff_id: UUID,
    payload: MessageIn,
    current: CurrentSession,
    services: ServicesDep,
) -> SentMessage:
    body = payload.body.strip()
    if not body:
        raise ApiError(422, "validation_error", "Balasan tidak boleh kosong.")
    if len(body) > REPLY_MAX_CHARS:
        raise ApiError(
            422, "message_too_long", f"Balasan maksimal {REPLY_MAX_CHARS} karakter."
        )
    async with (
        AsyncSession(services.engine, expire_on_commit=False) as session,
        session.begin(),
    ):
        conversation, handoff = await _lock(session, handoff_id)
        existing = await session.scalar(
            select(Message).where(
                Message.conversation_id == conversation.id,
                Message.client_message_id == payload.client_message_id,
                Message.sender == "admin",
            )
        )
        if existing:
            return SentMessage(message=message_out(existing))
        _require_open(handoff)
        now = datetime.now(UTC)
        first = conversation.status == "waiting_admin"
        if first:
            conversation.status = "admin_active"
            handoff.first_reply_at = now
        conversation.last_message_at = now
        message = Message(
            conversation_id=conversation.id,
            seq=await next_seq(session, conversation.id),
            sender="admin",
            admin_id=current[1].id,
            client_message_id=payload.client_message_id,
            body=mask_personal_data(body),
        )
        session.add(message)
        await session.flush()
    sent = message_out(message)
    publish_message(services, conversation.id, sent)
    if first:
        publish_status(services, conversation.id, "admin_active")
    return SentMessage(message=sent)


@router.post("/{handoff_id}/resolve", summary="Tandai selesai")
async def resolve(
    handoff_id: UUID, payload: ResolveIn, services: ServicesDep
) -> ResolvedHandoff:
    async with AsyncSession(services.engine) as session, session.begin():
        conversation, handoff = await _lock(session, handoff_id)
        _require_open(handoff)
        unread = await session.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.sender == "customer",
                Message.seq > payload.last_seq,
            )
        )
        if unread:
            raise ApiError(
                409,
                "invalid_state",
                "Ada pesan baru dari pelanggan. Baca dulu sebelum menandai selesai.",
            )
        resolved_at = datetime.now(UTC)
        handoff.resolved_at = resolved_at
        conversation.status = "resolved"
        conversation_id = conversation.id
    publish_status(services, conversation_id, "resolved")
    return ResolvedHandoff(id=handoff_id, status="resolved", resolved_at=resolved_at)
