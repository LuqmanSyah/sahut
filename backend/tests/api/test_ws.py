from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from .conftest import (
    ADMIN_ORIGIN,
    API,
    ORIGIN,
    FakeLlm,
    Store,
    send,
    start,
    upload,
    upload_and_wait,
    wait_messages,
)

HUMAN = "Mau ngomong sama admin dong"


def connect(client: TestClient, path: str, origin: str) -> WebSocketTestSession:
    return client.websocket_connect(
        f"wss://testserver{path}", headers={"Origin": origin}
    )


def collect(socket: WebSocketTestSession, count: int) -> list[dict[str, Any]]:
    return [socket.receive_json() for _ in range(count)]


def close_code(socket: WebSocketTestSession) -> int:
    with pytest.raises(WebSocketDisconnect) as error:
        while True:
            socket.receive_json()
    return error.value.code


def test_answer_events(admin: TestClient, db: Store) -> None:
    upload_and_wait(admin, db)
    first = start(admin).json()
    wait_messages(admin, first["token"], 2)
    with connect(admin, "/ws/widget", ORIGIN) as socket:
        socket.send_json({"type": "auth", "token": first["token"]})
        ready = socket.receive_json()
        assert ready["type"] == "auth.ok"
        assert ready["data"] == {"status": "ai_active", "last_seq": 2}
        send(admin, first["token"], "Beneran?")
        events = collect(socket, 4)
    assert [e["type"] for e in events] == [
        "message.created",
        "ai.typing",
        "ai.typing",
        "message.created",
    ]
    assert [e["data"]["is_typing"] for e in events[1:3]] == [True, False]
    assert events[3]["data"]["sources"] == ["FAQ Toko, Bisa COD?"]
    assert {e["conversation_id"] for e in events} == {first["conversation_id"]}


def test_handoff_events(admin: TestClient, db: Store, llm: FakeLlm) -> None:
    upload_and_wait(admin, db)
    with connect(admin, "/ws/admin", ADMIN_ORIGIN) as board:
        first = start(admin).json()
        wait_messages(admin, first["token"], 2)
        assert [e["data"]["sender"] for e in collect(board, 2)] == ["customer", "ai"]
        with connect(admin, "/ws/widget", ORIGIN) as socket:
            socket.send_json({"type": "auth", "token": first["token"]})
            socket.receive_json()
            send(admin, first["token"], HUMAN)
            widget = collect(socket, 5)
        events = collect(board, 5)
        send(admin, first["token"], "Halo?")
        assert board.receive_json()["data"]["body"] == "Halo?"
    assert [e["type"] for e in widget] == [
        "message.created",
        "ai.typing",
        "ai.typing",
        "message.created",
        "conversation.status_changed",
    ]
    status = widget[-1]["data"]
    assert status["status"] == "waiting_admin"
    assert status["business_hours"]["label"] == "Senin–Sabtu, pukul 09.00–17.00 WIB"
    assert isinstance(status["business_hours"]["is_open"], bool)
    assert [e["type"] for e in events] == [
        "message.created",
        "message.created",
        "conversation.status_changed",
        "handoff.created",
        "handoff.summary_updated",
    ]
    assert events[-1]["data"] == {
        "handoff_id": events[3]["data"]["handoff_id"],
        "summary": "Pelanggan minta dihubungkan ke admin.",
        "summary_status": "ready",
    }
    data = events[3]["data"]
    assert data["reason"] == "human_request" and data["summary_status"] == "pending"
    assert [(data["handoff_id"],)] == [
        (str(row[0]),) for row in db.run("SELECT id FROM handoffs")
    ]
    assert len(llm.inputs) == 1


def test_reopened_conversation_event(client: TestClient, db: Store) -> None:
    token = start(client, HUMAN).json()["token"]
    wait_messages(client, token, 2)
    db.run("UPDATE handoffs SET resolved_at = now()")
    db.run("UPDATE conversations SET status = 'resolved'")
    with connect(client, "/ws/widget", ORIGIN) as socket:
        socket.send_json({"type": "auth", "token": token})
        assert socket.receive_json()["data"]["status"] == "resolved"
        send(client, token, "Bisa COD?")
        assert collect(socket, 2)[1]["data"] == {"status": "ai_active"}


def test_widget_receives_only_its_conversation(client: TestClient) -> None:
    mine, other = (start(client, HUMAN).json() for _ in range(2))
    for data in (mine, other):
        wait_messages(client, data["token"], 2)
    with connect(client, "/ws/widget", ORIGIN) as socket:
        socket.send_json({"type": "auth", "token": mine["token"]})
        socket.receive_json()
        send(client, other["token"], "Rahasia percakapan lain")
        send(client, mine["token"], "Milik saya")
        assert socket.receive_json()["data"]["body"] == "Milik saya"


@pytest.mark.parametrize(
    "message",
    ['{"type": "auth", "token": "salah"}', "bukan json", "[]", '{"type": "auth"}'],
)
def test_widget_auth_is_required(client: TestClient, message: str) -> None:
    with connect(client, "/ws/widget", ORIGIN) as socket:
        socket.send_text(message)
        assert close_code(socket) == 4401


def test_widget_auth_timeout(client: TestClient) -> None:
    client.app.state.services.socket_auth_seconds = 0.05  # type: ignore[attr-defined]
    with connect(client, "/ws/widget", ORIGIN) as socket:
        assert close_code(socket) == 4401


def test_socket_origin_and_session(admin: TestClient) -> None:
    for path in ("/ws/widget", "/ws/admin"):
        with pytest.raises(WebSocketDisconnect):
            with connect(admin, path, "https://jahat.contoh"):
                pass
    admin.cookies.clear()
    with pytest.raises(WebSocketDisconnect):
        with connect(admin, "/ws/admin", ADMIN_ORIGIN):
            pass


def test_document_event_then_logout_closes_socket(admin: TestClient) -> None:
    with connect(admin, "/ws/admin", ADMIN_ORIGIN) as socket:
        socket.send_text("diabaikan")
        document = upload(admin).json()
        event = socket.receive_json()
        assert event["type"] == "document.status_changed"
        assert event["data"]["id"] == document["id"]
        assert event["data"]["status"] == "active"
        admin.post(f"{API}/admin/logout", headers={"Origin": ADMIN_ORIGIN})
        assert close_code(socket) == 1008


def test_admin_socket_ends_with_session(admin: TestClient, db: Store) -> None:
    db.run("UPDATE admin_sessions SET expires_at = now() + interval '1 second'")
    with connect(admin, "/ws/admin", ADMIN_ORIGIN) as socket:
        assert close_code(socket) == 1008
