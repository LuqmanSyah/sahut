from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from .conftest import (
    FakeLlm,
    MakeClient,
    Store,
    read,
    send,
    start,
    wait_messages,
)

HUMAN = "Mau ngomong sama admin dong"


def assert_limited(response: Response, longest: int) -> None:
    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "rate_limited"
    assert 0 < error["retry_after"] <= longest
    assert response.headers["Retry-After"] == str(error["retry_after"])


def test_messages_per_conversation(client: TestClient, db: Store) -> None:
    token = start(client, HUMAN).json()["token"]
    wait_messages(client, token, 2)
    key = str(uuid4())
    assert send(client, token, "Halo?", key).status_code == 202
    for _ in range(4):
        assert send(client, token, "Halo?").status_code == 202
    assert_limited(send(client, token, "Halo?"), 60)
    # Pengiriman ulang pesan yang sudah tersimpan tidak memakai jatah.
    assert send(client, token, "Halo?", key).status_code == 202
    assert db.run("SELECT count(*) FROM messages WHERE sender = 'customer'") == [(6,)]
    # Percakapan lain tidak ikut dibatasi.
    assert start(client, HUMAN).status_code == 201


@pytest.mark.parametrize(
    ("setting", "longest"),
    [("ip_messages_per_minute", 60), ("ip_messages_per_day", 86400)],
)
def test_messages_per_ip(
    make_client: MakeClient, db: Store, llm: FakeLlm, setting: str, longest: int
) -> None:
    with make_client(**{setting: 3}) as client:
        tokens = [start(client, HUMAN).json()["token"] for _ in range(2)]
        for token in tokens:
            wait_messages(client, token, 2)
        assert send(client, tokens[0], "Halo?").status_code == 202
        assert_limited(send(client, tokens[1], "Bisa COD?"), longest)
        assert_limited(start(client, "Bisa COD?"), longest)
        assert read(client, tokens[1]).status_code == 200
    assert llm.inputs == []
    assert db.run("SELECT count(*) FROM messages WHERE sender = 'customer'") == [(3,)]


def test_new_conversations_per_ip(client: TestClient, db: Store, llm: FakeLlm) -> None:
    key = str(uuid4())
    assert start(client, HUMAN, key).status_code == 201
    for _ in range(4):
        assert start(client, HUMAN).status_code == 201
    assert_limited(start(client, "Bisa COD?"), 3600)
    assert start(client, HUMAN, key).status_code == 201
    assert llm.inputs == []
    assert db.run("SELECT count(*) FROM conversations") == [(5,)]


def test_default_limits_match_prd() -> None:
    from sahut.config import Settings

    fields = Settings.model_fields
    assert {
        name: fields[name].default
        for name in (
            "message_max_chars",
            "conversation_messages_per_minute",
            "ip_messages_per_minute",
            "ip_messages_per_day",
            "ip_conversations_per_hour",
            "llm_daily_share",
            "llm_answer_share",
        )
    } == {
        "message_max_chars": 500,
        "conversation_messages_per_minute": 6,
        "ip_messages_per_minute": 15,
        "ip_messages_per_day": 100,
        "ip_conversations_per_hour": 5,
        "llm_daily_share": 0.8,
        "llm_answer_share": 0.9,
    }
