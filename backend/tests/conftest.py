import asyncio
import os
from collections.abc import Callable, Iterator
from unittest.mock import Mock

import psycopg
import pytest
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from sahut.config import Settings
from sahut.database import Base, database_url, ensure_database, migrate
from sahut.models import RetrievedChunk
from sahut.retrieval import Index


@pytest.fixture
def settings() -> Settings:
    return Settings(
        gemini_api_key=SecretStr("tiruan"),
        gemini_model="model-tiruan",
        gemini_retry_delay_seconds=0,
        retrieval_min_score=0.5,
    )


@pytest.fixture
def chunk() -> RetrievedChunk:
    return RetrievedChunk(
        document_type="policy",
        document_title="Kebijakan Toko",
        heading="Penukaran ukuran",
        content="Kebijakan Toko\nPenukaran ukuran\nMaksimal 7 hari.",
        score=0.9,
    )


@pytest.fixture
def index(chunk: RetrievedChunk) -> Mock:
    fake = Mock(spec=Index)
    fake.search.return_value = [chunk]
    return fake


@pytest.fixture
def inline_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    async def inline[**P, T](
        fn: Callable[P, T], *args: P.args, **kwargs: P.kwargs
    ) -> T:
        return fn(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", inline)


@pytest.fixture(scope="session")
def database() -> Iterator[Settings]:
    settings = Settings()
    # Satu database per proses agar berkas test bisa dijalankan bersamaan.
    name = f"sahut_{os.getpid()}_test"
    url = database_url(settings, "postgres")
    params = url.translate_connect_args(username="user", database="dbname")

    def drop() -> None:
        with psycopg.connect(autocommit=True, **params) as connection:
            # Perintah evaluasi memakai database sendiri dengan akhiran _eval.
            for each in (name, f"{name}_eval"):
                connection.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                        sql.Identifier(each)
                    )
                )

    try:
        drop()
        ensure_database(settings, name)
    except psycopg.OperationalError:
        pytest.fail(
            "PostgreSQL tidak bisa dihubungi. Jalankan: docker compose up -d db"
        )
    migrate(settings, name)
    yield settings.model_copy(update={"postgres_db": name})
    drop()


@pytest.fixture
def engine(database: Settings) -> AsyncEngine:
    engine = create_async_engine(
        database_url(database), poolclass=NullPool, hide_parameters=True
    )

    async def truncate() -> None:
        tables = ", ".join(Base.metadata.tables)
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                f"TRUNCATE {tables} RESTART IDENTITY CASCADE"
            )

    asyncio.run(truncate())
    return engine
