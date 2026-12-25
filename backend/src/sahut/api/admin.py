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
from sqlalchemy.orm import aliased

from ..answers import InvalidState
from ..database import Admin, AdminSession, Document, DocumentVersion
from ..documents import MAX_BYTES, DocumentTooLarge, parse_content
from ..knowledge import (
    add_document,
    add_example_documents,
    add_version,
    pending_versions,
    process_version,
    stop_using,
)
from ..limits import Limit
from ..models import Chunk, DocumentType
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
from .questions import router as questions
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


def _documents() -> Select[Document, DocumentVersion, int | None]:
    """Dokumen, versi terakhirnya, dan nomor versi yang terakhir aktif."""
    version = aliased(DocumentVersion)
    latest = (
        select(func.max(version.version_no))
        .where(version.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery()
    )
    active = (
        select(version.version_no)
        .where(version.document_id == Document.id, version.status == "active")
        .correlate(Document)
        .scalar_subquery()
    )
    return select(Document, DocumentVersion, active).join(
        DocumentVersion,
        (DocumentVersion.document_id == Document.id)
        & (DocumentVersion.version_no == latest),
    )


def _document_out(
    document: Document, version: DocumentVersion, active: int | None = None
) -> DocumentOut:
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
            "active_version_no": active if document.is_active else None,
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
    items = [_document_out(*row) for row in rows[:limit]]
    following = None
    if len(rows) > limit:
        last = rows[limit - 1][0]
        following = encode_cursor(BY_TIME, (last.created_at, last.id))
    return DocumentList(items=items, next_cursor=following)


Fictional = Annotated[bool, Form(description="Pernyataan bahwa isinya fiktif")]


async def _read_file(
    services: Services, file: UploadFile, kind: DocumentType, is_fictional: bool
) -> tuple[str, bytes, list[Chunk]]:
    """Periksa file sebelum disimpan, agar kesalahannya langsung terlihat."""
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
            kind,
            services.encoder.count,
            services.settings.chunk_max_tokens,
        )
    except DocumentTooLarge as exc:
        raise ApiError(413, "file_too_large", str(exc)) from exc
    except ValueError as exc:
        raise ApiError(422, "invalid_document", str(exc)) from exc
    return name, raw, chunks


@documents.post("", status_code=202, summary="Unggah dokumen toko")
async def upload_document(
    file: UploadFile,
    type: Annotated[DocumentType, Form()],
    is_fictional: Fictional,
    services: ServicesDep,
) -> DocumentOut:
    name, raw, chunks = await _read_file(services, file, type, is_fictional)
    async with (
        AsyncSession(services.engine, expire_on_commit=False) as session,
        session.begin(),
    ):
        version = await add_document(session, name, raw, type, chunks)
        document = await session.get_one(Document, version.document_id)
    services.spawn(process_document(services, version.id))
    return _document_out(document, version)


async def _lock_document(session: AsyncSession, document_id: UUID) -> Document:
    """Kunci dokumen yang tidak sedang diproses."""
    document = await session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise ApiError(404, "not_found", "Dokumen tidak ditemukan.")
    if await session.scalar(
        select(DocumentVersion.id).where(
            DocumentVersion.document_id == document_id,
            DocumentVersion.status == "processing",
        )
    ):
        raise InvalidState("Dokumen ini masih diproses. Tunggu sampai selesai.")
    return document


async def _read_document(session: AsyncSession, document_id: UUID) -> DocumentOut:
    row = (
        await session.execute(_documents().where(Document.id == document_id))
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found", "Dokumen tidak ditemukan.")
    return _document_out(*row)


@documents.post(
    "/{document_id}/versions", status_code=202, summary="Unggah versi pengganti"
)
async def upload_version(
    document_id: UUID,
    file: UploadFile,
    is_fictional: Fictional,
    services: ServicesDep,
) -> DocumentOut:
    async with AsyncSession(services.engine) as session:
        # Jenisnya mengikuti dokumen lama, karena menentukan cara file dibaca.
        kind = (await _read_document(session, document_id)).type
    name, raw, _ = await _read_file(services, file, kind, is_fictional)
    async with AsyncSession(services.engine) as session, session.begin():
        await _lock_document(session, document_id)
        version_id = (await add_version(session, document_id, name, raw)).id
        result = await _read_document(session, document_id)
    services.spawn(process_document(services, version_id))
    return result


@documents.post("/{document_id}/deactivate", summary="Berhenti memakai dokumen")
async def deactivate_document(document_id: UUID, services: ServicesDep) -> DocumentOut:
    async with AsyncSession(services.engine) as session, session.begin():
        document = await _lock_document(session, document_id)
        if not document.is_active:
            raise InvalidState("Dokumen ini sudah tidak dipakai AI.")
        document.is_active = False
        await stop_using(session, document_id)
        return await _read_document(session, document_id)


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
                "data": _document_out(*row).model_dump(mode="json"),
            }
        )
    except Exception as exc:
        log_exception(f"pemrosesan dokumen gagal version={version_id}", exc)


async def add_demo_documents(services: Services) -> None:
    """Isi toko yang belum punya dokumen. Pemrosesannya oleh resume_documents."""
    async with AsyncSession(services.engine) as session, session.begin():
        if not await session.scalar(select(func.count()).select_from(Document)):
            await add_example_documents(session, services.encoder, services.settings)


async def resume_documents(services: Services) -> None:
    for version_id in await pending_versions(services.engine):
        services.spawn(process_document(services, version_id))


router.include_router(documents)
router.include_router(handoffs)
router.include_router(questions)
