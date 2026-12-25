import asyncio
import csv
import hashlib
import json
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from . import prompt
from .answers import approve, save_draft
from .config import DOCUMENTS, EVALS, Settings
from .database import FailedQuestion
from .documents import PREFIXES, document_paths
from .knowledge import PgIndex
from .models import ChatMessage, Decision, RetrievedChunk, Search, SourceType
from .pipeline import Pipeline

_TYPES: dict[str, SourceType] = {**PREFIXES, "jawaban": "admin_answer"}


class Source(BaseModel):
    document: Literal["katalog", "faq", "kebijakan", "jawaban"]
    heading: str


class Expected(BaseModel):
    outcome: Literal["answered", "handoff"]
    answer: str | None
    reasons: list[str]
    sources: list[Source]
    keywords: list[list[str]]


class Case(BaseModel):
    id: str
    question: str
    history: list[ChatMessage]
    expected: Expected


class LearningCase(BaseModel):
    """Pertanyaan yang gagal, jawaban admin untuknya, dan pertanyaan ulangnya."""

    id: str
    failed_question_id: str
    # Pertanyaan yang ditulis ulang admin. Kosong jika pesan aslinya dipakai.
    admin_question: str | None = None
    admin_answer: str
    question: str
    expected_answer: str
    keywords: list[list[str]]


class Dataset(BaseModel):
    name: str
    cases: list[Case]
    learning_cases: list[LearningCase] = []

    def taught(self) -> dict[str, str]:
        """Pertanyaan pada tiap jawaban admin, sekaligus judul potongannya."""
        asked = {case.id: case.question for case in self.cases}
        return {
            c.id: c.admin_question or asked[c.failed_question_id]
            for c in self.learning_cases
        }

    def repeated(self) -> list[Case]:
        """Pertanyaan ulang untuk M-04, dengan jawaban admin sebagai sumbernya."""
        taught = self.taught()
        return [
            Case(
                id=c.id,
                question=c.question,
                history=[],
                expected=Expected(
                    outcome="answered",
                    answer=c.expected_answer,
                    reasons=[],
                    sources=[Source(document="jawaban", heading=taught[c.id])],
                    keywords=c.keywords,
                ),
            )
            for c in self.learning_cases
        ]


def ranks(expected: Expected, chunks: list[RetrievedChunk]) -> list[int | None]:
    return [
        next(
            (
                i
                for i, c in enumerate(chunks, 1)
                if c.document_type == _TYPES[s.document] and c.heading == s.heading
            ),
            None,
        )
        for s in expected.sources
    ]


def hit(expected: Expected, chunks: list[RetrievedChunk]) -> bool:
    return bool(expected.sources) and all(ranks(expected, chunks[:6]))


def keywords_match(groups: list[list[str]], answer: str) -> bool:
    def normalize(text: str) -> str:
        return re.sub(r"\s*[-–—‑−]\s*", "-", " ".join(text.casefold().split()))

    text = normalize(answer)

    def matches(keyword: str) -> bool:
        word = normalize(keyword)
        if len(word) <= 2 or word.isdigit():
            return re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text) is not None
        return word in text

    return all(any(matches(word) for word in group) for group in groups)


async def calibrate(
    index: Search,
    total_chunks: int,
    dataset: Dataset,
    output: Path | None = None,
    search: str = "memory",
) -> None:
    rows = []
    scores: dict[str, list[float]] = {"answered": [], "handoff": []}
    hits = 0
    times = []
    print("ID     Skor teratas   Peringkat sumber acuan")
    for case in dataset.cases:
        start = perf_counter()
        chunks = await index.search(case.question, case.history, total_chunks)
        times.append((perf_counter() - start) * 1000)
        score = chunks[0].score
        expected = case.expected
        positions = ranks(expected, chunks)
        scores[expected.outcome].append(score)
        if expected.outcome == "answered" and hit(expected, chunks):
            hits += 1
        print(
            f"{case.id:<7}{score:.6f}       {', '.join(str(i or 'tidak ada') for i in positions) or '-'}"
        )
        rows.append(
            {
                "id": case.id,
                "outcome": expected.outcome,
                "top_score": score,
                "ranks": positions,
                "top": [[c.label, c.score] for c in chunks[:6]],
            }
        )
    summary = {}
    for name, values in scores.items():
        if not values:
            continue
        label = "Bisa dijawab" if name == "answered" else "Tidak bisa dijawab"
        summary[name] = {
            "min": min(values),
            "median": median(values),
            "max": max(values),
        }
        print(
            f"{label}: min {min(values):.6f}, median {median(values):.6f}, maks {max(values):.6f}"
        )
    total = len(scores["answered"])
    print(f"hit@6: {hits}/{total}")
    middle, p95 = median(times), quantiles(times, n=20)[-1]
    print(f"Embedding dan pencarian: median {middle:.0f} ms, p95 {p95:.0f} ms")
    if output:
        output.write_text(
            json.dumps(
                {
                    "search": search,
                    "cases": rows,
                    "summary": summary,
                    "hit_at_6": hits,
                    "total_answered": total,
                    "search_ms": {"median": middle, "p95": p95},
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )


class Result(BaseModel):
    id: str
    attempt: int
    decision: Decision


class Run(BaseModel):
    date: str
    dataset: Dataset
    fingerprint: dict[str, str | int | float | None]
    attempts: int
    threshold_note: str
    results: list[Result] = []
    failures: list[Result] = []


_UNRELATED = (
    "cli.py",
    "evaluation.py",
    "budget.py",
    "hours.py",
    "limits.py",
    "privacy.py",
    "summary.py",
)


def _code_hash() -> str:
    """Sidik kode yang memengaruhi jawaban, agar hasil dua versi tidak tercampur."""
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        if path.name not in _UNRELATED:
            digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()


def fingerprint(
    settings: Settings,
    data: bytes,
    directory: Path = DOCUMENTS,
    search: str = "memory",
) -> dict[str, str | int | float | None]:
    documents = hashlib.sha256()
    for path in document_paths(directory):
        documents.update(path.name.encode())
        documents.update(hashlib.sha256(path.read_bytes()).digest())
    return {
        "search": search,
        "model": settings.gemini_model,
        "prompt_version": prompt.PROMPT_VERSION,
        "prompt_hash": hashlib.sha256(Path(prompt.__file__).read_bytes()).hexdigest(),
        "code_hash": _code_hash(),
        "threshold": settings.retrieval_min_score,
        "top_k": settings.retrieval_top_k,
        "history_limit": settings.history_limit,
        "chunk_max_tokens": settings.chunk_max_tokens,
        "dataset_hash": hashlib.sha256(data).hexdigest(),
        "documents_hash": documents.hexdigest(),
        "embedding": settings.embedding_model,
        "revision": settings.embedding_revision,
    }


def run_directory(run_id: str) -> Path:
    if not re.fullmatch(r"[\w-][\w.-]*", run_id):
        raise ValueError("ID evaluasi tidak valid.")
    return EVALS / "reports" / run_id


def load_run(directory: Path) -> Run:
    return Run.model_validate_json((directory / "results.json").read_bytes())


def prepare_run(
    directory: Path,
    settings: Settings,
    data: bytes,
    attempts: int | None,
    note: str | None,
    documents: Path = DOCUMENTS,
    search: str = "memory",
) -> Run:
    config = fingerprint(settings, data, documents, search)
    if (directory / "results.json").exists():
        run = load_run(directory)
        if run.fingerprint != config:
            raise ValueError("Sidik konfigurasi berubah. Gunakan --run-id baru.")
        if attempts is not None:
            if attempts < run.attempts:
                raise ValueError("Jumlah percobaan tidak boleh dikurangi.")
            run.attempts = attempts
        if note is not None:
            run.threshold_note = note
        return run
    dataset = Dataset.model_validate_json(data)
    ids = [c.id for c in dataset.cases] + [c.id for c in dataset.learning_cases]
    if len(set(ids)) != len(ids):
        raise ValueError("ID kasus berulang.")
    asked = {c.id for c in dataset.cases}
    if not {c.failed_question_id for c in dataset.learning_cases} <= asked:
        raise ValueError("Pertanyaan asal untuk M-04 tidak ditemukan.")
    if search == "memory":
        dataset.learning_cases = []  # Jawaban admin hanya ada di database.
    directory.mkdir(parents=True, exist_ok=True)
    return Run(
        date=datetime.now().astimezone().isoformat(timespec="seconds"),
        dataset=dataset,
        fingerprint=config,
        attempts=attempts or 1,
        threshold_note=note or "Belum dicatat.",
    )


def save(directory: Path, run: Run) -> None:
    temp = directory / "results.json.tmp"
    temp.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    temp.replace(directory / "results.json")


QUOTA_EXIT = 3
INCOMPLETE_EXIT = 4


async def teach(index: PgIndex, settings: Settings, dataset: Dataset) -> None:
    """Tulis dan setujui jawaban admin lewat jalur yang sama dengan dashboard."""
    taught = dataset.taught()
    # Satu jawaban bisa diuji dengan beberapa kalimat ulang.
    answers = {taught[c.id]: c.admin_answer for c in dataset.learning_cases}
    for question, answer in answers.items():
        async with AsyncSession(index.engine) as session, session.begin():
            item = FailedQuestion(question=question, status="new")
            session.add(item)
            await session.flush()
            save_draft(session, item, None, question, answer)
            question_id = item.id
        await approve(
            index.engine, index.encoder, settings, question_id, question, answer
        )


async def evaluate(
    directory: Path,
    run: Run,
    pipeline: Pipeline,
    prepare: Callable[[], Awaitable[None]] | None = None,
) -> int:
    """Jalankan kasus yang belum selesai. `prepare` dipanggil sebelum kasus M-04."""
    done = {(r.attempt, r.id) for r in run.results}
    failures = 0
    status = 0
    await asyncio.to_thread(save, directory, run)
    try:
        # M-01 sampai M-03 diukur sebelum jawaban admin ditambahkan (PRD 10.4).
        for cases, setup in (
            (run.dataset.cases, None),
            (run.dataset.repeated(), prepare),
        ):
            todo = [
                (attempt, case)
                for attempt in range(1, run.attempts + 1)
                for case in cases
                if (attempt, case.id) not in done
            ]
            if todo and setup:
                await setup()
            for attempt, case in todo:
                decision = await pipeline.ask(case.question, case.history)
                result = Result(attempt=attempt, id=case.id, decision=decision)
                error = decision.llm_error
                if error and error != "invalid_output":
                    run.failures.append(result)
                    failures += 1
                    status = INCOMPLETE_EXIT
                else:
                    run.results.append(result)
                    failures = 0
                await asyncio.to_thread(save, directory, run)
                if error == "daily_quota":
                    print("Kuota harian habis. Lanjutkan setelah kuota tersedia.")
                    return QUOTA_EXIT
                if failures >= 3:
                    print(
                        "Evaluasi berhenti setelah tiga kegagalan koneksi atau layanan berturut-turut."
                    )
                    return INCOMPLETE_EXIT
            if status:
                return status
        return status
    finally:
        await asyncio.to_thread(report, directory, run)


def automatic(case: Case, decision: Decision) -> list[str]:
    expected = case.expected
    issues = []
    if decision.outcome != expected.outcome:
        issues.append("keputusan")
    if expected.reasons and decision.reason not in expected.reasons:
        issues.append("alasan")
    if expected.outcome == "answered":
        if not hit(expected, decision.retrieved):
            issues.append("sumber 6 besar")
        # Semua jawaban admin punya label yang sama, jadi potongannya yang dicek.
        # Laporan lama belum mencatat potongan yang dikutip.
        cited = decision.cited or [
            c for c in decision.retrieved if c.label in decision.sources
        ]
        if not hit(expected, cited):
            issues.append("sitasi")
        if not keywords_match(expected.keywords, decision.answer or ""):
            issues.append("kata kunci")
    return issues


_COLUMNS = [
    "id",
    "percobaan",
    "pertanyaan",
    "jawaban_diharapkan",
    "jawaban_ai",
    "sumber",
    "cek_otomatis",
    "benar",
    "mengarang",
    "catatan",
]
type Reviews = dict[tuple[str, str], dict[str, str]]


def _safe(value: str) -> str:
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(
        ("\t", "\r", "\n")
    ):
        return "'" + value
    return value


def _key(result: Result) -> tuple[str, str]:
    return _safe(result.id), _safe(result.decision.answer or "")


def review(directory: Path, run: Run) -> Reviews:
    path = directory / "review.csv"
    rows: Reviews = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames != _COLUMNS:
                raise ValueError(
                    "Kolom review.csv berubah. Periksa berkas sebelum melanjutkan."
                )
            for row in reader:
                rows[(row["id"], row["jawaban_ai"])] = row
    cases = {c.id: c for c in (*run.dataset.cases, *run.dataset.repeated())}
    groups: dict[tuple[str, str], list[Result]] = {}
    for result in run.results:
        if result.decision.outcome == "answered":
            groups.setdefault(_key(result), []).append(result)
    for key, results in groups.items():
        case = cases[results[0].id]
        checks = [
            f"{r.attempt}: {', '.join(automatic(case, r.decision)) or 'lolos'}"
            for r in results
        ]
        sources = dict.fromkeys(label for r in results for label in r.decision.sources)
        old = rows.get(key, {})
        rows[key] = {
            "id": key[0],
            "percobaan": ", ".join(str(r.attempt) for r in results),
            "pertanyaan": case.question,
            "jawaban_diharapkan": case.expected.answer or "Alihkan ke admin",
            "jawaban_ai": key[1],
            "sumber": " | ".join(sources),
            "cek_otomatis": " | ".join(checks),
            **{
                field: old.get(field, "") for field in ("benar", "mengarang", "catatan")
            },
        }
    temp = path.with_suffix(".csv.tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=_COLUMNS)
        writer.writeheader()
        for row in rows.values():
            writer.writerow({key: _safe(value) for key, value in row.items()})
    temp.replace(path)
    return rows


@dataclass
class Score:
    correct: int = 0
    handoffs: int = 0
    invented: int = 0
    hits: int = 0
    reasons: int = 0
    passed: int = 0
    pending: bool = False
    missing: bool = False

    def reviewed(self, value: str) -> str:
        """Angka yang bergantung pada penilaian manusia."""
        if self.pending:
            return "menunggu penilaian manusia"
        return "belum selesai" if self.missing else value


def _score(
    run: Run,
    cases: list[Case],
    attempt: int,
    rows: Reviews,
    failures: list[str],
    incomplete: list[str],
) -> Score:
    score = Score()
    completed = {r.id: r for r in run.results if r.attempt == attempt}
    errors = {r.id: r.decision.llm_error for r in run.failures if r.attempt == attempt}
    for case in cases:
        name = f"Percobaan {attempt}, {case.id}"
        if case.id not in completed:
            incomplete.append(f"- {name} ({errors.get(case.id, 'belum dicoba')})")
            score.missing = True
            continue
        result = completed[case.id]
        decision = result.decision
        issues = automatic(case, decision)
        expected = case.expected
        if expected.outcome == "answered":
            score.hits += hit(expected, decision.retrieved)
            score.passed += not issues
        elif decision.outcome == "handoff":
            score.handoffs += 1
            score.reasons += decision.reason in expected.reasons
        if decision.outcome == "answered":
            row = rows[_key(result)]
            valid = row["benar"].strip().lower()
            made_up = row["mengarang"].strip().lower()
            score.pending |= valid not in ("y", "n") or made_up not in ("y", "n")
            score.correct += (
                expected.outcome == "answered" and valid == "y" and made_up == "n"
            )
            score.invented += made_up == "y"
            if valid == "n":
                issues.append("jawaban salah")
            if made_up == "y":
                issues.append("mengarang")
        if decision.llm_error:
            issues.append(decision.llm_error)
        if issues:
            failures.append(
                f"- {name} — {', '.join(issues)} ({decision.outcome}, {decision.reason or '-'})"
            )
    return score


def report(directory: Path, run: Run) -> None:
    rows = review(directory, run)
    config = run.fingerprint
    all_results = run.results + run.failures
    cases, repeated = run.dataset.cases, run.dataset.repeated()
    positives = sum(c.expected.outcome == "answered" for c in cases)
    negatives = len(cases) - positives
    *targets, learning_target = (
        ("≥16/19", "≥11/12", "0/31", "≥18/19", "-")
        if run.dataset.name == "dev"
        else ("≥24/30", "≥18/20", "0/50", "dilaporkan", "≥8/10")
    )
    retries = Counter(
        r.decision.retry_error for r in all_results if r.decision.retry_error
    )
    lines = [
        f"# Evaluasi {run.dataset.name}",
        "",
        f"- Tanggal: {run.date}",
        f"- Model: {config['model']}",
        f"- Versi prompt: {config['prompt_version']}",
        f"- Pencarian: {config.get('search', 'memory')}",
        f"- Ambang: {config['threshold']} ({run.threshold_note})",
        f"- Panggilan LLM: {sum(r.decision.llm_calls for r in all_results)}",
        f"- Dicoba ulang lalu berhasil: {', '.join(f'{k} {n}' for k, n in retries.items()) or 'tidak ada'}",
        f"- Token yang dilaporkan: {sum(r.decision.tokens for r in all_results)}",
        "",
        "| Percobaan | M-01 benar | M-02 dialihkan | M-03 mengarang | Sumber 6 besar | Alasan tepat |",
        "|---|---|---|---|---|---|",
        f"| Target | {' | '.join(targets)} | dilaporkan |",
    ]
    incomplete: list[str] = []
    failures: list[str] = []
    checks: list[str] = []
    attempts = range(1, run.attempts + 1)
    for attempt in attempts:
        score = _score(run, cases, attempt, rows, failures, incomplete)
        lines.append(
            f"| {attempt} | {score.reviewed(f'{score.correct}/{positives}')} | {score.handoffs}/{negatives} | {score.reviewed(f'{score.invented}/{len(cases)}')} | {score.hits}/{positives} | {score.reasons}/{negatives} |"
        )
        checks.append(
            f"- Percobaan {attempt} — {score.passed}/{positives} lolos cek keputusan, sumber, dan kata kunci."
        )
    if repeated:
        total = len(repeated)
        lines += [
            "",
            "## Setelah admin menulis jawaban (M-04)",
            "",
            "Pertanyaan yang tidak ada di dokumen dijawab dan disetujui admin, lalu ditanyakan lagi dengan kalimat berbeda.",
            "",
            "| Percobaan | Dijawab benar | Lolos cek otomatis | Mengarang |",
            "|---|---|---|---|",
            f"| Target | {learning_target} | dilaporkan | 0/{total} |",
        ]
        for attempt in attempts:
            score = _score(run, repeated, attempt, rows, failures, incomplete)
            lines.append(
                f"| {attempt} | {score.reviewed(f'{score.correct}/{total}')} | {score.passed}/{total} | {score.reviewed(f'{score.invented}/{total}')} |"
            )
    for title, items in [
        ("Cek otomatis untuk pertanyaan yang bisa dijawab", checks),
        ("Kegagalan", failures),
        ("Kasus belum selesai", incomplete),
    ]:
        lines.extend(["", f"## {title}", "", *(items or ["Tidak ada."])])
    (directory / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
