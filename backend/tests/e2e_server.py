"""API asli dengan LLM dan embedding tiruan, untuk uji E2E di apps/dashboard.

Dashboard dan toko demo disajikan dari satu alamat, http://localhost:8200, memakai
hasil build terakhir. Databasenya dibuat ulang setiap kali server menyala.
"""

import json
import logging
import re
from pathlib import Path
from uuid import uuid4

import psycopg
import uvicorn
from argon2 import PasswordHasher
from encoders import FakeEncoder
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from psycopg import sql

from sahut.api.app import create_app
from sahut.config import Settings
from sahut.database import database_url, ensure_database, migrate
from sahut.llm import LlmError, LlmResult
from sahut.models import LlmOutput
from sahut.summary import SummaryOutput

PORT = 8200
ORIGIN = f"http://localhost:{PORT}"
DATABASE = "sahut_e2e_test"
EMAIL, PASSWORD = "raka@lemarisenja.test", "kata-sandi-fiktif"
APPS = Path(__file__).parents[2] / "apps"
# Topik pertanyaan yang dikenali LLM tiruan, beserta kata yang dicari di sumber.
TOPICS = {
    "cod": "cod",
    "kado": "kado",
    "toko fisik": "toko fisik",
    "offline": "toko fisik",
}


class TopicLlm:
    """Menjawab hanya jika topik pertanyaannya ada di sumber yang diberikan."""

    async def generate(self, data: str) -> LlmResult:
        payload = json.loads(data)
        question = payload["latest_message"].casefold()
        topic = next((v for k, v in TOPICS.items() if k in question), None)
        source = next(
            (
                source
                for source in payload["sources"]
                if topic and topic in source["content"].casefold()
            ),
            None,
        )
        output = LlmOutput(
            intent="general_question",
            answer_status="answered" if source else "not_found",
            answer=source["content"].splitlines()[-1] if source else None,
            source_ids=[source["id"]] if source else [],
        )
        return LlmResult(output, output.model_dump_json(), 1)


class QuotingSummarizer:
    """Mengutip pesan terakhir. Kata "tanpa ringkasan" membuatnya gagal."""

    async def generate(self, data: str) -> LlmResult[SummaryOutput]:
        message = json.loads(data)["messages"][-1]["body"]
        if "tanpa ringkasan" in message:
            raise LlmError("server_error", 2)
        summary = f"Pelanggan menulis: {re.sub(r'[.!?]', '', message)}."
        return LlmResult(SummaryOutput(summary=summary), "{}", 1)


def reset_database(settings: Settings) -> None:
    def connect(name: str) -> psycopg.Connection:
        params = database_url(settings, name).translate_connect_args(
            username="user", database="dbname"
        )
        return psycopg.connect(autocommit=True, **params)

    with connect("postgres") as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(DATABASE)
            )
        )
    ensure_database(settings, DATABASE)
    migrate(settings, DATABASE)
    with connect(DATABASE) as connection:
        connection.execute(
            "INSERT INTO admins (id, email, password_hash) VALUES (%s, %s, %s)",
            (uuid4(), EMAIL, PasswordHasher().hash(PASSWORD)),
        )


def add_pages(app: FastAPI) -> None:
    dashboard = APPS / "dashboard" / "build" / "client"
    store = APPS / "widget" / "dist"

    @app.get("/toko/", include_in_schema=False)
    def store_page() -> HTMLResponse:
        html = (store / "index.html").read_text("utf-8")
        return HTMLResponse(
            html.replace("http://localhost:8000", ORIGIN).replace(
                '"/widget.js"', '"widget.js"'
            )
        )

    @app.get("/toko/{path:path}", include_in_schema=False)
    def store_file(path: str) -> FileResponse:
        return FileResponse(inside(store, path) or store / "index.html")

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard_page(path: str) -> FileResponse:
        return FileResponse(inside(dashboard, path) or dashboard / "index.html")


def inside(folder: Path, path: str) -> Path | None:
    file = (folder / path).resolve()
    return file if file.is_relative_to(folder) and file.is_file() else None


def main() -> None:
    settings = Settings().model_copy(
        update={
            "gemini_api_key": None,
            "postgres_db": DATABASE,
            "widget_origins": [ORIGIN],
            "admin_origins": [ORIGIN],
            "retrieval_min_score": 0.1,
            "summary_refresh_seconds": 0.5,
            "demo_documents": False,
            # Semua percakapan uji datang dari satu IP.
            "ip_messages_per_minute": 1000,
            "ip_messages_per_day": 1000,
            "ip_conversations_per_hour": 1000,
        }
    )
    reset_database(settings)
    app = create_app(
        settings,
        llm=TopicLlm(),
        summarizer=QuotingSummarizer(),
        encoder=FakeEncoder(),
    )
    logging.getLogger("sahut").setLevel(logging.WARNING)
    add_pages(app)
    uvicorn.run(app, port=PORT, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
