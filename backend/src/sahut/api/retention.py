"""Penghapusan otomatis percakapan lama (NF-18)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..database import Conversation, FailedQuestion, Handoff
from .deps import Services
from .errors import log_exception

logger = logging.getLogger("sahut")
INTERVAL_SECONDS = 3600
BATCH = 500


async def delete_expired(engine: AsyncEngine, days: int) -> int:
    """Hapus satu kelompok percakapan lama. Jawaban yang disetujui tetap disimpan."""
    limit = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSession(engine) as session, session.begin():
        expired = (
            await session.scalars(
                select(Conversation.id)
                .where(Conversation.last_message_at < limit)
                .limit(BATCH)
                # Percakapan yang sedang dipakai diperiksa lagi di putaran berikutnya.
                .with_for_update(skip_locked=True)
            )
        ).all()
        # Tunggu persetujuan yang sedang berjalan. Trigger penghapus pertanyaan hanya
        # melihat persetujuan yang selesai sebelum perintah DELETE dimulai.
        await session.execute(
            select(FailedQuestion.id)
            .join(Handoff, FailedQuestion.handoff_id == Handoff.id)
            .where(Handoff.conversation_id.in_(expired))
            .with_for_update(of=FailedQuestion)
        )
        await session.execute(delete(Conversation).where(Conversation.id.in_(expired)))
    return len(expired)


async def delete_all_expired(services: Services) -> None:
    """Hapus semua percakapan lama. Kegagalan dicatat dan dicoba lagi nanti."""
    try:
        while count := await delete_expired(
            services.engine, services.settings.retention_days
        ):
            logger.info("percakapan lama dihapus jumlah=%d", count)
    except Exception as exc:
        log_exception("penghapusan percakapan lama gagal", exc)


async def delete_regularly(services: Services) -> None:
    while True:
        await asyncio.sleep(INTERVAL_SECONDS)
        await delete_all_expired(services)
