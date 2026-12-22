import asyncio
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

import sahut.budget
from sahut.budget import BudgetedLlm, DailyBudget, usage_date
from sahut.config import Settings
from sahut.database import create_engine
from sahut.llm import DailyLimitReached, LlmError, LlmResult
from sahut.models import LlmOutput


@pytest.fixture
def small(database: Settings) -> Settings:
    # Kuota 10: total 8 panggilan, 7 di antaranya untuk jawaban.
    return database.model_copy(update={"llm_daily_quota": 10})


async def spend(budget: DailyBudget, attempts: int) -> int:
    results = await asyncio.gather(
        *(budget.wait() for _ in range(attempts)), return_exceptions=True
    )
    assert all(r is None or isinstance(r, DailyLimitReached) for r in results)
    return sum(r is None for r in results)


def test_default_limits() -> None:
    settings = Settings(llm_daily_quota=100, llm_daily_share=0.8, llm_answer_share=0.9)
    assert (settings.llm_answer_limit, settings.llm_daily_limit) == (72, 80)


def test_answers_leave_room_for_summaries(engine: AsyncEngine, small: Settings) -> None:
    async def scenario() -> None:
        assert await spend(DailyBudget(engine, small), 20) == 7
        assert await spend(DailyBudget(engine, small, "summary"), 5) == 1
        assert await spend(DailyBudget(engine, small), 1) == 0

    asyncio.run(scenario())


def test_count_survives_restart(engine: AsyncEngine, small: Settings) -> None:
    async def server(attempts: int) -> int:
        fresh = create_engine(small)
        try:
            return await spend(DailyBudget(fresh, small), attempts)
        finally:
            await fresh.dispose()

    assert asyncio.run(server(5)) == 5
    assert asyncio.run(server(5)) == 2


def test_resets_at_pacific_midnight(
    engine: AsyncEngine, small: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 23 Desember pukul 14.59 WIB masih tanggal 22 di Pasifik.
    assert usage_date(datetime(2026, 12, 23, 7, 59, tzinfo=UTC)) == date(2026, 12, 22)
    assert usage_date(datetime(2026, 12, 23, 8, 0, tzinfo=UTC)) == date(2026, 12, 23)

    async def scenario() -> None:
        budget = DailyBudget(engine, small)
        await budget.mark_exhausted()
        assert await spend(budget, 1) == 0
        monkeypatch.setattr(sahut.budget, "usage_date", lambda: date(2099, 1, 1))
        assert await spend(budget, 10) == 7

    asyncio.run(scenario())


class Client:
    def __init__(self, result: LlmResult | LlmError) -> None:
        self.result = result

    async def generate(self, data: str) -> LlmResult:
        if isinstance(self.result, LlmError):
            raise self.result
        return self.result


async def usage(engine: AsyncEngine) -> list[tuple[object, ...]]:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT purpose, request_count, input_tokens, output_tokens, "
                "quota_exhausted FROM llm_usage_daily"
            )
        )
        return [tuple(r) for r in rows]


def test_tokens_are_recorded(engine: AsyncEngine, small: Settings) -> None:
    output = LlmOutput(
        intent="small_talk", answer_status="not_found", answer=None, source_ids=[]
    )
    ok = LlmResult(output, "{}", 1, input_tokens=100, output_tokens=20)
    failed = LlmError("invalid_output", 2, input_tokens=30, output_tokens=5)

    async def scenario() -> None:
        budget = DailyBudget(engine, small)
        await budget.wait()
        await BudgetedLlm(Client(ok), budget).generate("x")
        with pytest.raises(LlmError):
            await BudgetedLlm(Client(failed), budget).generate("x")
        assert await usage(engine) == [("answer", 1, 130, 25, False)]

    asyncio.run(scenario())


def test_only_gemini_quota_blocks_everything(
    engine: AsyncEngine, small: Settings
) -> None:
    own = LlmError("daily_quota", 0)
    own.__cause__ = DailyLimitReached()

    async def scenario() -> None:
        budget = DailyBudget(engine, small)
        summary = DailyBudget(engine, small, "summary")
        with pytest.raises(LlmError):
            await BudgetedLlm(Client(own), budget).generate("x")
        assert await spend(summary, 1) == 1
        with pytest.raises(LlmError):
            await BudgetedLlm(Client(LlmError("daily_quota", 1)), budget).generate("x")
        assert await spend(summary, 1) == 0

    asyncio.run(scenario())
