import time
from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import pytest
from argon2 import PasswordHasher
from encoders import FakeEncoder
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import NullPool

from sahut.api.app import create_app
from sahut.config import Settings
from sahut.database import database_url
from sahut.llm import LlmError, LlmResult
from sahut.models import LlmOutput
from sahut.summary import SummaryOutput

ORIGIN = "https://toko.contoh"
ADMIN_ORIGIN = "https://testserver"
EMAIL, PASSWORD = "raka@contoh.id", "kata-sandi-fiktif"
FAQ = b"# FAQ Toko\n\n## Bisa COD?\nTidak menerima COD.\n\n## Lama kirim\nMaksimal 4 hari.\n"
API = "/api/v1"


class FakeLlm:
    """LLM tiruan yang menjawab dari S1, kecuali diatur lain."""

    def __init__(self) -> None:
        self.inputs: list[str] = []
        self.error: Exception | None = None
        self.delay = 0.0
        self.output = LlmOutput(
            intent="general_question",
            answer_status="answered",
            answer="Tidak menerima COD.",
            source_ids=["S1"],
        )

    async def generate(self, data: str) -> LlmResult:
        import asyncio

        self.inputs.append(data)
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return LlmResult(self.output, self.output.model_dump_json(), 1)

    def fail(self) -> None:
        self.error = LlmError("server_error", 2)


class FakeSummarizer:
    """LLM tiruan untuk ringkasan."""

    def __init__(self) -> None:
        self.inputs: list[str] = []
        self.error: Exception | None = None
        self.delay = 0.0
        self.text = "Pelanggan minta dihubungkan ke admin."

    async def generate(self, data: str) -> LlmResult[SummaryOutput]:
        import asyncio

        self.inputs.append(data)
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return LlmResult(SummaryOutput(summary=self.text), "{}", 1)


class Store:
    """Akses SQL langsung untuk menyiapkan dan memeriksa keadaan."""

    def __init__(self, settings: Settings) -> None:
        self.engine = create_sync_engine(database_url(settings), poolclass=NullPool)

    def run(self, sql: str, **values: object) -> list[tuple[Any, ...]]:
        with self.engine.begin() as connection:
            result = connection.execute(text(sql), values)
            return [tuple(r) for r in result] if result.returns_rows else []


@pytest.fixture
def config(engine: AsyncEngine, database: Settings) -> Settings:
    return database.model_copy(
        update={
            "widget_origins": [ORIGIN],
            "admin_origins": [ADMIN_ORIGIN],
            "retrieval_min_score": 0.1,
            "conversation_messages_per_minute": 6,
            "ip_messages_per_minute": 15,
            "ip_messages_per_day": 100,
            "ip_conversations_per_hour": 5,
            "summary_refresh_seconds": 0.05,
            "retention_days": 30,
            "demo_documents": False,
        }
    )


@pytest.fixture
def db(config: Settings) -> Store:
    return Store(config)


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm()


@pytest.fixture
def summarizer() -> FakeSummarizer:
    return FakeSummarizer()


@pytest.fixture
def encoder() -> FakeEncoder:
    return FakeEncoder()


type MakeClient = Callable[..., TestClient]


@pytest.fixture
def make_client(
    config: Settings, llm: FakeLlm, summarizer: FakeSummarizer, encoder: FakeEncoder
) -> MakeClient:
    def make(**changes: object) -> TestClient:
        app: FastAPI = create_app(
            config.model_copy(update=changes),
            llm=llm,
            summarizer=summarizer,
            encoder=encoder,
        )
        return TestClient(app, base_url=ADMIN_ORIGIN)

    return make


@pytest.fixture
def client(make_client: MakeClient) -> Iterator[TestClient]:
    with make_client() as client:
        yield client


@pytest.fixture
def admin(client: TestClient, db: Store) -> TestClient:
    add_admin(db)
    assert login(client).status_code == 200
    return client


def add_admin(db: Store) -> None:
    light = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    db.run(
        "INSERT INTO admins VALUES (:id, :email, :hash)",
        id=uuid4(),
        email=EMAIL,
        hash=light.hash(PASSWORD),
    )


def login(client: TestClient, password: str = PASSWORD, email: str = EMAIL) -> Response:
    return client.post(
        f"{API}/admin/login",
        json={"email": email, "password": password},
        headers={"Origin": ADMIN_ORIGIN},
    )


def upload(
    client: TestClient,
    raw: bytes = FAQ,
    name: str = "faq.md",
    kind: str = "faq",
    fictional: str = "true",
) -> Response:
    return client.post(
        f"{API}/admin/documents",
        files={"file": (name, raw)},
        data={"type": kind, "is_fictional": fictional},
        headers={"Origin": ADMIN_ORIGIN},
    )


def start(
    client: TestClient, body: str = "Bisa COD?", key: str | None = None
) -> Response:
    return client.post(
        f"{API}/widget/conversations",
        json={"client_message_id": key or str(uuid4()), "body": body},
        headers={"Origin": ORIGIN},
    )


def send(
    client: TestClient, token: str, body: str = "Bisa COD?", key: str | None = None
) -> Response:
    return client.post(
        f"{API}/widget/conversation/messages",
        json={"client_message_id": key or str(uuid4()), "body": body},
        headers={"Origin": ORIGIN, "Authorization": f"Bearer {token}"},
    )


def read(client: TestClient, token: str, after_seq: int = 0) -> Response:
    return client.get(
        f"{API}/widget/conversation",
        params={"after_seq": after_seq},
        headers={"Authorization": f"Bearer {token}"},
    )


def eventually[T](probe: Callable[[], T], seconds: float = 5) -> T:
    """Tunggu tugas latar sampai probe bernilai benar."""
    limit = time.monotonic() + seconds
    while not (value := probe()):
        assert time.monotonic() < limit, "Tugas latar tidak selesai."
        time.sleep(0.01)
    return value


def wait_messages(client: TestClient, token: str, count: int) -> list[dict[str, Any]]:
    def enough() -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = read(client, token).json()["messages"]
        return messages if len(messages) >= count else []

    return eventually(enough)


def upload_and_wait(client: TestClient, db: Store) -> None:
    assert upload(client).status_code == 202
    eventually(
        lambda: db.run("SELECT 1 FROM document_versions WHERE status = 'active'")
    )
