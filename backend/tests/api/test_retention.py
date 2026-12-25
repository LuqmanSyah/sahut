"""Penghapusan otomatis (NF-18)."""

import asyncio
import logging
from threading import Thread

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from sahut.api import retention
from sahut.api.retention import delete_expired
from sahut.models import LlmOutput

from .conftest import (
    FakeLlm,
    FakeSummarizer,
    MakeClient,
    Store,
    add_admin,
    eventually,
    login,
    read,
    start,
    wait_messages,
)
from .test_handoffs import HUMAN
from .test_questions import ANSWER, MESSAGE, QUESTIONS, ask, draft, publish, questions

TABLES = "messages", "ai_decisions", "handoffs", "conversations"
NOT_FOUND = LlmOutput(
    intent="general_question", answer_status="not_found", answer=None, source_ids=[]
)


def age(db: Store, days: int, body: str) -> None:
    """Ubah umur percakapan yang memuat pesan ini."""
    db.run(
        "UPDATE conversations SET last_message_at = now() - make_interval(days => :days)"
        " WHERE id IN (SELECT conversation_id FROM messages WHERE body = :body)",
        days=days,
        body=body,
    )


def delete(engine: AsyncEngine) -> int:
    # Dibatasi waktunya, agar test gagal dan tidak menggantung saat menunggu kunci.
    return asyncio.run(asyncio.wait_for(delete_expired(engine, 30), 5))


def count(db: Store, table: str) -> int:
    return int(db.run(f"SELECT count(*) FROM {table}")[0][0])


def test_only_expired_conversations_are_deleted(
    make_client: MakeClient, db: Store, llm: FakeLlm, caplog: pytest.LogCaptureFixture
) -> None:
    llm.output = NOT_FOUND
    with make_client() as client:
        old = start(client, MESSAGE).json()["token"]
        recent = start(client, HUMAN).json()["token"]
        wait_messages(client, old, 2)
        wait_messages(client, recent, 2)
        assert count(db, "failed_questions") == 1
    age(db, 31, MESSAGE)
    age(db, 29, HUMAN)

    caplog.set_level(logging.INFO, "sahut")
    with make_client() as client:
        eventually(lambda: read(client, old).status_code == 401)
        assert len(read(client, recent).json()["messages"]) == 2
    assert [count(db, table) for table in TABLES] == [2, 1, 1, 1]
    # Pertanyaan yang belum disetujui ikut terhapus.
    assert count(db, "failed_questions") == 0
    assert "percakapan lama dihapus jumlah=1" in caplog.text


def test_expired_work_is_not_resumed(
    make_client: MakeClient, db: Store, llm: FakeLlm, summarizer: FakeSummarizer
) -> None:
    llm.delay = summarizer.delay = 30
    with make_client() as client:
        start(client, MESSAGE)
        start(client, HUMAN)
        eventually(lambda: llm.inputs and summarizer.inputs)
    age(db, 31, MESSAGE)
    age(db, 31, HUMAN)
    # Pesan lama tidak dikirim lagi ke Gemini saat server menyala.
    with make_client() as client:
        assert count(db, "conversations") == 0
        assert client.get("/healthz").status_code == 200
    assert len(llm.inputs) == len(summarizer.inputs) == 1


def test_approved_answer_outlives_its_conversation(
    make_client: MakeClient, db: Store, llm: FakeLlm
) -> None:
    add_admin(db)
    llm.output = NOT_FOUND
    with make_client() as client:
        assert login(client).status_code == 200
        ask(client, MESSAGE)
        (item,) = questions(client)
        publish(client, f"{QUESTIONS}/{item['id']}")
    age(db, 31, MESSAGE)

    with make_client() as client:
        eventually(lambda: count(db, "conversations") == 0)
        assert login(client).status_code == 200
        (kept,) = questions(client, "approved")
        assert kept == item | {
            "status": "approved",
            "handoff_id": None,
            "reason": None,
            "question": kept["question"],
            "approved_answer": ANSWER,
            "is_active": True,
            "approved_at": kept["approved_at"],
        }
        llm.output = LlmOutput(
            intent="general_question",
            answer_status="answered",
            answer=ANSWER,
            source_ids=["S1"],
        )
        reply = ask(client, "Toko fisik Lemari Senja di mana?")
        assert reply["body"] == ANSWER


def test_approval_in_progress_is_not_lost(
    admin: TestClient, db: Store, llm: FakeLlm, engine: AsyncEngine
) -> None:
    llm.output = NOT_FOUND
    ask(admin, MESSAGE)
    (item,) = questions(admin)
    assert draft(admin, f"{QUESTIONS}/{item['id']}").status_code == 200
    age(db, 31, MESSAGE)

    deletion = Thread(target=delete, args=(engine,))
    with db.engine.begin() as approval:
        # Urutannya sama dengan answers.approve().
        approval.execute(text("SELECT 1 FROM failed_questions FOR UPDATE"))
        approval.execute(
            text(
                "UPDATE knowledge_answers SET is_active = true, approved_at = now(),"
                " approved_answer = draft_answer, draft_answer = NULL"
            )
        )
        approval.execute(text("UPDATE failed_questions SET status = 'approved'"))
        deletion.start()
        eventually(
            lambda: db.run(
                "SELECT 1 FROM pg_stat_activity WHERE wait_event_type = 'Lock'"
                " AND datname = current_database()"
            )
        )
    deletion.join(5)
    assert not deletion.is_alive()
    assert count(db, "conversations") == 0
    assert db.run("SELECT status, handoff_id FROM failed_questions") == [
        ("approved", None)
    ]
    assert count(db, "knowledge_answers") == 1


def test_conversation_in_use_is_skipped(
    client: TestClient, db: Store, engine: AsyncEngine
) -> None:
    for body in (HUMAN, HUMAN + "!"):
        wait_messages(client, start(client, body).json()["token"], 2)
        age(db, 31, body)
    with db.engine.begin() as sending:
        sending.execute(
            text(
                "SELECT 1 FROM conversations WHERE id = (SELECT conversation_id"
                " FROM messages WHERE body = :body) FOR UPDATE"
            ),
            {"body": HUMAN},
        )
        assert delete(engine) == 1
    assert db.run("SELECT body FROM messages WHERE sender = 'customer'") == [(HUMAN,)]


def test_deletion_continues_after_an_error(
    make_client: MakeClient, db: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    async def flaky(engine: AsyncEngine, days: int) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OperationalError("DELETE", None, Exception("putus"))
        return await delete_expired(engine, days)

    monkeypatch.setattr(retention, "delete_expired", flaky)
    monkeypatch.setattr(retention, "INTERVAL_SECONDS", 0.05)
    with make_client() as client:
        wait_messages(client, start(client, HUMAN).json()["token"], 2)
        age(db, 31, HUMAN)
        eventually(lambda: count(db, "conversations") == 0)
    assert calls > 1
