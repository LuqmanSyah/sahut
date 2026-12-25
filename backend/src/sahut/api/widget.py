from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ..database import snapshot
from ..hours import business_hours
from .chat import message_out, read_messages, send_message, start_conversation
from .deps import ClientIp, ConversationId, ServicesDep, widget_origin
from .schemas import (
    ConversationOut,
    MessageIn,
    NewConversation,
    SentMessage,
    WidgetConfig,
)

router = APIRouter(
    prefix="/widget", tags=["Widget"], dependencies=[Depends(widget_origin)]
)


@router.get("/config", summary="Sapaan, jam kerja, dan pemberitahuan demo")
async def config(services: ServicesDep) -> WidgetConfig:
    return WidgetConfig(
        greeting="Halo! Saya asisten AI Lemari Senja. Ada yang bisa saya bantu?",
        notice=(
            "Lemari Senja adalah toko fiktif untuk demo. "
            "Jangan memasukkan data pribadi di chat ini."
        ),
        example_questions=[
            "Berapa harga Kemeja Linen Sore?",
            "Bagaimana cara menukar ukuran?",
            "Berapa lama pengiriman ke luar Pulau Jawa?",
        ],
        message_max_chars=services.settings.message_max_chars,
        business_hours=business_hours(services.settings),
    )


@router.post(
    "/conversations", status_code=201, summary="Mulai percakapan dengan pesan pertama"
)
async def create_conversation(
    payload: MessageIn, services: ServicesDep, ip: ClientIp
) -> NewConversation:
    conversation, token, message = await start_conversation(
        services, ip, payload.client_message_id, payload.body
    )
    return NewConversation.model_validate(
        {
            "conversation_id": conversation.id,
            "token": token,
            "status": conversation.status,
            "message": message_out(message),
        }
    )


@router.get("/conversation", summary="Status dan pesan percakapan")
async def get_conversation(
    conversation_id: ConversationId,
    services: ServicesDep,
    after_seq: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
) -> ConversationOut:
    async with snapshot(services.engine) as session:
        status, messages = await read_messages(session, conversation_id, after_seq)
    return ConversationOut.model_validate(
        {
            "conversation_id": conversation_id,
            "status": status,
            "business_hours": business_hours(services.settings),
            "messages": messages,
        }
    )


@router.post(
    "/conversation/messages", status_code=202, summary="Kirim pesan berikutnya"
)
async def create_message(
    payload: MessageIn,
    conversation_id: ConversationId,
    services: ServicesDep,
    ip: ClientIp,
) -> SentMessage:
    message = await send_message(
        services, ip, conversation_id, payload.client_message_id, payload.body
    )
    return SentMessage(message=message_out(message))
