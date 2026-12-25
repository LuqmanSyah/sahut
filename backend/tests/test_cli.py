import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from encoders import FakeEncoder
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from sahut.cli import ask, main, open_search, parser
from sahut.config import BACKEND, Settings
from sahut.evaluation import load_run
from sahut.llm import LlmResult
from sahut.models import Decision, LlmOutput, RetrievedChunk
from sahut.pipeline import Pipeline


def test_env_from_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert Settings.model_config["env_file"] == BACKEND.parent / ".env"
    path = tmp_path / ".env"
    path.write_text("GEMINI_API_KEY=tiruan\nGEMINI_MODEL=abc\nLAIN=x\n")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    with patch.dict(Settings.model_config, env_file=path):
        settings = Settings()
    assert settings.gemini_model == "abc" and "tiruan" not in str(settings)


def test_missing_settings(capsys: pytest.CaptureFixture[str]) -> None:
    with (
        patch.object(sys, "argv", ["sahut", "ask", "tes"]),
        patch(
            "sahut.cli.Settings",
            return_value=Settings(gemini_api_key=None, gemini_model=None),
        ),
    ):
        assert main() != 0
    error = capsys.readouterr().err
    assert (
        "GEMINI_API_KEY" in error
        and "GEMINI_MODEL" in error
        and "Traceback" not in error
    )


def test_guard(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert parser().parse_args(["eval", "--run-id", "uji"]).set == "dev"
    with (
        patch.object(
            sys, "argv", ["sahut", "eval", "--set", "final", "--run-id", "uji"]
        ),
        patch("sahut.cli.EVALS", tmp_path),
        patch("sahut.cli.GeminiClient") as client,
    ):
        assert main() != 0
        client.assert_not_called()
    assert "--allow-final" in capsys.readouterr().err


@pytest.mark.usefixtures("inline_workers")
def test_interactive(chunk: RetrievedChunk, capsys: pytest.CaptureFixture[str]) -> None:
    pipeline = Mock(spec=Pipeline)
    pipeline.ask.side_effect = [
        Decision(
            outcome="answered",
            answer="7 hari",
            sources=[chunk.label],
            retrieved=[chunk],
        ),
        Decision(outcome="handoff", reason="not_found"),
        Decision(outcome="small_talk", answer="Halo!"),
    ]
    with patch("builtins.input", side_effect=["tes", "promo", "halo", "/keluar"]):
        assert asyncio.run(ask(pipeline, None)) == 0
    text = capsys.readouterr().out
    assert "Riwayat direset" in text and chunk.label in text and "S1 (0.900000)" in text
    assert [m.body for m in pipeline.ask.await_args_list[1].args[1]] == [
        "tes",
        "7 hari",
    ]
    assert pipeline.ask.await_args_list[2].args[1] == []


def test_help() -> None:
    help_text = parser().format_help()
    assert "Cara pakai" in help_text and "show this help" not in help_text


@pytest.fixture
def isolated(
    settings: Settings, database: Settings, monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """Database evaluasi milik proses test ini, tanpa memuat model embedding."""
    config = settings.model_copy(update={"postgres_db": database.postgres_db})
    monkeypatch.setattr("sahut.cli.Settings", lambda: config)
    monkeypatch.setattr("sahut.cli.Embedder", lambda _: FakeEncoder())
    return config


def test_dev_eval_and_report(
    tmp_path: Path, isolated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = LlmOutput(
        intent="general_question", answer_status="not_found", answer=None, source_ids=[]
    )
    client = Mock()
    client.generate = AsyncMock(
        return_value=LlmResult(output, output.model_dump_json(), 1)
    )
    client.close = AsyncMock()
    monkeypatch.setattr("sahut.cli.GeminiClient", Mock(return_value=client))
    monkeypatch.setattr("sahut.cli.run_directory", lambda _: tmp_path)
    args = ["sahut", "eval", "--run-id", "tiruan", "--attempts", "3"]
    monkeypatch.setattr(sys, "argv", [*args, "--threshold-note", "uji CLI"])
    assert main() == 0
    run = load_run(tmp_path)
    # 31 pertanyaan dan 4 pertanyaan ulang M-04, masing-masing tiga kali.
    assert len(run.results) == 105 and run.failures == []
    assert len({(r.id, r.attempt) for r in run.results}) == 105
    assert run.threshold_note == "uji CLI"
    # Jawaban admin baru ada setelah semua pertanyaan utama selesai.
    taught = {
        r.id
        for r in run.results
        if any(c.document_type == "admin_answer" for c in r.decision.retrieved)
    }
    assert taught and taught <= {c.id for c in run.dataset.learning_cases}
    first = client.generate.await_count
    assert main() == 0 and client.generate.await_count == first
    monkeypatch.setattr(sys, "argv", ["sahut", "report", "--run-id", "tiruan"])
    assert main() == 0
    assert "uji CLI" in (tmp_path / "report.md").read_text()


def test_parallel_evaluation_is_refused(isolated: Settings) -> None:
    async def scenario() -> None:
        async with open_search(isolated, "pgvector") as (_, total):
            assert total > 0
            with pytest.raises(ValueError, match="sedang berjalan"):
                async with open_search(isolated, "pgvector"):
                    pass
        async with open_search(isolated, "pgvector") as (_, again):
            assert again == total

    asyncio.run(scenario())


def test_create_admin(
    engine: AsyncEngine,
    database: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def create(*passwords: str) -> int:
        answers = iter(passwords)
        monkeypatch.setattr("sahut.cli.getpass", lambda _: next(answers))
        monkeypatch.setattr("sahut.cli.Settings", lambda: database)
        monkeypatch.setattr(
            sys, "argv", ["sahut", "create-admin", "--email", " Raka@Contoh.id "]
        )
        return main()

    assert create("pendek") == 1
    assert create("kata-sandi-fiktif", "kata-sandi-lain!") == 1
    assert create("kata-sandi-fiktif", "kata-sandi-fiktif") == 0
    assert create("kata-sandi-fiktif", "kata-sandi-fiktif") == 1
    captured = capsys.readouterr()
    assert "sudah ada" in captured.err and "kata-sandi-fiktif" not in captured.err

    async def stored() -> tuple[str, str]:
        async with engine.connect() as connection:
            row = (
                await connection.execute(
                    text("SELECT email, password_hash FROM admins")
                )
            ).one()
            return row.email, row.password_hash

    email, password_hash = asyncio.run(stored())
    assert email == "raka@contoh.id"
    assert password_hash.startswith("$argon2id$")
