from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .config import Settings
from .database import LlmUsageDaily
from .llm import DailyLimitReached, LlmClient, LlmError, LlmResult

type Purpose = Literal["answer", "summary"]
_PACIFIC = ZoneInfo("America/Los_Angeles")
_LOCK = 7_244_801  # Nomor bebas untuk pg_advisory_xact_lock.


def usage_date(now: datetime | None = None) -> date:
    """Tanggal waktu Pasifik, mengikuti reset kuota harian Gemini."""
    return (now or datetime.now(UTC)).astimezone(_PACIFIC).date()


class DailyBudget:
    def __init__(
        self, engine: AsyncEngine, settings: Settings, purpose: Purpose = "answer"
    ) -> None:
        self.engine = engine
        self.purpose = purpose
        self.limit = (
            settings.llm_answer_limit
            if purpose == "answer"
            else settings.llm_daily_limit
        )

    async def wait(self) -> None:
        """Catat satu panggilan sebelum dikirim, atau tolak jika jatah hari ini habis."""
        today = usage_date()
        async with self.engine.begin() as connection:
            await connection.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK}
            )
            used, exhausted = (
                await connection.execute(
                    select(
                        func.coalesce(func.sum(LlmUsageDaily.request_count), 0),
                        func.coalesce(
                            func.bool_or(LlmUsageDaily.quota_exhausted), False
                        ),
                    ).where(LlmUsageDaily.usage_date == today)
                )
            ).one()
            if exhausted or used >= self.limit:
                raise DailyLimitReached
            await self._add(connection, today, request_count=1)

    async def record_tokens(self, input_tokens: int, output_tokens: int) -> None:
        async with self.engine.begin() as connection:
            await self._add(
                connection,
                usage_date(),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

    async def mark_exhausted(self) -> None:
        async with self.engine.begin() as connection:
            await self._add(connection, usage_date(), quota_exhausted=True)

    async def _add(
        self,
        connection: AsyncConnection,
        today: date,
        *,
        request_count: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        quota_exhausted: bool = False,
    ) -> None:
        statement = insert(LlmUsageDaily).values(
            usage_date=today,
            purpose=self.purpose,
            request_count=request_count,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            quota_exhausted=quota_exhausted,
        )
        new = statement.excluded
        await connection.execute(
            statement.on_conflict_do_update(
                index_elements=["usage_date", "purpose"],
                set_={
                    "request_count": LlmUsageDaily.request_count + new.request_count,
                    "input_tokens": LlmUsageDaily.input_tokens + new.input_tokens,
                    "output_tokens": LlmUsageDaily.output_tokens + new.output_tokens,
                    "quota_exhausted": or_(
                        LlmUsageDaily.quota_exhausted, new.quota_exhausted
                    ),
                },
            )
        )


class BudgetedLlm[T: BaseModel]:
    """Catat token dan kuota habis di sekitar GeminiClient."""

    def __init__(self, client: LlmClient[T], budget: DailyBudget) -> None:
        self.client = client
        self.budget = budget

    async def generate(self, data: str) -> LlmResult[T]:
        try:
            result = await self.client.generate(data)
        except LlmError as exc:
            if exc.input_tokens or exc.output_tokens:
                await self.budget.record_tokens(exc.input_tokens, exc.output_tokens)
            # Batas sendiri tidak ditandai agar sisa jatah tetap bisa untuk ringkasan.
            if exc.kind == "daily_quota" and not isinstance(
                exc.__cause__, DailyLimitReached
            ):
                await self.budget.mark_exhausted()
            raise
        await self.budget.record_tokens(result.input_tokens, result.output_tokens)
        return result
