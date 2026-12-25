import logging
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from encoders import FakeEncoder
from fastapi.testclient import TestClient
from httpx2 import Response

from sahut.embedding import Vectors
from sahut.models import AnswerStatus, LlmOutput

from .conftest import (
    ADMIN_ORIGIN,
    API,
    ORIGIN,
    FakeLlm,
    Store,
    add_admin,
    login,
    start,
    upload_and_wait,
    wait_messages,
)
from .test_handoffs import HUMAN, assert_error, items
from .test_ws import collect, connect

QUESTIONS = f"{API}/admin/failed-questions"
HEADERS = {"Origin": ADMIN_ORIGIN}
MESSAGE = "Ada toko fisiknya nggak?"
QUESTION = "Apakah ada toko fisik Lemari Senja?"
ANSWER = "Kami hanya melayani pembelian daring."
UPDATE = "Toko fisik ada di Jalan Senja."
ACTIVE = "SELECT content FROM knowledge_chunks WHERE is_active"


def ask(admin: TestClient, message: str) -> dict[str, Any]:
    token = start(admin, message).json()["token"]
    return wait_messages(admin, token, 2)[-1]


def questions(admin: TestClient, status: str = "new") -> list[dict[str, Any]]:
    return list(admin.get(QUESTIONS, params={"status": status}).json()["items"])


@pytest.fixture
def url(db: Store) -> str:
    uid = uuid4()
    db.run(
        "INSERT INTO failed_questions (id, question, status) VALUES (:id, :body, 'new')",
        id=uid,
        body=MESSAGE,
    )
    return f"{QUESTIONS}/{uid}"


def draft(
    admin: TestClient, url: str, answer: str = ANSWER, question: str = QUESTION
) -> Response:
    return admin.put(
        f"{url}/draft", headers=HEADERS, json={"question": question, "answer": answer}
    )


def action(admin: TestClient, url: str, name: str, answer: str = ANSWER) -> Response:
    """Untuk "approve", `answer` adalah draf yang dilihat admin."""
    return admin.post(
        f"{url}/{name}", headers=HEADERS, json={"question": QUESTION, "answer": answer}
    )


def publish(admin: TestClient, url: str, answer: str = ANSWER) -> None:
    assert draft(admin, url, answer).status_code == 200
    assert action(admin, url, "approve", answer).json()["status"] == "approved"


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("not_found", "not_found"),
        ("conflicting", "conflicting_sources"),
        ("answered", "unverified_answer"),
    ],
)
def test_unanswered_question_links_to_handoff(
    admin: TestClient, db: Store, llm: FakeLlm, status: AnswerStatus, reason: str
) -> None:
    upload_and_wait(admin, db)
    llm.output = LlmOutput(
        intent="general_question",
        answer_status=status,
        answer="COD dikenai biaya Rp987.000.",
        source_ids=["S1"],
    )
    ask(admin, "Bisa COD?")
    (item,) = questions(admin)
    (case,) = items(admin)
    assert item["status"] == "new"
    assert item["customer_message"] == "Bisa COD?"
    assert item["handoff_id"] == case["id"]
    assert item["reason"] == reason


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        (HUMAN, "human_request"),
        ("Barang saya ternyata pecah", "complaint"),
        ("Paket saya sampai mana ya", "order_specific"),
        ("Bisa COD?", "complaint"),
        ("Bisa COD?", "ai_unavailable"),
    ],
)
def test_other_handoffs_do_not_create_questions(
    admin: TestClient, db: Store, llm: FakeLlm, message: str, reason: str
) -> None:
    upload_and_wait(admin, db)
    if reason == "ai_unavailable":
        llm.fail()
    elif message == "Bisa COD?":
        llm.output = LlmOutput(
            intent="complaint", answer_status="not_found", answer=None, source_ids=[]
        )
    ask(admin, message)
    (case,) = items(admin)
    assert case["reason"] == reason
    assert db.run("SELECT 1 FROM failed_questions") == []


def test_only_approved_answers_reach_customers(
    admin: TestClient, db: Store, llm: FakeLlm
) -> None:
    llm.output = LlmOutput(
        intent="general_question", answer_status="not_found", answer=None, source_ids=[]
    )
    ask(admin, MESSAGE)
    (item,) = questions(admin)
    path = f"{QUESTIONS}/{item['id']}"
    saved = draft(admin, path).json()
    assert saved["question"] == QUESTION
    assert saved["customer_message"] == MESSAGE
    ask(admin, "Ada toko fisik?")
    assert "Ada toko fisik?" in llm.inputs[-1]
    assert ANSWER not in llm.inputs[-1]
    assert db.run("SELECT 1 FROM knowledge_chunks") == []

    assert action(admin, path, "approve").status_code == 200
    llm.output = LlmOutput(
        intent="general_question",
        answer_status="answered",
        answer=ANSWER,
        source_ids=["S1"],
    )
    message = ask(admin, "Lemari Senja ada toko fisik?")
    assert ANSWER in llm.inputs[-1]
    assert message["sender"] == "ai" and message["body"] == ANSWER
    assert message["sources"] == ["Jawaban admin"]


def test_save_and_revise_draft(admin: TestClient, url: str) -> None:
    assert draft(admin, url).json()["status"] == "draft"
    revised = draft(admin, url, UPDATE).json()
    assert revised["status"] == "draft" and revised["draft_answer"] == UPDATE


@pytest.mark.parametrize("status", ["new", "draft"])
def test_ignore_and_restore(admin: TestClient, url: str, status: str) -> None:
    if status == "draft":
        draft(admin, url)
    assert action(admin, url, "ignore").json()["status"] == "ignored"
    restored = action(admin, url, "restore").json()
    assert restored["status"] == status
    assert restored["draft_answer"] == (ANSWER if status == "draft" else None)


def test_ignored_draft_cannot_be_edited(admin: TestClient, url: str) -> None:
    draft(admin, url)
    action(admin, url, "ignore")
    assert_error(draft(admin, url, UPDATE), 409, "invalid_state")


@pytest.mark.parametrize("error", [None, RuntimeError("rahasia")])
def test_ignored_draft_cannot_be_approved(
    admin: TestClient, url: str, encoder: FakeEncoder, error: Exception | None
) -> None:
    draft(admin, url)
    assert action(admin, url, "ignore").status_code == 200
    encoder.error = error
    assert_error(action(admin, url, "approve"), 409, "invalid_state")


@pytest.mark.parametrize("name", ["approve", "restore", "deactivate"])
def test_invalid_actions_on_new_question(
    admin: TestClient, url: str, name: str
) -> None:
    assert_error(action(admin, url, name), 409, "invalid_state")


def test_cannot_deactivate_draft(admin: TestClient, url: str) -> None:
    draft(admin, url)
    assert_error(action(admin, url, "deactivate"), 409, "invalid_state")


def test_cannot_ignore_approved_answer(admin: TestClient, url: str) -> None:
    publish(admin, url)
    assert_error(action(admin, url, "ignore"), 409, "invalid_state")


def test_update_requires_fresh_approval(
    admin: TestClient, url: str, db: Store, llm: FakeLlm
) -> None:
    publish(admin, url)
    edited = draft(admin, url, UPDATE).json()
    assert edited["status"] == "approved"
    assert edited["approved_answer"] == ANSWER and edited["draft_answer"] == UPDATE
    ask(admin, QUESTION)
    assert ANSWER in llm.inputs[-1] and UPDATE not in llm.inputs[-1]

    assert action(admin, url, "approve", UPDATE).status_code == 200
    ((current,),) = db.run(ACTIVE)
    ((old,),) = db.run("SELECT content FROM knowledge_chunks WHERE NOT is_active")
    assert UPDATE in current and ANSWER not in current
    assert ANSWER in old


def test_only_the_question_is_embedded(
    admin: TestClient, url: str, encoder: FakeEncoder
) -> None:
    with patch.object(encoder, "encode", wraps=encoder.encode) as encode:
        publish(admin, url)
    encode.assert_called_once_with([QUESTION], query=False)


def test_deactivate_and_republish(admin: TestClient, url: str, db: Store) -> None:
    publish(admin, url)
    item = action(admin, url, "deactivate").json()
    assert item["status"] == "approved" and item["is_active"] is False
    assert db.run(ACTIVE) == []
    assert_error(action(admin, url, "deactivate"), 409, "invalid_state")
    publish(admin, url, UPDATE)
    ((content,),) = db.run(ACTIVE)
    assert UPDATE in content


def test_failed_approval_keeps_draft(
    admin: TestClient,
    url: str,
    db: Store,
    encoder: FakeEncoder,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    draft(admin, url)
    encoder.error = RuntimeError("rahasia")
    response = action(admin, url, "approve")
    assert_error(response, 500, "internal_error")
    assert "Drafnya tetap tersimpan" in response.json()["error"]["message"]
    item = admin.get(url).json()
    assert item["status"] == "draft" and item["draft_answer"] == ANSWER
    assert item["approved_at"] is None
    assert db.run("SELECT 1 FROM knowledge_chunks") == []
    assert "rahasia" not in caplog.text and ANSWER not in caplog.text
    encoder.error = None
    assert action(admin, url, "approve").json()["is_active"] is True


def test_failed_update_keeps_previous_answer(
    admin: TestClient, url: str, db: Store, encoder: FakeEncoder
) -> None:
    publish(admin, url)
    draft(admin, url, UPDATE)
    encoder.error = RuntimeError("rahasia")
    assert_error(action(admin, url, "approve", UPDATE), 500, "internal_error")
    ((content,),) = db.run(ACTIVE)
    assert ANSWER in content and UPDATE not in content
    assert admin.get(url).json()["draft_answer"] == UPDATE


def test_only_the_reviewed_draft_can_be_approved(
    admin: TestClient, url: str, db: Store, encoder: FakeEncoder
) -> None:
    draft(admin, url)
    # Admin lain mengganti drafnya setelah halaman ini dibuka.
    draft(admin, url, UPDATE)
    encoder.error = RuntimeError("tidak perlu di-embed")
    assert_error(action(admin, url, "approve"), 409, "invalid_state")
    encoder.error = None
    assert db.run(ACTIVE) == []
    assert action(admin, url, "approve", UPDATE).json()["approved_answer"] == UPDATE


def test_changed_draft_cannot_be_approved(
    admin: TestClient, url: str, db: Store, encoder: FakeEncoder
) -> None:
    draft(admin, url)
    encode = encoder.encode

    def edit(texts: list[str], *, query: bool) -> Vectors:
        db.run("UPDATE knowledge_answers SET draft_answer = :answer", answer=UPDATE)
        return encode(texts, query=query)

    with patch.object(encoder, "encode", edit):
        assert_error(action(admin, url, "approve"), 409, "invalid_state")
    assert db.run(ACTIVE) == []


@pytest.mark.parametrize("field", ["question", "answer"])
def test_invalid_draft_fields(admin: TestClient, url: str, field: str) -> None:
    for value in ("", "   ", "x" * 4001):
        assert draft(admin, url, **{field: value}).status_code == 422
    assert_error(draft(admin, url, **{field: "kata " * 401}), 422, "message_too_long")


def test_draft_masks_email(admin: TestClient, url: str) -> None:
    draft(admin, url, "Kontak toko@contoh.id")
    assert admin.get(url).json()["draft_answer"] == "Kontak [email disamarkan]"


def writes(client: TestClient, path: str, origin: str) -> list[Response]:
    headers = {"Origin": origin}
    body = {"question": QUESTION, "answer": ANSWER}
    return [
        client.put(f"{path}/draft", headers=headers, json=body),
        client.post(f"{path}/approve", headers=headers, json=body),
        *(
            client.post(f"{path}/{name}", headers=headers)
            for name in ("ignore", "restore", "deactivate")
        ),
    ]


def test_question_session_and_origin(client: TestClient, db: Store, url: str) -> None:
    for response in [
        client.get(QUESTIONS),
        client.get(url),
        *writes(client, url, ADMIN_ORIGIN),
    ]:
        assert_error(response, 401, "unauthorized")
    add_admin(db)
    assert login(client).status_code == 200
    for response in writes(client, url, ORIGIN):
        assert_error(response, 403, "origin_not_allowed")


def test_missing_question(admin: TestClient) -> None:
    path = f"{QUESTIONS}/{uuid4()}"
    for response in [admin.get(path), *writes(admin, path, ADMIN_ORIGIN)]:
        assert_error(response, 404, "not_found")


def test_invalid_question_page(admin: TestClient) -> None:
    for query in ("status=lainnya", "cursor=a"):
        assert_error(admin.get(f"{QUESTIONS}?{query}"), 422, "validation_error")


def test_question_tabs_and_pages(admin: TestClient, db: Store) -> None:
    statuses = ("new", "draft", "approved", "ignored")
    for status in statuses:
        db.run(
            "INSERT INTO failed_questions (id, question, status, created_at) "
            "SELECT gen_random_uuid(), :status || n::text, :status, now() + n * interval '1 hour' "
            "FROM generate_series(1, 3) AS n",
            status=status,
        )
    for status in statuses:
        params: dict[str, str | int] = {"status": status, "limit": 1}
        for n in (3, 2, 1):
            page = admin.get(QUESTIONS, params=params).json()
            (item,) = page["items"]
            assert (
                item["status"] == status and item["customer_message"] == f"{status}{n}"
            )
            cursor = page["next_cursor"]
            assert (cursor is None) == (n == 1)
            if cursor:
                params["cursor"] = cursor


def test_question_notification(admin: TestClient) -> None:
    with connect(admin, "/ws/admin", ADMIN_ORIGIN) as board:
        ask(admin, MESSAGE)
        events = collect(board, 5)
    (item,) = questions(admin)
    (event,) = [e for e in events if e["type"] == "failed_question.created"]
    assert event["data"] == {
        "failed_question_id": item["id"],
        "handoff_id": item["handoff_id"],
        "reason": "not_found",
    }


def test_no_question_notification_for_complaint(admin: TestClient) -> None:
    with connect(admin, "/ws/admin", ADMIN_ORIGIN) as board:
        ask(admin, "Barang saya ternyata pecah")
        events = collect(board, 5)
    assert events[-1]["type"] == "handoff.summary_updated"
    assert all(e["type"] != "failed_question.created" for e in events)


def test_retention_keeps_only_approved_questions(admin: TestClient, db: Store) -> None:
    paths = []
    for _ in range(4):
        ask(admin, MESSAGE)
        paths.append(f"{QUESTIONS}/{questions(admin)[0]['id']}")
    new, saved, ignored, approved = paths
    assert draft(admin, saved).json()["status"] == "draft"
    assert action(admin, ignored, "ignore").json()["status"] == "ignored"
    publish(admin, approved)
    db.run("DELETE FROM conversations")
    for path in (new, saved, ignored):
        assert admin.get(path).status_code == 404
    (item,) = questions(admin, "approved")
    assert item["id"] == approved.split("/")[-1]
    assert item["handoff_id"] is None and item["reason"] is None
    publish(admin, approved, UPDATE)
    assert admin.get(approved).json()["approved_answer"] == UPDATE
