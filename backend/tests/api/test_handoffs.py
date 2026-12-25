import json
import logging
import time
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from encoders import FakeEncoder
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from sahut.api import handoffs
from sahut.api.chat import read_messages
from sahut.api.schemas import MessageOut
from sahut.api.summaries import start_summary
from sahut.llm import LlmError

from .conftest import (
    ADMIN_ORIGIN,
    API,
    ORIGIN,
    FakeLlm,
    FakeSummarizer,
    MakeClient,
    Store,
    add_admin,
    eventually,
    login,
    read,
    send,
    start,
    upload_and_wait,
    wait_messages,
)
from .test_ws import collect, connect

QUEUE = f"{API}/admin/handoffs"
HEADERS = {"Origin": ADMIN_ORIGIN}
HUMAN = "Mau ngomong sama admin dong"
ANSWER = "Kami cek jahitannya."


def items(admin: TestClient, status: str = "open") -> list[dict[str, Any]]:
    return list(admin.get(QUEUE, params={"status": status}).json()["items"])


def handoff(admin: TestClient) -> tuple[str, str]:
    data = start(admin, HUMAN).json()
    wait_messages(admin, data["token"], 2)
    item = next(
        i for i in items(admin) if i["conversation_id"] == data["conversation_id"]
    )
    return data["token"], item["id"]


def detail(admin: TestClient, uid: str) -> dict[str, Any]:
    response = admin.get(f"{QUEUE}/{uid}")
    assert response.status_code == 200
    return dict(response.json())


def summary_result(admin: TestClient, uid: str) -> dict[str, Any]:
    eventually(lambda: detail(admin, uid)["summary_status"] != "pending")
    return detail(admin, uid)


def reply(
    admin: TestClient, uid: str, body: str = ANSWER, key: str | None = None
) -> Response:
    return admin.post(
        f"{QUEUE}/{uid}/messages",
        headers=HEADERS,
        json={"body": body, "client_message_id": key or str(uuid4())},
    )


def resolve(admin: TestClient, uid: str, seq: int) -> Response:
    return admin.post(f"{QUEUE}/{uid}/resolve", headers=HEADERS, json={"last_seq": seq})


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_session_and_origin(client: TestClient, db: Store) -> None:
    uid = str(uuid4())
    for response in (
        client.get(QUEUE),
        client.get(f"{QUEUE}/{uid}"),
        reply(client, uid),
        resolve(client, uid, 2),
    ):
        assert_error(response, 401, "unauthorized")
    add_admin(db)
    assert login(client).status_code == 200
    for path, payload in (
        ("messages", {"client_message_id": str(uuid4()), "body": ANSWER}),
        ("resolve", {"last_seq": 2}),
    ):
        response = client.post(
            f"{QUEUE}/{uid}/{path}", headers={"Origin": ORIGIN}, json=payload
        )
        assert_error(response, 403, "origin_not_allowed")


def test_missing_handoff_and_invalid_page(admin: TestClient) -> None:
    uid = str(uuid4())
    for response in (
        admin.get(f"{QUEUE}/{uid}"),
        reply(admin, uid),
        resolve(admin, uid, 2),
    ):
        assert_error(response, 404, "not_found")
    # Penanda dari daftar lain punya jumlah nilai yang berbeda.
    other = urlsafe_b64encode(b'["2025-01-01T00:00:00Z"]').decode()
    for query in ("limit=51", "cursor=a", f"cursor={uid}", f"cursor={other}"):
        for path in (QUEUE, f"{QUEUE}?status=resolved", f"{API}/admin/documents"):
            response = admin.get(f"{path}{'&' if '?' in path else '?'}{query}")
            assert_error(response, 422, "validation_error")


def pages(admin: TestClient, status: str, count: int) -> list[str]:
    params: dict[str, str | int] = {"status": status, "limit": 1}
    seen: list[str] = []
    for index in range(count):
        page = admin.get(QUEUE, params=params).json()
        (item,) = page["items"]
        seen.append(item["id"])
        cursor = page["next_cursor"]
        assert (cursor is None) == (index == count - 1)
        if cursor:
            params["cursor"] = cursor
    return seen


def test_queue_order_and_pages(admin: TestClient, db: Store) -> None:
    token, active = handoff(admin)
    _, late = handoff(admin)
    _, early = handoff(admin)
    _, answered = handoff(admin)
    for hour, uid in enumerate([active, answered, early, late], 1):
        db.run(
            "UPDATE handoffs SET created_at = :at WHERE id = :id",
            at=datetime(2025, 1, 1, hour * 2, tzinfo=UTC),
            id=uid,
        )
    for uid in (active, answered):
        assert reply(admin, uid).status_code == 201
    queue = items(admin)
    assert [i["id"] for i in queue[:2]] == [early, late]
    assert [i["needs_reply"] for i in queue] == [True, True, False, False]
    assert pages(admin, "open", 4) == [i["id"] for i in queue]

    for body in ("Masih ada?", "Ukuran M"):
        assert send(admin, token, body).status_code == 202
    # Pesan pertama pukul 07.00, di antara dua antrean pukul 06.00 dan 08.00.
    db.run(
        "UPDATE messages SET created_at = '2025-01-01 01:00+00'::timestamptz "
        "+ (seq - 1) * interval '2 hours' WHERE conversation_id = "
        "(SELECT conversation_id FROM handoffs WHERE id = :id)",
        id=active,
    )
    queue = items(admin)
    assert queue[1]["needs_reply"] is True
    assert [i["id"] for i in queue] == [early, active, late, answered]
    assert pages(admin, "open", 4) == [early, active, late, answered]

    for hour, (uid, seq) in enumerate([(late, 2), (active, 5), (answered, 3)], 1):
        assert resolve(admin, uid, seq).status_code == 200
        db.run(
            "UPDATE handoffs SET resolved_at = now() + :hours * interval '1 hour' WHERE id = :id",
            hours=hour,
            id=uid,
        )
    assert pages(admin, "open", 1) == [early]
    assert pages(admin, "resolved", 3) == [answered, active, late]


def test_next_page_keeps_waiting_items_after_a_reply(admin: TestClient) -> None:
    first, second, third = (handoff(admin)[1] for _ in range(3))
    params: dict[str, str | int] = {"limit": 1}
    page = admin.get(QUEUE, params=params).json()
    assert page["items"][0]["id"] == first
    # Balasan memindahkan percakapan pertama ke urutan terakhir.
    assert reply(admin, first).status_code == 201
    seen = []
    while page["next_cursor"]:
        page = admin.get(QUEUE, params=params | {"cursor": page["next_cursor"]}).json()
        seen.append(page["items"][0]["id"])
    assert seen == [second, third, first]


def test_detail_is_one_snapshot(admin: TestClient, db: Store) -> None:
    _, uid = handoff(admin)
    assert reply(admin, uid).status_code == 201

    async def interrupted(
        session: AsyncSession, conversation_id: UUID, after_seq: int
    ) -> tuple[str, list[MessageOut]]:
        # Pelanggan mengirim pesan tepat di antara dua kueri.
        db.run(
            "INSERT INTO messages (id, conversation_id, seq, sender, body) SELECT "
            "gen_random_uuid(), conversation_id, 4, 'customer', 'Halo?' FROM handoffs"
        )
        return await read_messages(session, conversation_id, after_seq)

    with patch.object(handoffs, "read_messages", interrupted):
        case = detail(admin, uid)
    assert case["needs_reply"] is False
    assert [m["seq"] for m in case["messages"]] == [1, 2, 3]
    case = detail(admin, uid)
    assert case["needs_reply"] is True and len(case["messages"]) == 4


def test_detail_and_summary_window(
    admin: TestClient, db: Store, summarizer: FakeSummarizer
) -> None:
    upload_and_wait(admin, db)
    summarizer.text = "Ingin COD. Ada kendala! Bisa dibantu? Segera."
    data = start(admin).json()
    token = data["token"]
    wait_messages(admin, token, 2)
    for count, body in enumerate(
        ("Bisa COD juga?", "Bisa COD lagi?", "Bisa COD sekarang?"), 2
    ):
        assert send(admin, token, body).status_code == 202
        wait_messages(admin, token, count * 2)
    assert send(admin, token, HUMAN).status_code == 202
    messages = wait_messages(admin, token, 10)
    uid = items(admin)[0]["id"]
    case = summary_result(admin, uid)
    assert case["id"] == uid and case["conversation_id"] == data["conversation_id"]
    assert case["created_at"].endswith("Z")
    assert case["status"] == "waiting_admin" and case["reason"] == "human_request"
    assert case["summary_status"] == "ready"
    assert case["summary"] == "Ingin COD. Ada kendala! Bisa dibantu?"
    assert case["messages"] == messages
    assert [m["seq"] for m in messages] == list(range(1, 11))
    assert [m["sender"] for m in messages] == ["customer", "ai"] * 4 + [
        "customer",
        "system",
    ]
    for m in messages:
        assert m["body"] and m["created_at"].endswith("Z")
        assert m["sources"] == (["FAQ Toko, Bisa COD?"] if m["sender"] == "ai" else [])
    assert json.loads(summarizer.inputs[0])["messages"] == [
        {"sender": m["sender"], "body": m["body"]} for m in messages[2:9]
    ]


def test_reply_validation_and_masking(admin: TestClient, db: Store) -> None:
    token, uid = handoff(admin)
    for body in ("", " \n ", "x" * 2001):
        assert reply(admin, uid, body).status_code == 422
    assert detail(admin, uid)["status"] == "waiting_admin"
    sent = reply(admin, uid, "Kontak toko@contoh.id atau 081234567890")
    masked = "Kontak [email disamarkan] atau [nomor telepon disamarkan]"
    assert sent.json()["message"]["body"] == masked
    assert db.run("SELECT body FROM messages WHERE sender = 'admin'") == [(masked,)]
    assert read(admin, token, 2).json()["messages"] == [sent.json()["message"]]
    assert reply(admin, uid, "x" * 2000).status_code == 201


def test_reply_and_resolve(
    admin: TestClient, db: Store, llm: FakeLlm, encoder: FakeEncoder
) -> None:
    upload_and_wait(admin, db)
    token, uid = handoff(admin)
    key = str(uuid4())
    assert db.run("SELECT first_reply_at FROM handoffs") == [(None,)]
    with patch.object(encoder, "encode", wraps=encoder.encode) as encode:
        first = reply(admin, uid, key=key)
        assert first.status_code == 201
        assert reply(admin, uid, key=key).json() == first.json()
        message = first.json()["message"]
        assert message["sender"] == "admin" and message["body"] == ANSWER
        assert detail(admin, uid)["messages"][-1] == message
        widget = read(admin, token, 2).json()
        assert widget["status"] == "admin_active" and widget["messages"] == [message]
        assert db.run("SELECT first_reply_at IS NOT NULL FROM handoffs") == [(True,)]
        assert db.run("SELECT admin_id FROM messages WHERE sender = 'admin'") == db.run(
            "SELECT id FROM admins"
        )
        assert send(admin, token, "Terima kasih").status_code == 202
        assert resolve(admin, uid, 4).json()["status"] == "resolved"
        assert reply(admin, uid, key=key).json() == first.json()
        for response in (reply(admin, uid), resolve(admin, uid, 4)):
            assert_error(response, 409, "invalid_state")
        encode.assert_not_called()
        assert not llm.inputs
    assert items(admin) == []
    assert [i["id"] for i in items(admin, "resolved")] == [uid]
    widget = read(admin, token).json()
    assert widget["status"] == "resolved" and len(widget["messages"]) == 4
    assert send(admin, token).status_code == 202
    assert wait_messages(admin, token, 6)[-1]["sender"] == "ai"
    assert read(admin, token).json()["status"] == "ai_active"
    assert len(llm.inputs) == 1 and ANSWER not in llm.inputs[0]


def test_stale_resolution_changes_nothing(admin: TestClient) -> None:
    token, uid = handoff(admin)
    assert send(admin, token, "Ada tambahan").status_code == 202
    before = summary_result(admin, uid)
    assert_error(resolve(admin, uid, 2), 409, "invalid_state")
    assert detail(admin, uid) == before
    assert items(admin)[0]["needs_reply"] is True
    assert read(admin, token).json()["status"] == "waiting_admin"
    assert resolve(admin, uid, 3).status_code == 200
    assert read(admin, token).json()["status"] == "resolved"


def test_second_handoff_has_separate_history(
    admin: TestClient, summarizer: FakeSummarizer
) -> None:
    token, old = handoff(admin)
    assert reply(admin, old).status_code == 201
    assert summary_result(admin, old)["customer_message"] == HUMAN
    assert resolve(admin, old, 3).status_code == 200
    complaint = "Baju saya sobek"
    assert send(admin, token, complaint).status_code == 202
    wait_messages(admin, token, 5)
    (current,) = items(admin)
    assert current["id"] != old and current["status"] == "waiting_admin"
    assert current["customer_message"] == complaint
    (previous,) = items(admin, "resolved")
    assert previous["id"] == old and previous["status"] == "resolved"
    assert previous["customer_message"] == HUMAN
    assert detail(admin, old)["status"] == "resolved"
    assert summary_result(admin, current["id"])["summary_status"] == "ready"
    assert [json.loads(data)["messages"] for data in summarizer.inputs] == [
        [{"sender": "customer", "body": body}] for body in (HUMAN, complaint)
    ]


def test_message_waiting_for_resolution_belongs_to_the_next_handoff(
    admin: TestClient, db: Store, summarizer: FakeSummarizer
) -> None:
    token, old = handoff(admin)
    summary_result(admin, old)
    complaint = "Baju saya sobek"
    with ThreadPoolExecutor(1) as pool, db.engine.begin() as connection:
        connection.execute(text("SELECT 1 FROM conversations FOR UPDATE"))
        waiting = pool.submit(send, admin, token, complaint)
        eventually(
            lambda: db.run(
                "SELECT 1 FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                "AND datname = current_database()"
            )
        )
        connection.execute(
            text("UPDATE handoffs SET resolved_at = :now"), {"now": datetime.now(UTC)}
        )
        connection.execute(text("UPDATE conversations SET status = 'resolved'"))
    assert waiting.result().status_code == 202
    wait_messages(admin, token, 4)
    assert detail(admin, old)["customer_message"] == HUMAN
    (current,) = items(admin)
    assert summary_result(admin, current["id"])["customer_message"] == complaint
    assert json.loads(summarizer.inputs[-1])["messages"] == [
        {"sender": "customer", "body": complaint}
    ]


def test_handoff_notifications(admin: TestClient, summarizer: FakeSummarizer) -> None:
    with connect(admin, "/ws/admin", ADMIN_ORIGIN) as board:
        token, uid = handoff(admin)
        event = collect(board, 5)[-1]
        assert event["type"] == "handoff.summary_updated"
        assert event["data"] == {
            "handoff_id": uid,
            "summary_status": "ready",
            "summary": summarizer.text,
        }
    with connect(admin, "/ws/widget", ORIGIN) as socket:
        socket.send_json({"type": "auth", "token": token})
        assert socket.receive_json()["type"] == "auth.ok"
        sent = reply(admin, uid)
        assert sent.status_code == 201
        assert resolve(admin, uid, 3).status_code == 200
        message, active, resolved = collect(socket, 3)
    assert message["type"] == "message.created" and message["data"]["sender"] == "admin"
    assert message["data"] == sent.json()["message"]
    for event, status in ((active, "admin_active"), (resolved, "resolved")):
        assert event["type"] == "conversation.status_changed"
        assert event["data"]["status"] == status


@pytest.mark.parametrize(
    "error", [LlmError("server_error", 2, raw=HUMAN), RuntimeError(HUMAN)]
)
def test_summary_fallback(
    admin: TestClient,
    summarizer: FakeSummarizer,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    caplog.set_level(logging.DEBUG)
    summarizer.error = error
    _, uid = handoff(admin)
    case = summary_result(admin, uid)
    assert case["summary_status"] == "fallback" and case["summary"] is None
    assert case["customer_message"] == HUMAN
    assert HUMAN not in caplog.text
    assert reply(admin, uid).status_code == 201


def test_unsaved_summary_is_retried_when_opened(
    admin: TestClient, summarizer: FakeSummarizer, caplog: pytest.LogCaptureFixture
) -> None:
    good, summarizer.text = summarizer.text, "Ditolak database\x00."
    _, uid = handoff(admin)
    eventually(lambda: f"ringkasan gagal handoff={uid}" in caplog.text)
    assert items(admin)[0]["summary_status"] == "pending"
    summarizer.text = good
    summarizer.delay = 0.1
    # Membuka percakapan berkali-kali tetap hanya memanggil LLM sekali lagi.
    assert summary_result(admin, uid)["summary"] == good
    assert len(summarizer.inputs) == 2


def test_pending_summary_allows_reply_and_resumes_after_restart(
    make_client: MakeClient, db: Store, summarizer: FakeSummarizer
) -> None:
    add_admin(db)
    summarizer.delay = 30
    with make_client() as client:
        assert login(client).status_code == 200
        token, uid = handoff(client)
        eventually(lambda: summarizer.inputs)
        case = detail(client, uid)
        assert case["summary_status"] == "pending"
        assert case["messages"] == read(client, token).json()["messages"]
        assert reply(client, uid).status_code == 201
        assert send(client, token, "Sudah dibantu").status_code == 202
        assert detail(client, uid)["summary_status"] == "pending"
    summarizer.delay = 0
    with make_client() as client:
        assert login(client).status_code == 200
        case = summary_result(client, uid)
        assert case["summary_status"] == "ready" and case["summary"] == summarizer.text
        # Pesan setelah admin membalas tidak ikut diringkas (FR-25).
        assert json.loads(summarizer.inputs[-1])["messages"] == [
            {"sender": "customer", "body": HUMAN}
        ]


def test_summary_refresh_groups_messages_after_a_pause(
    make_client: MakeClient, db: Store, summarizer: FakeSummarizer
) -> None:
    add_admin(db)
    with make_client(summary_refresh_seconds=0.6) as admin:
        login(admin)
        token, uid = handoff(admin)
        previous = summary_result(admin, uid)["summary"]
        summarizer.text = "Pelanggan mencari rok biru ukuran M."
        messages = ["Cari rok", "Warna biru", "Ukuran M"]
        for body in messages:
            assert send(admin, token, body).status_code == 202
            time.sleep(0.08)
        time.sleep(0.1)
        pending = detail(admin, uid)
        assert pending["summary_status"] == "pending" and pending["summary"] == previous
        assert len(summarizer.inputs) == 1
        refreshed = summary_result(admin, uid)
        assert (
            refreshed["summary_status"] == "ready"
            and refreshed["summary"] == summarizer.text
        )
        assert [m["body"] for m in json.loads(summarizer.inputs[-1])["messages"]] == [
            HUMAN,
            *messages,
        ]
        time.sleep(0.7)
        assert len(summarizer.inputs) == 2


def test_finished_summary_is_not_generated_again(
    admin: TestClient, summarizer: FakeSummarizer
) -> None:
    _, uid = handoff(admin)
    assert summary_result(admin, uid)["summary_status"] == "ready"
    services = admin.app.state.services  # type: ignore[attr-defined]
    # Halaman percakapan masih membaca "pending" tepat saat ringkasannya selesai.
    assert admin.portal is not None
    admin.portal.call(start_summary, services, UUID(uid))
    eventually(lambda: not services.summary_due)
    assert len(summarizer.inputs) == 1


def test_message_while_waiting_for_a_turn_is_summarized_once(
    admin: TestClient, summarizer: FakeSummarizer
) -> None:
    token, uid = handoff(admin)
    summary_result(admin, uid)
    lock = admin.app.state.services.summary_lock  # type: ignore[attr-defined]
    assert admin.portal is not None
    admin.portal.call(lock.acquire)  # Ringkasan percakapan lain sedang dibuat.
    assert send(admin, token, "Cari rok").status_code == 202
    time.sleep(0.2)
    assert send(admin, token, "Ukuran M").status_code == 202
    admin.portal.call(lock.release)
    assert summary_result(admin, uid)["summary_status"] == "ready"
    assert len(summarizer.inputs) == 2 and "Ukuran M" in summarizer.inputs[-1]


def test_message_during_first_summary_is_included(
    admin: TestClient, summarizer: FakeSummarizer
) -> None:
    summarizer.delay = 0.2
    token, uid = handoff(admin)
    eventually(lambda: summarizer.inputs)
    assert send(admin, token, "Cari rok").status_code == 202
    assert summary_result(admin, uid)["summary_status"] == "ready"
    assert "Cari rok" in summarizer.inputs[-1]


def test_messages_after_reply_leave_summary_unchanged(
    admin: TestClient, summarizer: FakeSummarizer, llm: FakeLlm
) -> None:
    token, uid = handoff(admin)
    previous = summary_result(admin, uid)["summary"]
    assert reply(admin, uid).status_code == 201
    assert send(admin, token, "Sudah dibantu").status_code == 202
    time.sleep(0.15)
    case = detail(admin, uid)
    assert case["summary_status"] == "ready" and case["summary"] == previous
    assert len(summarizer.inputs) == 1 and not llm.inputs


def test_reply_cancels_pending_refresh(
    make_client: MakeClient, db: Store, summarizer: FakeSummarizer
) -> None:
    add_admin(db)
    with make_client(summary_refresh_seconds=0.6) as admin:
        login(admin)
        token, uid = handoff(admin)
        previous = summary_result(admin, uid)["summary"]
        assert send(admin, token, "Cari rok").status_code == 202
        assert detail(admin, uid)["summary_status"] == "pending"
        assert reply(admin, uid).status_code == 201
        case = summary_result(admin, uid)
        assert case["summary_status"] == "ready" and case["summary"] == previous
        time.sleep(0.7)
        assert len(summarizer.inputs) == 1


def test_reply_preserves_summary_during_generation(
    admin: TestClient, summarizer: FakeSummarizer
) -> None:
    token, uid = handoff(admin)
    previous = summary_result(admin, uid)["summary"]
    summarizer.text = "Pelanggan mencari rok."
    summarizer.delay = 0.3
    assert send(admin, token, "Cari rok").status_code == 202
    eventually(lambda: len(summarizer.inputs) == 2)
    assert reply(admin, uid).status_code == 201
    assert summary_result(admin, uid)["summary"] == previous


def test_failed_refresh_uses_latest_message(
    admin: TestClient, summarizer: FakeSummarizer
) -> None:
    token, uid = handoff(admin)
    assert summary_result(admin, uid)["summary_status"] == "ready"
    summarizer.error = LlmError("server_error", 2)
    assert send(admin, token, "Cari rok").status_code == 202
    case = summary_result(admin, uid)
    assert case["summary_status"] == "fallback" and case["summary"] is None
    assert case["customer_message"] == "Cari rok"


def test_pending_refresh_resumes_on_startup(
    make_client: MakeClient, db: Store, summarizer: FakeSummarizer
) -> None:
    add_admin(db)
    with make_client(summary_refresh_seconds=30) as admin:
        login(admin)
        token, uid = handoff(admin)
        summary_result(admin, uid)
        assert send(admin, token, "Cari rok").status_code == 202
        assert detail(admin, uid)["summary_status"] == "pending"
    assert len(summarizer.inputs) == 1
    summarizer.text = "Pelanggan mencari rok."
    with make_client() as admin:
        eventually(
            lambda: db.run("SELECT 1 FROM handoffs WHERE summary_status = 'ready'")
        )
        assert "Cari rok" in summarizer.inputs[-1]
        login(admin)
        assert detail(admin, uid)["summary"] == summarizer.text
