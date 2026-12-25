import asyncio
import csv
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from encoders import FakeEncoder
from sqlalchemy.ext.asyncio import AsyncEngine

from sahut.config import EVALS, Settings
from sahut.evaluation import (
    INCOMPLETE_EXIT,
    QUOTA_EXIT,
    Dataset,
    Run,
    automatic,
    calibrate,
    evaluate,
    hit,
    keywords_match,
    load_run,
    prepare_run,
    report,
    run_directory,
    save,
    teach,
)
from sahut.knowledge import PgIndex
from sahut.llm import LlmError, LlmResult
from sahut.models import Decision, LlmOutput, RetrievedChunk
from sahut.pipeline import Pipeline

pytestmark = pytest.mark.usefixtures("inline_workers")
DATA = (EVALS / "dev.json").read_bytes()


@pytest.fixture
def run(settings: Settings, tmp_path: Path) -> Run:
    dataset = Dataset.model_validate_json(DATA)
    dataset.cases = [
        dataset.cases[6],
        dataset.cases[18],
        dataset.cases[19],
        dataset.cases[20],
    ]
    dataset.learning_cases = []
    return prepare_run(
        tmp_path, settings, dataset.model_dump_json().encode(), None, "Ambang uji"
    )


def response(answer: str | None = None) -> LlmResult:
    output = LlmOutput(
        intent="general_question",
        answer_status="answered" if answer else "not_found",
        answer=answer,
        source_ids=["S1"] if answer else [],
    )
    return LlmResult(output, output.model_dump_json(), 1, 5)


def simulate(
    directory: Path,
    run: Run,
    settings: Settings,
    index: Mock,
    events: list[LlmResult | LlmError],
) -> int:
    fake = Mock()
    fake.generate = AsyncMock(side_effect=events)
    return asyncio.run(evaluate(directory, run, Pipeline(settings, index, fake)))


def test_quota_resume(
    tmp_path: Path, run: Run, settings: Settings, index: Mock
) -> None:
    first = response("7 hari")
    assert (
        simulate(tmp_path, run, settings, index, [first, LlmError("daily_quota", 1)])
        == QUOTA_EXIT
    )
    state = load_run(tmp_path)
    assert len(state.results) == len(state.failures) == 1
    assert state.failures[0].decision.llm_error == "daily_quota"
    assert not (tmp_path / "results.json.tmp").exists()
    assert "daily_quota" in (tmp_path / "report.md").read_text()
    resumed = prepare_run(
        tmp_path, settings, run.dataset.model_dump_json().encode(), None, None
    )
    assert simulate(tmp_path, resumed, settings, index, [response()] * 3) == 0
    assert len(load_run(tmp_path).results) == 4
    text = (tmp_path / "report.md").read_text()
    assert "Panggilan LLM: 5" in text and "dilaporkan: 20" in text
    assert "Ambang uji" in text and "daily_quota" not in text
    assert simulate(tmp_path, load_run(tmp_path), settings, index, []) == 0


def test_transport_and_invalid_output(
    tmp_path: Path, run: Run, settings: Settings, index: Mock
) -> None:
    assert (
        simulate(
            tmp_path,
            run,
            settings,
            index,
            [
                response(),
                LlmError("timeout", 2),
                LlmError("invalid_output", 2),
                response(),
            ],
        )
        == INCOMPLETE_EXIT
    )
    state = load_run(tmp_path)
    assert [r.id for r in state.results] == ["D-07", "D-20", "D-21"]
    text = (tmp_path / "report.md").read_text()
    assert (
        "D-19 (timeout)" in text
        and "belum selesai" in text
        and "invalid_output" in text
    )
    assert simulate(tmp_path, state, settings, index, [response()]) == 0
    assert len(load_run(tmp_path).results) == 4


def test_stop_after_three(
    tmp_path: Path, run: Run, settings: Settings, index: Mock
) -> None:
    assert (
        simulate(tmp_path, run, settings, index, [LlmError("server_error", 2)] * 3)
        == INCOMPLETE_EXIT
    )
    assert len(run.failures) == 3 and run.results == []
    text = (tmp_path / "report.md").read_text()
    assert "D-21 (belum dicoba)" in text and "| 0/3 |" in text


def test_fingerprint(tmp_path: Path, settings: Settings) -> None:
    directory = tmp_path / "run"
    documents = tmp_path / "documents"
    documents.mkdir()
    run = prepare_run(directory, settings, DATA, 3, None, documents)
    save(directory, run)
    assert prepare_run(directory, settings, DATA, None, None, documents).attempts == 3
    for key, value in {
        "gemini_model": "lain",
        "retrieval_min_score": 0.7,
        "retrieval_top_k": 4,
        "embedding_model": "lain",
        "embedding_revision": "lain",
    }.items():
        with pytest.raises(ValueError, match="Sidik"):
            prepare_run(
                directory,
                settings.model_copy(update={key: value}),
                DATA,
                3,
                None,
                documents,
            )
    with pytest.raises(ValueError, match="Sidik"):
        prepare_run(directory, settings, DATA + b" ", 3, None, documents)
    with (
        patch("sahut.prompt.PROMPT_VERSION", "lain"),
        pytest.raises(ValueError, match="Sidik"),
    ):
        prepare_run(directory, settings, DATA, 3, None, documents)
    (documents / "faq.md").write_text("baru")
    with pytest.raises(ValueError, match="Sidik"):
        prepare_run(directory, settings, DATA, 3, None, documents)
    with pytest.raises(ValueError):
        run_directory("../uji")


def test_review_preserved_and_scored(
    tmp_path: Path, run: Run, settings: Settings, index: Mock
) -> None:
    run.attempts = 2
    answer = response("7 hari, label masih terpasang, belum dicuci")
    events = [answer, response("=contoh"), response(), response()]
    assert (
        simulate(
            tmp_path,
            run,
            settings,
            index,
            [*events, answer, response("Lain"), response(), response()],
        )
        == 0
    )
    path = tmp_path / "review.csv"
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 3 and rows[0]["percobaan"] == "1, 2"
    assert rows[1]["jawaban_ai"] == "'=contoh"
    text = (tmp_path / "report.md").read_text()
    assert text.count("menunggu penilaian manusia") == 4
    assert "Cek otomatis" in text
    assert "| Target | ≥16/19 | ≥11/12 | 0/31 | ≥18/19 | dilaporkan |" in text
    for i, row in enumerate(rows):
        row.update(
            benar="n" if i else "y",
            mengarang="y" if i == 1 else "n",
            catatan="tetap, ya",
        )
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for _ in range(2):
        report(tmp_path, load_run(tmp_path))
    text = (tmp_path / "report.md").read_text()
    assert "menunggu" not in text and "| 1 | 1/1 | 2/3 | 1/4 | 1/1 | 2/3 |" in text
    assert "| 2 | 1/1 | 2/3 | 0/4 |" in text
    with path.open(encoding="utf-8-sig", newline="") as file:
        assert list(csv.DictReader(file)) == rows


def test_keywords_and_all_sources(chunk: RetrievedChunk) -> None:
    assert keywords_match(
        [["L"], ["4-8"], ["lain", "hari kerja"]], "l, 4 – 8  HARI  kerja"
    )
    assert not keywords_match([["L"]], "XL")
    assert not keywords_match([["3"]], "30 13")
    assert not keywords_match([["3"], ["hari"]], "3 bln")
    expected = Dataset.model_validate_json(DATA).cases[22].expected
    chunks = [
        chunk.model_copy(
            update={"heading": expected.sources[0].heading, "document_type": "faq"}
        ),
        chunk.model_copy(
            update={"heading": expected.sources[1].heading, "document_type": "catalog"}
        ),
    ]
    assert hit(expected, chunks)
    assert not hit(expected, [chunks[0]] * 6 + [chunks[1]])
    assert not hit(expected, [chunk, chunks[1]])


def test_calibration(tmp_path: Path, index: Mock, chunk: RetrievedChunk) -> None:
    path = tmp_path / "calibration.json"
    asyncio.run(calibrate(index, 1, Dataset.model_validate_json(DATA), path))
    output = json.loads(path.read_text())
    assert len(output["cases"]) == 31 and output["total_answered"] == 19
    assert output["summary"]["handoff"]["median"] == chunk.score
    assert output["cases"][6]["ranks"] == [1]
    assert 0 <= output["search_ms"]["median"] <= output["search_ms"]["p95"]


LEARNING = {
    "id": "D-20b",
    "failed_question_id": "D-20",
    "admin_answer": "Bisa, Rp10.000 per paket.",
    "question": "Ada gift wrap?",
    "expected_answer": "Ada, Rp10.000 per paket.",
    "keywords": [["10.000"]],
}


def with_learning(run: Run, settings: Settings, directory: Path) -> Run:
    dataset = Dataset.model_validate(
        run.dataset.model_dump() | {"learning_cases": [LEARNING]}
    )
    data = dataset.model_dump_json().encode()
    return prepare_run(directory, settings, data, None, "Ambang uji", search="pgvector")


def test_learning_starts_after_all_cases(
    tmp_path: Path, run: Run, settings: Settings, index: Mock, chunk: RetrievedChunk
) -> None:
    run = with_learning(run, settings, tmp_path)
    run.attempts = 2
    fake = Mock()
    fake.generate = AsyncMock(
        side_effect=[response()] * 3 + [LlmError("timeout", 2)] + [response()] * 4
    )
    pipeline = Pipeline(settings, index, fake)
    prepare = AsyncMock()
    # Kasus utama belum lengkap, jadi jawaban admin belum boleh ditambahkan.
    assert asyncio.run(evaluate(tmp_path, run, pipeline, prepare)) == INCOMPLETE_EXIT
    prepare.assert_not_awaited()
    text = (tmp_path / "report.md").read_text()
    assert "| 1 | belum selesai | 0/1 | belum selesai |" in text

    async def taught() -> None:
        assert len(run.results) == 8
        index.search.return_value = [
            chunk.model_copy(
                update={
                    "document_type": "admin_answer",
                    "document_title": "Jawaban admin",
                    "heading": "Bisa sekalian dibungkus kado?",
                    "content": "Jawaban admin\nBisa, Rp10.000 per paket.",
                }
            )
        ]

    prepare.side_effect = taught
    fake.generate.side_effect = [
        response(),
        response("Ada, Rp10.000 per paket."),
        response("Ada."),
    ]
    assert asyncio.run(evaluate(tmp_path, run, pipeline, prepare)) == 0
    prepare.assert_awaited_once()
    text = (tmp_path / "report.md").read_text()
    assert "| 1 | menunggu penilaian manusia | 1/1 | menunggu" in text
    assert "Percobaan 2, D-20b — kata kunci" in text
    rows = (tmp_path / "review.csv").read_text(encoding="utf-8-sig")
    assert "Ada gift wrap?" in rows and "Jawaban admin" in rows


def test_citing_another_admin_answer_is_reported(chunk: RetrievedChunk) -> None:
    # Label semua jawaban admin sama, jadi yang dibedakan adalah potongannya.
    case = Dataset.model_validate_json(DATA).repeated()[0]
    expected, other = (
        chunk.model_copy(update={"document_type": "admin_answer", "heading": heading})
        for heading in (case.expected.sources[0].heading, "Pertanyaan lain")
    )
    decision = Decision(
        outcome="answered",
        sources=[other.label],
        retrieved=[expected, other],
        cited=[other],
    )
    assert "sitasi" in automatic(case, decision)
    decision.cited = [expected]
    assert "sitasi" not in automatic(case, decision)


def test_learning_cases_are_checked(
    tmp_path: Path, run: Run, settings: Settings
) -> None:
    data = run.dataset.model_dump() | {"learning_cases": [LEARNING]}
    raw = json.dumps(data).encode()
    memory = prepare_run(tmp_path / "a", settings, raw, None, None, search="memory")
    assert memory.dataset.learning_cases == []
    for change in (
        {"failed_question_id": "D-99"},
        {"failed_question_id": LEARNING["id"]},
        {"id": "D-20"},
    ):
        data["learning_cases"] = [LEARNING | change]
        with pytest.raises(ValueError):
            prepare_run(
                tmp_path / "b",
                settings,
                json.dumps(data).encode(),
                None,
                None,
                search="pgvector",
            )


def test_teaching_uses_approved_answers(engine: AsyncEngine) -> None:
    dataset = Dataset.model_validate_json(DATA)
    index = PgIndex(engine, FakeEncoder(), "model-uji")
    settings = Settings.model_construct(embedding_model="model-uji")

    async def learn() -> list[RetrievedChunk]:
        await teach(index, settings, dataset)
        return await index.search(dataset.learning_cases[1].question, [], 6)

    chunks = asyncio.run(learn())
    # Dua pertanyaan ulang untuk jawaban yang sama tidak membuat potongan ganda.
    questions = set(dataset.taught().values())
    assert len(chunks) == len(questions) < len(dataset.learning_cases)
    assert {c.heading for c in chunks} == questions
    for case in dataset.repeated():
        assert hit(case.expected, chunks)
