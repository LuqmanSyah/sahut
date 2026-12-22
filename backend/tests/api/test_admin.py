import pytest
from encoders import FakeEncoder
from fastapi.testclient import TestClient

from .conftest import (
    ADMIN_ORIGIN,
    API,
    EMAIL,
    MakeClient,
    Store,
    add_admin,
    eventually,
    login,
    upload,
    upload_and_wait,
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
