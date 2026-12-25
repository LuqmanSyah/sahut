import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from encoders import FakeEncoder
from fastapi.testclient import TestClient
from google.genai import errors

from sahut.config import Settings
from sahut.llm import ANSWER, GeminiClient, Limiter, Task
from sahut.models import LlmOutput

from .conftest import (
    API,
    ORIGIN,
    FakeLlm,
    MakeClient,
    Store,
    eventually,
    read,
    send,
    start,
    upload_and_wait,
    wait_messages,
)

HUMAN = "Mau ngomong sama admin dong"


def status(client: TestClient, token: str) -> str:
    return str(read(client, token).json()["status"])


def handed_off(client: TestClient) -> str:
    """Percakapan baru yang sudah menunggu admin."""
    token = str(start(client, HUMAN).json()["token"])
    wait_messages(client, token, 2)
    return token


def resolve(db: Store) -> None:
    # "Tandai selesai" baru ada di Tahap 4.
    db.run("UPDATE handoffs SET resolved_at = now()")
    db.run("UPDATE conversations SET status = 'resolved'")


def test_answer_with_source(admin: TestClient, db: Store) -> None:
    upload_and_wait(admin, db)
    created = start(admin)
    assert created.status_code == 201
    data = created.json()
    assert data["status"] == "ai_active" and data["message"]["seq"] == 1
    messages = wait_messages(admin, data["token"], 2)
    assert messages[1]["sender"] == "ai"
    assert messages[1]["body"] == "Tidak menerima COD."
    assert messages[1]["sources"] == ["FAQ Toko, Bisa COD?"]
    assert messages[1]["created_at"].endswith("Z")
    assert read(admin, data["token"], 1).json()["messages"] == messages[1:]
    assert db.run("SELECT outcome, reason, raw_output IS NULL FROM ai_decisions") == [
        ("answered", None, False)
    ]
    assert db.run(
        "SELECT position, source_label, chunk_id IS NULL FROM message_sources"
    ) == [(1, "FAQ Toko, Bisa COD?", False)]


def test_follow_up_uses_history(admin: TestClient, db: Store, llm: FakeLlm) -> None:
    upload_and_wait(admin, db)
    token = start(admin, "Bisa COD?").json()["token"]
    wait_messages(admin, token, 2)
    sent = send(admin, token, "kalau transfer?")
    assert sent.status_code == 202 and sent.json()["message"]["seq"] == 3
    wait_messages(admin, token, 4)
    assert "Bisa COD?" in llm.inputs[1] and "Tidak menerima COD." in llm.inputs[1]


def test_small_talk_has_no_source(client: TestClient, llm: FakeLlm) -> None:
    llm.output = LlmOutput(
        intent="small_talk", answer_status="not_found", answer=None, source_ids=[]
    )
    token = start(client, "makasih ya").json()["token"]
    reply = wait_messages(client, token, 2)[1]
    assert reply["sender"] == "ai" and reply["sources"] == []
    assert status(client, token) == "ai_active"


def test_handoff_is_recorded_and_announced(client: TestClient, db: Store) -> None:
    token = start(client, "Ada toko fisiknya?").json()["token"]
    notice = wait_messages(client, token, 2)[1]
    assert notice["sender"] == "system"
    assert "Senin–Sabtu, pukul 09.00–17.00 WIB" in notice["body"]
    assert "Buka lagi chat ini" in notice["body"]
    assert status(client, token) == "waiting_admin"
    assert db.run("SELECT reason, resolved_at FROM handoffs") == [("not_found", None)]


@pytest.mark.parametrize("state", ["waiting_admin", "admin_active"])
def test_ai_is_silent_until_resolved(
    client: TestClient, db: Store, llm: FakeLlm, encoder: FakeEncoder, state: str
) -> None:
    token = handed_off(client)
    db.run("UPDATE conversations SET status = :state", state=state)
    encoder.error = AssertionError("Embedding tidak boleh dipanggil.")
    assert send(client, token, "Halo admin?").status_code == 202
    assert send(client, token, "Masih di sana?").status_code == 202
    assert llm.inputs == []
    assert len(read(client, token).json()["messages"]) == 4
    assert db.run("SELECT count(*) FROM ai_decisions") == [(1,)]

    encoder.error = None
    resolve(db)
    assert send(client, token, "Bisa COD?").status_code == 202
    messages = wait_messages(client, token, 6)
    assert len(llm.inputs) == 1
    # Pesan sebelum "selesai" tidak ikut menjadi riwayat.
    assert "Halo admin?" not in llm.inputs[0]
    assert messages[-1]["sender"] == "system"
    assert db.run("SELECT count(*) FROM handoffs") == [(2,)]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("", "validation_error"),
        ("  \n ", "validation_error"),
        ("x" * 501, "message_too_long"),
        ("a\x00b", "validation_error"),
    ],
)
def test_invalid_body(
    client: TestClient, db: Store, llm: FakeLlm, body: str, code: str
) -> None:
    response = start(client, body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert db.run("SELECT count(*) FROM messages") == [(0,)] and llm.inputs == []


def test_longest_body_and_broken_unicode(client: TestClient) -> None:
    assert start(client, "x" * 500).status_code == 201
    response = client.post(
        f"{API}/widget/conversations",
        content=b'{"client_message_id": "%s", "body": "a\\ud800"}'
        % str(uuid4()).encode(),
        headers={"Origin": ORIGIN, "Content-Type": "application/json"},
    )
    assert response.status_code == 422


def test_validation_error_does_not_echo_input(client: TestClient) -> None:
    response = start(client, "rahasia pelanggan", key="bukan-uuid-rahasia")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "rahasia" not in response.text


def test_resend_is_stored_once(client: TestClient, db: Store, llm: FakeLlm) -> None:
    token = start(client, "Bisa COD?").json()["token"]
    wait_messages(client, token, 2)
    resolve(db)
    key = str(uuid4())
    first = send(client, token, "Bisa transfer?", key)
    wait_messages(client, token, 4)
    again = send(client, token, "Bisa transfer?", key)
    assert again.status_code == 202 and again.json() == first.json()
    assert db.run("SELECT count(*) FROM messages WHERE sender = 'customer'") == [(2,)]
    assert len(llm.inputs) == 2


def test_lost_first_response_can_be_resent(client: TestClient, db: Store) -> None:
    key = str(uuid4())
    first = start(client, HUMAN, key).json()
    again = start(client, HUMAN, key)
    assert again.status_code == 201
    assert again.json()["conversation_id"] == first["conversation_id"]
    assert read(client, first["token"]).status_code == 401
    assert read(client, again.json()["token"]).status_code == 200
    # Isi berbeda atau terlalu lama: percakapan baru, percakapan lama tetap tertutup.
    other = start(client, "Bisa COD?", key).json()
    assert other["conversation_id"] != first["conversation_id"]
    db.run("UPDATE conversations SET created_at = now() - interval '11 minutes'")
    late = start(client, HUMAN, key).json()
    assert late["conversation_id"] != first["conversation_id"]


def test_concurrent_first_messages_make_one_conversation(
    client: TestClient, db: Store
) -> None:
    key = str(uuid4())
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: start(client, HUMAN, key), range(4)))
    assert {r.status_code for r in results} == {201}
    assert db.run("SELECT count(*) FROM conversations") == [(1,)]


def test_message_in_progress(client: TestClient, db: Store, llm: FakeLlm) -> None:
    llm.delay = 0.3
    token = start(client).json()["token"]
    response = send(client, token, "Satu lagi")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "message_in_progress"
    wait_messages(client, token, 2)
    assert db.run("SELECT count(*) FROM messages") == [(2,)]
    assert len(llm.inputs) == 1


def test_personal_data_never_stored_logged_or_sent(
    client: TestClient, db: Store, llm: FakeLlm, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    body = "Hubungi dina@contoh.id atau 081234567890, bisa COD?"
    created = start(client, body)
    assert "[email disamarkan]" in created.json()["message"]["body"]
    token = created.json()["token"]
    wait_messages(client, token, 2)
    stored = str(db.run("SELECT * FROM messages")) + str(
        db.run("SELECT * FROM ai_decisions")
    )
    for place in (created.text, stored, "".join(llm.inputs), caplog.text):
        assert "dina@contoh.id" not in place and "081234567890" not in place
    assert "disamarkan" not in caplog.text and token not in caplog.text
    assert "testclient" not in caplog.text  # Alamat klien pada TestClient.
    assert "/widget/conversations 201" in caplog.text


def fail(llm: FakeLlm) -> None:
    llm.fail()


def crash(llm: FakeLlm) -> None:
    llm.error = RuntimeError("isi pesan rahasia")


def hang(llm: FakeLlm) -> None:
    llm.delay = 30


@pytest.mark.parametrize(
    ("breakage", "error"), [(fail, "server_error"), (crash, None), (hang, "timeout")]
)
def test_ai_failure_hands_off(
    make_client: MakeClient,
    db: Store,
    llm: FakeLlm,
    caplog: pytest.LogCaptureFixture,
    breakage: Callable[[FakeLlm], None],
    error: str | None,
) -> None:
    breakage(llm)
    with make_client(reply_deadline_seconds=0.3) as client:
        token = start(client).json()["token"]
        notice = wait_messages(client, token, 2)[1]
        assert notice["body"].startswith("Asisten AI sedang tidak tersedia.")
        assert status(client, token) == "waiting_admin"
    assert db.run("SELECT reason, llm_error FROM ai_decisions") == [
        ("ai_unavailable", error)
    ]
    assert db.run("SELECT count(*) FROM failed_questions") == [(0,)]
    assert "rahasia" not in caplog.text


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """GeminiClient asli dengan panggilan jaringan tiruan."""
    create = AsyncMock()
    original = GeminiClient.__init__

    def init(
        self: GeminiClient[Any], settings: Settings, task: Task[Any], limiter: Limiter
    ) -> None:
        original(self, settings, task, limiter)
        monkeypatch.setattr(self.client.aio.interactions, "create", create)

    monkeypatch.setattr(GeminiClient, "__init__", init)
    return create


def api_error(code: int, message: str = "sibuk") -> errors.APIError:
    return errors.APIError(code, {"error": {"message": message}})


@pytest.fixture
def make_real(config: Settings, encoder: FakeEncoder) -> MakeClient:
    from pydantic import SecretStr

    from sahut.api.app import create_app

    def make(**changes: object) -> TestClient:
        values = {
            "gemini_api_key": SecretStr("tiruan"),
            "gemini_model": "model-tiruan",
            "gemini_retry_delay_seconds": 0,
        }
        settings = config.model_copy(update=values | changes)
        return TestClient(
            create_app(settings, encoder=encoder), base_url="https://testserver"
        )

    return make


@pytest.mark.parametrize("error", [TimeoutError(), api_error(503), api_error(429)])
def test_gemini_is_retried_once(
    make_real: MakeClient, gemini: AsyncMock, db: Store, error: Exception
) -> None:
    gemini.side_effect = error
    with make_real() as client:
        token = start(client).json()["token"]
        wait_messages(client, token, 2)
    answers = [
        call
        for call in gemini.await_args_list
        if call.kwargs["system_instruction"] == ANSWER.instruction
    ]
    assert len(answers) == 2
    assert db.run("SELECT reason FROM handoffs") == [("ai_unavailable",)]
    assert db.run(
        "SELECT request_count FROM llm_usage_daily WHERE purpose = 'answer'"
    ) == [(2,)]


def test_exhausted_quota_stops_calls_after_restart(
    make_real: MakeClient, gemini: AsyncMock, db: Store
) -> None:
    gemini.side_effect = api_error(429, "Quota exceeded: requests per day")
    for _ in range(2):
        with make_real() as client:
            token = start(client).json()["token"]
            assert wait_messages(client, token, 2)[1]["sender"] == "system"
            assert client.get("/healthz").status_code == 200
    assert gemini.await_count == 1
    assert db.run("SELECT llm_error FROM ai_decisions") == [("daily_quota",)] * 2


def test_daily_limit_survives_restart(
    make_real: MakeClient, gemini: AsyncMock, db: Store
) -> None:
    gemini.side_effect = api_error(503)
    # Kuota 5: total 4 panggilan. Pesan pertama memakai 2 untuk jawaban dan 2 untuk
    # ringkasan, sehingga setelah server menyala lagi tidak ada yang tersisa.
    for handoffs in (1, 2, 3):
        with make_real(llm_daily_quota=5) as client:
            wait_messages(client, start(client).json()["token"], 2)
            eventually(
                lambda: db.run(
                    "SELECT 1 FROM handoffs HAVING count(*) = :total "
                    "AND bool_and(summary_status = 'fallback')",
                    total=handoffs,  # noqa: B023
                )
            )
        assert gemini.await_count == 4
        assert db.run(
            "SELECT purpose, request_count FROM llm_usage_daily ORDER BY purpose"
        ) == [("answer", 2), ("summary", 2)]


def test_unfinished_message_continues_after_restart(
    make_client: MakeClient, db: Store, llm: FakeLlm
) -> None:
    llm.delay = 30
    with make_client() as client:
        token = start(client).json()["token"]
        eventually(lambda: llm.inputs)
    assert db.run("SELECT count(*) FROM ai_decisions") == [(0,)]
    llm.delay = 0
    with make_client() as client:
        wait_messages(client, token, 2)
    assert db.run("SELECT count(*) FROM ai_decisions") == [(1,)]


def test_token_opens_only_its_conversation(client: TestClient, db: Store) -> None:
    mine, other = (start(client, HUMAN).json() for _ in range(2))
    for data in (mine, other):
        wait_messages(client, data["token"], 2)
    assert (
        read(client, mine["token"]).json()["conversation_id"] == mine["conversation_id"]
    )
    send(client, mine["token"], "Pesan milik saya")
    assert "Pesan milik saya" not in read(client, other["token"]).text
    # Token tidak disimpan apa adanya, dan ID percakapan bukan kunci.
    assert mine["token"] not in str(db.run("SELECT * FROM conversations"))
    for wrong in (mine["conversation_id"], mine["token"][:-1], "x"):
        response = read(client, wrong)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"
        assert send(client, wrong).status_code == 401
    assert client.get(f"{API}/widget/conversation").status_code == 401
    db.run("DELETE FROM conversations")
    assert read(client, mine["token"]).status_code == 401


def test_origin_and_cors(client: TestClient) -> None:
    url = f"{API}/widget/conversations"
    body = {"client_message_id": str(uuid4()), "body": HUMAN}
    for headers in ({}, {"Origin": "https://jahat.contoh"}, {"Origin": "null"}):
        response = client.post(url, json=body, headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "origin_not_allowed"
    config = f"{API}/widget/config"
    assert client.get(config).status_code == 200
    assert client.get(config, headers={"Origin": "https://jahat"}).status_code == 403
    allowed = client.get(config, headers={"Origin": ORIGIN})
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-credentials" not in allowed.headers
    assert "fiktif" in allowed.json()["notice"]
    assert "AI" in allowed.json()["greeting"]
    assert len(allowed.json()["example_questions"]) == 3


def test_unknown_path_uses_error_format(client: TestClient) -> None:
    assert client.get("/api/v1/tidak-ada").json()["error"]["code"] == "not_found"
    assert client.get("/docs").status_code == 200
