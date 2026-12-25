import asyncio
import hashlib
from collections.abc import Coroutine
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import HTTPConnection

from ..config import Settings
from ..database import Admin, AdminSession, Conversation
from ..knowledge import TextEncoder
from ..limits import Limit, RateLimits
from ..llm import LlmClient
from ..pipeline import Pipeline
from ..summary import SummaryOutput
from .errors import ApiError, unauthorized
from .events import Hub

SESSION_COOKIE = "sahut_session"


@dataclass
class Services:
    settings: Settings
    engine: AsyncEngine
    encoder: TextEncoder
    pipeline: Pipeline
    summarizer: LlmClient[SummaryOutput]
    dummy_hash: str
    hub: Hub = field(default_factory=Hub)
    rates: RateLimits = field(default_factory=RateLimits)
    login_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    document_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    summary_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    replying: set[UUID] = field(default_factory=set)
    # Kapan ringkasan tiap pengalihan dibuat, menurut monotonic().
    summary_due: dict[UUID, float] = field(default_factory=dict)
    tasks: set[asyncio.Task[None]] = field(default_factory=set)
    socket_auth_seconds: float = 5

    def spawn(self, work: Coroutine[None, None, None]) -> None:
        # Simpan referensinya supaya tugas tidak dibuang sebelum selesai.
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def check_rate(self, checks: list[tuple[str, Limit]], subject: str) -> None:
        if delay := self.rates.retry_after(checks):
            wait = (
                f"{delay} detik"
                if delay < 60
                else f"{-(-delay // 60)} menit"
                if delay < 3600
                else f"{-(-delay // 3600)} jam"
            )
            raise ApiError(
                429,
                "rate_limited",
                f"Terlalu banyak {subject}. Coba lagi dalam {wait}.",
                delay,
            )


def get_services(connection: HTTPConnection) -> Services:
    services: Services = connection.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


def _check_origin(request: Request, allowed: list[str]) -> None:
    origin = request.headers.get("origin")
    # Browser tidak mengirim Origin pada GET ke domain yang sama.
    if origin is None and request.method == "GET":
        return
    if origin not in allowed:
        raise ApiError(403, "origin_not_allowed", "Origin tidak terdaftar.")


def widget_origin(request: Request, services: ServicesDep) -> None:
    _check_origin(request, services.settings.widget_origins)


def admin_origin(request: Request, services: ServicesDep) -> None:
    _check_origin(request, services.settings.admin_origins)


def client_ip(request: Request) -> str:
    # Uvicorn mengisi alamat ini dari proxy tepercaya. Header tidak dibaca di sini.
    return request.client.host if request.client else "-"


ClientIp = Annotated[str, Depends(client_ip)]


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def find_conversation(engine: AsyncEngine, token: str) -> UUID | None:
    async with engine.connect() as connection:
        result: UUID | None = await connection.scalar(
            select(Conversation.id).where(Conversation.token_hash == hash_token(token))
        )
        return result


async def conversation_id(
    services: ServicesDep,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(auto_error=False, description="Token percakapan")),
    ],
) -> UUID:
    found = (
        await find_conversation(services.engine, credentials.credentials)
        if credentials
        else None
    )
    if found is None:
        raise unauthorized("Percakapan tidak tersedia.")
    return found


ConversationId = Annotated[UUID, Depends(conversation_id)]


async def find_session(
    engine: AsyncEngine, token: str | None
) -> tuple[AdminSession, Admin] | None:
    if not token:
        return None
    async with AsyncSession(engine) as session:
        row = (
            await session.execute(
                select(AdminSession, Admin)
                .join(Admin, AdminSession.admin_id == Admin.id)
                .where(
                    AdminSession.token_hash == hash_token(token),
                    AdminSession.expires_at > datetime.now(UTC),
                )
            )
        ).one_or_none()
        return (row[0], row[1]) if row else None


async def current_session(
    services: ServicesDep,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> tuple[AdminSession, Admin]:
    found = await find_session(services.engine, token)
    if found is None:
        raise unauthorized("Silakan masuk lebih dulu.")
    return found


CurrentSession = Annotated[tuple[AdminSession, Admin], Depends(current_session)]
