import time
from typing import Any
from uuid import uuid4

import pytest
from encoders import FakeEncoder
from fastapi.testclient import TestClient
from httpx2 import Response

from sahut.embedding import Vectors

from .conftest import (
    ADMIN_ORIGIN,
    API,
    EMAIL,
    FakeLlm,
    MakeClient,
    Store,
    add_admin,
    eventually,
    login,
    start,
    upload,
    upload_and_wait,
    wait_messages,
)

ORIGIN = {"Origin": ADMIN_ORIGIN}


def test_login_session_and_logout(client: TestClient, db: Store) -> None:
    add_admin(db)
    assert client.get(f"{API}/admin/me").status_code == 401
    response = login(client, email=" RAKA@contoh.id")
    assert response.status_code == 200 and response.json()["email"] == EMAIL
    cookie = response.headers["set-cookie"]
    for part in ("HttpOnly", "Secure", "SameSite=strict", "Max-Age=43200", "Path=/"):
        assert part in cookie
    token = client.cookies["sahut_session"]
    assert token not in str(db.run("SELECT * FROM admin_sessions"))
    assert client.get(f"{API}/admin/me").json()["email"] == EMAIL
    assert client.post(f"{API}/admin/logout", headers=ORIGIN).status_code == 204
    client.cookies.set("sahut_session", token)
    assert client.get(f"{API}/admin/me").status_code == 401


def test_wrong_credentials_look_the_same(client: TestClient, db: Store) -> None:
    add_admin(db)
    wrong = login(client, password="salah-sekali")
    unknown = login(client, email="lain@contoh.id")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_attempts_are_limited(client: TestClient, db: Store) -> None:
    add_admin(db)
    assert login(client).status_code == 200  # Yang berhasil tidak dihitung.
    for _ in range(5):
        assert login(client, password="salah").status_code == 401
    blocked = login(client)
    assert blocked.status_code == 429
    assert 0 < blocked.json()["error"]["retry_after"] <= 900


def test_expired_session(admin: TestClient, db: Store) -> None:
    db.run("UPDATE admin_sessions SET expires_at = now() - interval '1 second'")
    assert admin.get(f"{API}/admin/me").status_code == 401
    assert login(admin).status_code == 200
    assert db.run("SELECT count(*) FROM admin_sessions") == [(1,)]


def test_admin_endpoints_need_session_and_origin(client: TestClient, db: Store) -> None:
    assert client.get(f"{API}/admin/documents").status_code == 401
    assert upload(client).status_code == 401
    add_admin(db)
    login(client)
    response = client.post(
        f"{API}/admin/logout", headers={"Origin": "https://toko.contoh"}
    )
    assert response.status_code == 403
    assert client.get(f"{API}/admin/me").status_code == 200


def test_upload_becomes_active(admin: TestClient, db: Store) -> None:
    response = upload(admin)
    assert response.status_code == 202
    assert response.json()["status"] == "processing"
    assert response.json()["title"] == "FAQ Toko"
    eventually(lambda: db.run("SELECT 1 FROM knowledge_chunks WHERE is_active"))
    item = admin.get(f"{API}/admin/documents").json()["items"][0]
    assert item["status"] == "active" and item["is_active"] is True


CSV = "nama,harga,bahan,warna,ukuran,stok\nKaos Contoh,Rp99.000,Katun,Hitam,S,3\n"


@pytest.mark.parametrize(
    ("raw", "name", "kind", "status", "code", "message"),
    [
        (b"# A\n\n## B\nC", "faq.pdf", "faq", 422, "invalid_document", ".md"),
        (b"tanpa judul", "faq.md", "faq", 422, "invalid_document", "#"),
        (b"# A\n\n## B\n\xff", "faq.md", "faq", 422, "invalid_document", "Baris 4"),
        (b"x" * (2 * 1024 * 1024 + 1), "a.md", "faq", 413, "file_too_large", "2 MB"),
        (b"nama,harga\nA,1", "k.csv", "catalog", 422, "invalid_document", "bahan"),
        (
            (CSV + "Rok,Rp1,,Hitam,S,1\n").encode(),
            "k.csv",
            "catalog",
            422,
            "invalid_document",
            "Baris 3",
        ),
        (b"# A\n\n## B\nC", "a.md", "lainnya", 422, "validation_error", "type"),
    ],
)
def test_bad_upload(
    admin: TestClient,
    db: Store,
    raw: bytes,
    name: str,
    kind: str,
    status: int,
    code: str,
    message: str,
) -> None:
    response = upload(admin, raw, name, kind)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert message in response.json()["error"]["message"]
    assert db.run("SELECT count(*) FROM documents") == [(0,)]


def test_catalog_and_fictional_statement(admin: TestClient, db: Store) -> None:
    refused = upload(admin, CSV.encode(), "k.csv", "catalog", fictional="false")
    assert refused.status_code == 422 and "fiktif" in refused.text
    assert db.run("SELECT count(*) FROM documents") == [(0,)]
    assert upload(admin, CSV.encode(), "k.csv", "catalog").status_code == 202
    eventually(lambda: db.run("SELECT 1 FROM knowledge_chunks WHERE is_active"))


def test_failed_document_shows_reason(
    admin: TestClient, db: Store, encoder: FakeEncoder
) -> None:
    encoder.error = RuntimeError("rincian internal")
    assert upload(admin).status_code == 202
    eventually(
        lambda: db.run("SELECT 1 FROM document_versions WHERE status = 'failed'")
    )
    item = admin.get(f"{API}/admin/documents").json()["items"][0]
    assert item["error_message"] == "Dokumen gagal diproses. Coba unggah lagi."
    assert item["is_active"] is False


def test_processing_resumes_after_restart(make_client: MakeClient, db: Store) -> None:
    add_admin(db)
    with make_client() as client:
        login(client)
        upload_and_wait(client, db)
    # Keadaan yang tersisa jika server mati di tengah pemrosesan.
    db.run("DELETE FROM knowledge_chunks")
    db.run("UPDATE documents SET is_active = false")
    db.run("UPDATE document_versions SET status = 'processing'")
    with make_client():
        eventually(lambda: db.run("SELECT 1 FROM knowledge_chunks WHERE is_active"))
    assert db.run("SELECT count(*) FROM knowledge_chunks") == [(2,)]


def test_empty_store_starts_with_demo_documents(
    make_client: MakeClient, db: Store
) -> None:
    add_admin(db)
    active = "SELECT count(*) FROM document_versions WHERE status = 'active'"
    with make_client(demo_documents=True) as client:
        eventually(lambda: db.run(active) == [(3,)])
        login(client)
        items = client.get(f"{API}/admin/documents").json()["items"]
        assert {i["filename"]: i["type"] for i in items} == {
            "faq.md": "faq",
            "katalog.csv": "catalog",
            "kebijakan.md": "policy",
        }
        token = start(client, "Kemeja Linen Sore").json()["token"]
        assert wait_messages(client, token, 2)[-1]["sources"]
        for item in items:
            url = f"{API}/admin/documents/{item['id']}/deactivate"
            assert client.post(url, headers={"Origin": ADMIN_ORIGIN}).status_code == 200
    # Dokumen yang sengaja dinonaktifkan admin tidak kembali.
    with make_client(demo_documents=True):
        assert db.run("SELECT count(*) FROM documents WHERE is_active") == [(0,)]
        assert db.run("SELECT count(*) FROM documents") == [(3,)]


def test_document_pages(admin: TestClient) -> None:
    ids = [upload(admin).json()["id"] for _ in range(5)][::-1]
    seen: list[str] = []
    params: dict[str, str | int] = {"limit": 2}
    while True:
        page = admin.get(f"{API}/admin/documents", params=params).json()
        seen += [item["id"] for item in page["items"]]
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    assert seen == ids
    assert admin.get(f"{API}/admin/documents?limit=51").status_code == 422


DOCUMENTS = f"{API}/admin/documents"
REPLACEMENT = b"# FAQ Baru\n\n## Bisa COD?\nSekarang menerima COD.\n"
CHUNKS = (
    "SELECT v.version_no, v.status, c.is_active FROM knowledge_chunks c "
    "JOIN document_versions v ON c.document_version_id = v.id ORDER BY v.version_no"
)


@pytest.fixture
def document(admin: TestClient, db: Store) -> str:
    upload_and_wait(admin, db)
    (item,) = admin.get(DOCUMENTS).json()["items"]
    return f"{DOCUMENTS}/{item['id']}"


def replace(
    client: TestClient,
    document: str,
    raw: bytes = REPLACEMENT,
    name: str = "baru.md",
    fictional: str | None = "true",
    origin: str = ADMIN_ORIGIN,
) -> Response:
    return client.post(
        f"{document}/versions",
        files={"file": (name, raw)},
        data={"is_fictional": fictional} if fictional is not None else {},
        headers={"Origin": origin},
    )


def wait_version(admin: TestClient, status: str) -> dict[str, Any]:
    def finished() -> dict[str, Any]:
        (item,) = admin.get(DOCUMENTS).json()["items"]
        return dict(item) if item["status"] == status else {}

    return eventually(finished)


@pytest.fixture
def slow_encoder(encoder: FakeEncoder, monkeypatch: pytest.MonkeyPatch) -> None:
    encode = encoder.encode

    def slow(texts: list[str], *, query: bool) -> Vectors:
        time.sleep(0.2)
        return encode(texts, query=query)

    monkeypatch.setattr(encoder, "encode", slow)


def test_replacement_switches_active_version(
    admin: TestClient, document: str, db: Store, slow_encoder: None
) -> None:
    response = replace(admin, document)
    assert response.status_code == 202
    pending = response.json()
    assert pending["version_no"] == 2 and pending["status"] == "processing"
    assert pending["active_version_no"] == 1 and pending["is_active"] is True
    assert db.run(CHUNKS) == [(1, "active", True)] * 2
    item = wait_version(admin, "active")
    assert item["title"] == "FAQ Baru" and item["active_version_no"] == 2
    assert db.run(CHUNKS) == [(1, "replaced", False)] * 2 + [(2, "active", True)]


def test_failed_replacement_preserves_active_version(
    admin: TestClient, document: str, db: Store, encoder: FakeEncoder
) -> None:
    encoder.error = RuntimeError("rahasia")
    assert replace(admin, document).status_code == 202
    failed = wait_version(admin, "failed")
    assert failed["version_no"] == 2 and failed["error_message"]
    assert failed["is_active"] is True and failed["active_version_no"] == 1
    assert db.run(CHUNKS) == [(1, "active", True)] * 2
    encoder.error = None
    assert replace(admin, document).json()["version_no"] == 3
    assert wait_version(admin, "active")["active_version_no"] == 3


@pytest.mark.parametrize(
    ("raw", "name", "fictional"),
    [
        (b"tanpa judul", "baru.md", "true"),
        (CSV.encode(), "k.csv", "true"),
        (REPLACEMENT, "baru.md", None),
        (REPLACEMENT, "baru.md", "false"),
    ],
)
def test_invalid_replacement_creates_no_version(
    admin: TestClient,
    document: str,
    db: Store,
    raw: bytes,
    name: str,
    fictional: str | None,
) -> None:
    assert replace(admin, document, raw, name, fictional).status_code == 422
    assert db.run("SELECT version_no FROM document_versions") == [(1,)]


def test_processing_blocks_document_changes(
    admin: TestClient, document: str, slow_encoder: None
) -> None:
    assert replace(admin, document).status_code == 202
    for response in (
        replace(admin, document),
        admin.post(f"{document}/deactivate", headers=ORIGIN),
    ):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "invalid_state"
    wait_version(admin, "active")


def test_deactivated_document_is_unused_until_replaced(
    admin: TestClient, document: str, db: Store, llm: FakeLlm
) -> None:
    path = f"{document}/deactivate"
    item = admin.post(path, headers=ORIGIN).json()
    assert item["is_active"] is False and item["active_version_no"] is None
    assert db.run("SELECT 1 FROM knowledge_chunks WHERE is_active") == []
    wait_messages(admin, start(admin).json()["token"], 2)
    assert "Tidak menerima COD." not in llm.inputs[-1]
    again = admin.post(path, headers=ORIGIN)
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_state"
    assert replace(admin, document).status_code == 202
    active = wait_version(admin, "active")
    assert active["is_active"] is True and active["active_version_no"] == 2
    wait_messages(admin, start(admin).json()["token"], 2)
    assert "Sekarang menerima COD." in llm.inputs[-1]


@pytest.mark.parametrize(
    ("origin", "expected"),
    [(ADMIN_ORIGIN, 401), ("https://toko.contoh", 403), (ADMIN_ORIGIN, 404)],
)
def test_document_changes_require_session_origin_and_existing_id(
    client: TestClient, db: Store, origin: str, expected: int
) -> None:
    path = f"{DOCUMENTS}/{uuid4()}"
    if expected != 401:
        add_admin(db)
        assert login(client).status_code == 200
    assert replace(client, path, origin=origin).status_code == expected
    assert (
        client.post(f"{path}/deactivate", headers={"Origin": origin}).status_code
        == expected
    )
