import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Form, Query, Response, UploadFile
from sqlalchemy import Select, delete, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import Admin, AdminSession, Document, DocumentVersion
from ..documents import MAX_BYTES, DocumentTooLarge, parse_content
from ..knowledge import add_document, pending_versions, process_version
from ..limits import Limit
from ..models import DocumentType
from .deps import (
    SESSION_COOKIE,
    ClientIp,
    CurrentSession,
    Services,
    ServicesDep,
    admin_origin,
    current_session,
    hash_token,
)
from .errors import ApiError, log_exception, unauthorized
from .handoffs import router as handoffs
from .paging import BY_TIME, decode_cursor, encode_cursor
from .schemas import AdminOut, DocumentList, DocumentOut, LoginIn

router = APIRouter(
    prefix="/admin", tags=["Admin"], dependencies=[Depends(admin_origin)]
)
documents = APIRouter(prefix="/documents", dependencies=[Depends(current_session)])


def _password_matches(password_hash: str, password: str) -> bool:
    try:
        return PasswordHasher().verify(password_hash, password)
    except VerificationError:
        return False


@router.post("/login", summary="Masuk")
async def login(
    payload: LoginIn, response: Response, services: ServicesDep, ip: ClientIp
) -> AdminOut:
    settings = services.settings
    attempts = [
        (
            f"login:{ip}",
            Limit(settings.login_max_failures, settings.login_window_minutes * 60),
        )
    ]
    # Satu per satu, agar percobaan bersamaan tidak melewati batas dan memori
    # Argon2 tidak menumpuk.
    async with services.login_lock:
        services.check_rate(attempts, "percobaan masuk")
        async with AsyncSession(services.engine) as session:
            admin = await session.scalar(
                select(Admin).where(Admin.email == payload.email.strip().lower())
            )
        # Email yang tidak dikenal tetap diverifikasi supaya waktunya mirip.
        password_hash = admin.password_hash if admin else services.dummy_hash
        valid = await asyncio.to_thread(
            _password_matches, password_hash, payload.password
        )
        if admin is None or not valid:
            services.rates.record(attempts)
            raise unauthorized("Email atau kata sandi salah.")
    token = token_urlsafe(32)
    lifetime = timedelta(hours=settings.session_hours)
    now = datetime.now(UTC)
    async with AsyncSession(services.engine) as session, session.begin():
        await session.execute(
            delete(AdminSession).where(AdminSession.expires_at <= now)
        )
        session.add(
            AdminSession(
                admin_id=admin.id,
                token_hash=hash_token(token),
                expires_at=now + lifetime,
            )
        )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=True,
        samesite="strict",
    )
    return AdminOut(id=admin.id, email=admin.email)


@router.post("/logout", status_code=204, summary="Keluar")
async def logout(
    current: CurrentSession, response: Response, services: ServicesDep
) -> None:
    async with AsyncSession(services.engine) as session, session.begin():
        await session.execute(
            delete(AdminSession).where(AdminSession.id == current[0].id)
        )
    services.hub.close_session(current[0].id)
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=True, samesite="strict"
    )


@router.get("/me", summary="Admin yang sedang masuk")
async def me(current: CurrentSession) -> AdminOut:
    return AdminOut(id=current[1].id, email=current[1].email)


def _documents() -> Select[Document, DocumentVersion]:
    """Dokumen beserta versi terakhirnya."""
    latest = (
        select(func.max(DocumentVersion.version_no))
        .where(DocumentVersion.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery()
    )
    return select(Document, DocumentVersion).join(
        DocumentVersion,
        (DocumentVersion.document_id == Document.id)
        & (DocumentVersion.version_no == latest),
    )


def _document_out(document: Document, version: DocumentVersion) -> DocumentOut:
    return DocumentOut.model_validate(
        {
            "id": document.id,
            "type": document.type,
            "title": document.title,
            "is_active": document.is_active,
            "filename": version.filename,
            "version_no": version.version_no,
            "status": version.status,
            "error_message": version.error_message,
            "created_at": version.created_at,
        }
    )


@documents.get("", summary="Daftar dokumen dan statusnya")
async def list_documents(
    services: ServicesDep,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> DocumentList:
    query = _documents()
    if cursor:
        query = query.where(
            tuple_(Document.created_at, Document.id)
            < tuple_(*decode_cursor(BY_TIME, cursor))
        )
    async with AsyncSession(services.engine) as session:
        rows = (
            await session.execute(
                query.order_by(Document.created_at.desc(), Document.id.desc()).limit(
                    limit + 1
                )
            )
        ).all()
    items = [_document_out(document, version) for document, version in rows[:limit]]
    following = None
    if len(rows) > limit:
        last = rows[limit - 1][0]
        following = encode_cursor(BY_TIME, (last.created_at, last.id))
    return DocumentList(items=items, next_cursor=following)


@documents.post("", status_code=202, summary="Unggah dokumen toko")
async def upload_document(
    file: UploadFile,
    type: Annotated[DocumentType, Form()],
    is_fictional: Annotated[bool, Form(description="Pernyataan bahwa isinya fiktif")],
    services: ServicesDep,
) -> DocumentOut:
    if not is_fictional:
        raise ApiError(
            422, "validation_error", "Nyatakan dulu bahwa isi dokumen ini fiktif."
        )
    raw = await file.read(MAX_BYTES + 1)
    name = "".join(c for c in PurePath(file.filename or "").name if c.isprintable())
    try:
        chunks = await asyncio.to_thread(
            parse_content,
            name,
            raw,
            type,
            services.encoder.count,
            services.settings.chunk_max_tokens,
        )
    except DocumentTooLarge as exc:
        raise ApiError(413, "file_too_large", str(exc)) from exc
    except ValueError as exc:
        raise ApiError(422, "invalid_document", str(exc)) from exc
    async with (
        AsyncSession(services.engine, expire_on_commit=False) as session,
        session.begin(),
    ):
        version = await add_document(session, name, raw, type, chunks)
        document = await session.get_one(Document, version.document_id)
    services.spawn(process_document(services, version.id))
    return _document_out(document, version)


async def process_document(services: Services, version_id: UUID) -> None:
    try:
        # Satu dokumen dalam satu waktu agar pemakaian memori terjaga.
        async with services.document_lock:
            status = await process_version(
                services.engine, services.encoder, services.settings, version_id
            )
        if status is None:
            return
        async with AsyncSession(services.engine) as session:
            row = (
                await session.execute(
                    _documents().where(DocumentVersion.id == version_id)
                )
            ).one()
        services.hub.to_admins(
            {
                "type": "document.status_changed",
                "data": _document_out(row[0], row[1]).model_dump(mode="json"),
            }
        )
    except Exception as exc:
        log_exception(f"pemrosesan dokumen gagal version={version_id}", exc)


async def resume_documents(services: Services) -> None:
    for version_id in await pending_versions(services.engine):
        services.spawn(process_document(services, version_id))


router.include_router(documents)
router.include_router(handoffs)
