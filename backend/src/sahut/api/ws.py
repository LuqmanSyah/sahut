import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import Conversation, Message
from .deps import SESSION_COOKIE, ServicesDep, find_conversation, find_session
from .events import Client, seconds_until
from .schemas import SocketAuth

router = APIRouter(prefix="/ws")
UNAUTHORIZED = 4401


@router.websocket("/widget")
async def widget_socket(socket: WebSocket, services: ServicesDep) -> None:
    if socket.headers.get("origin") not in services.settings.widget_origins:
        await socket.close(1008)
        return
    await socket.accept()
    try:
        async with asyncio.timeout(services.socket_auth_seconds):
            auth = SocketAuth.model_validate_json(await socket.receive_text())
    except WebSocketDisconnect:
        return
    except (TimeoutError, ValueError, KeyError):
        await socket.close(UNAUTHORIZED)
        return
    conversation_id = await find_conversation(services.engine, auth.token)
    if conversation_id is None:
        await socket.close(UNAUTHORIZED)
        return
    client = Client(socket)
    # Didaftarkan sebelum membaca seq terakhir agar tidak ada event yang terlewat.
    services.hub.add_widget(conversation_id, client)
    try:
        async with AsyncSession(services.engine) as session:
            status = await session.scalar(
                select(Conversation.status).where(Conversation.id == conversation_id)
            )
            last_seq = await session.scalar(
                select(func.max(Message.seq)).where(
                    Message.conversation_id == conversation_id
                )
            )
        await socket.send_json(
            {
                "type": "auth.ok",
                "conversation_id": str(conversation_id),
                "data": {"status": status, "last_seq": last_seq},
            }
        )
        await client.serve()
    except WebSocketDisconnect:
        pass
    finally:
        services.hub.remove_widget(conversation_id, client)


@router.websocket("/admin")
async def admin_socket(socket: WebSocket, services: ServicesDep) -> None:
    if socket.headers.get("origin") not in services.settings.admin_origins:
        await socket.close(1008)
        return
    found = await find_session(services.engine, socket.cookies.get(SESSION_COOKIE))
    if found is None:
        await socket.close(UNAUTHORIZED)
        return
    session, _ = found
    client = Client(socket)
    services.hub.admins[client] = session.id
    try:
        await socket.accept()
        await client.serve(seconds_until(session.expires_at))
    except WebSocketDisconnect:
        pass
    finally:
        del services.hub.admins[client]
