import asyncio
from collections.abc import Callable
from unittest.mock import Mock

import pytest
from pydantic import SecretStr

from sahut.config import Settings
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
