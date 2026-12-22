import asyncio
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import WebSocket

type Event = dict[str, Any]
QUEUE_SIZE = 100


class Client:
    """Satu koneksi WebSocket dengan antreannya sendiri."""

    def __init__(self, socket: WebSocket) -> None:
        self.socket = socket
        self.queue: asyncio.Queue[Event | None] = asyncio.Queue(QUEUE_SIZE)

    def send(self, event: Event) -> None:
        # Klien yang lambat diputus agar tidak menahan klien lain.
        if self.queue.full():
            self.close()
        else:
            self.queue.put_nowait(event)

    def close(self) -> None:
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(None)

    async def serve(self, seconds: float | None = None) -> None:
        """Kirim event sampai klien putus, koneksi ditutup, atau waktunya habis."""
        sender = asyncio.create_task(self._send())
        receiver = asyncio.create_task(self._receive())
        try:
            await asyncio.wait(
                {sender, receiver}, timeout=seconds, return_when="FIRST_COMPLETED"
            )
            connected = not receiver.done()
        finally:
            sender.cancel()
            receiver.cancel()
            # Kegagalan kirim ke klien yang sudah putus tidak perlu dilaporkan.
            for task in (await asyncio.wait({sender, receiver}))[0]:
                if not task.cancelled():
                    task.exception()
        if connected:
            try:
                await self.socket.close(1008)
            except RuntimeError:
                pass  # Klien sudah lebih dulu putus.

    async def _send(self) -> None:
        while (event := await self.queue.get()) is not None:
            await self.socket.send_json(event)

    async def _receive(self) -> None:
        while (await self.socket.receive())["type"] != "websocket.disconnect":
            pass


class Hub:
    def __init__(self) -> None:
        self.widgets: dict[UUID, set[Client]] = {}
        self.admins: dict[Client, UUID] = {}

    def add_widget(self, conversation_id: UUID, client: Client) -> None:
        self.widgets.setdefault(conversation_id, set()).add(client)

    def remove_widget(self, conversation_id: UUID, client: Client) -> None:
        clients = self.widgets[conversation_id]
        clients.discard(client)
        if not clients:
            del self.widgets[conversation_id]

    def close_session(self, session_id: UUID) -> None:
        for client, owner in self.admins.items():
            if owner == session_id:
                client.close()

    def to_widget(self, conversation_id: UUID, event: Event) -> None:
        for client in self.widgets.get(conversation_id, ()):
            client.send(event)

    def to_admins(self, event: Event) -> None:
        for client in self.admins:
            client.send(event)

    def to_all(self, conversation_id: UUID, event: Event) -> None:
        self.to_widget(conversation_id, event)
        self.to_admins(event)


def seconds_until(moment: datetime) -> float:
    return max(0.0, (moment - datetime.now(moment.tzinfo)).total_seconds())
