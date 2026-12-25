import argparse
import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from getpass import getpass
from pathlib import Path
from typing import Never

import psycopg
from argon2 import PasswordHasher
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import EVALS, Settings
from .database import Admin, create_engine, ensure_database, migrate
from .embedding import Embedder
from .evaluation import (
    Dataset,
    calibrate,
    evaluate,
    load_run,
    prepare_run,
    report,
    run_directory,
    teach,
)
from .knowledge import PgIndex, replace_documents
from .llm import ANSWER, GeminiClient, RateLimiter
from .models import ChatMessage, Decision, Search
from .pipeline import Pipeline
from .retrieval import build_index

_EVAL_LOCK = 7_244_802  # Nomor bebas untuk pg_try_advisory_lock.


class Parser(argparse.ArgumentParser):
    def format_help(self) -> str:
        return (
            super()
            .format_help()
            .replace("usage:", "Cara pakai:")
            .replace("positional arguments:", "Argumen:")
            .replace("options:", "Opsi:")
            .replace("show this help message and exit", "tampilkan bantuan lalu keluar")
        )

    def error(self, message: str) -> Never:
        self.exit(2, "Argumen tidak valid. Gunakan --help untuk melihat cara pakai.\n")


def parser() -> Parser:
    root = Parser(
        prog="sahut", description="Asisten toko berbasis dokumen.", allow_abbrev=False
    )
    commands = root.add_subparsers(required=True, dest="command", metavar="perintah")
    ask = commands.add_parser("ask", help="ajukan pertanyaan ke asisten")
    ask.add_argument(
        "question",
        metavar="pertanyaan",
        nargs="?",
        help="kosongkan untuk mode interaktif",
    )
    calibration = commands.add_parser(
        "calibrate", help="ukur pencarian pada set pengembangan tanpa Gemini"
    )
    calibration.add_argument(
        "--output",
        "--json",
        type=Path,
        metavar="BERKAS",
        help="simpan hasil dalam JSON",
    )
    evaluation = commands.add_parser(
        "eval", allow_abbrev=False, help="jalankan atau lanjutkan evaluasi"
    )
    evaluation.add_argument(
        "--attempts", type=int, metavar="N", help="jumlah percobaan (awal 1)"
    )
    evaluation.add_argument(
        "--set", choices=("dev", "final"), default="dev", help="set uji (bawaan dev)"
    )
    evaluation.add_argument(
        "--allow-final", action="store_true", help="izinkan penggunaan set uji akhir"
    )
    evaluation.add_argument(
        "--threshold-note", metavar="ALASAN", help="alasan pemilihan ambang"
    )
    regeneration = commands.add_parser(
        "report", help="buat ulang laporan dari hasil dan penilaian"
    )
    for sub in (calibration, evaluation):
        sub.add_argument(
            "--search",
            choices=("pgvector", "memory"),
            default="pgvector",
            help="tempat pencarian (bawaan pgvector)",
        )
    admin = commands.add_parser("create-admin", help="buat akun admin")
    admin.add_argument("--email", required=True, help="email untuk login")
    for sub in (evaluation, regeneration):
        sub.add_argument(
            "--run-id",
            required=True,
            metavar="ID",
            help="nama direktori hasil evaluasi",
        )
    return root


def display(decision: Decision) -> None:
    print(
        f"Keputusan: {decision.outcome}\nAlasan: {decision.reason or '-'}\nAturan: {decision.matched_rule or '-'}"
    )
    if decision.llm_error:
        print(f"Asisten AI sedang tidak tersedia ({decision.llm_error}).")
    if decision.outcome == "handoff":
        print("Pertanyaan dialihkan ke admin.")
    print(f"Jawaban: {decision.answer or '-'}")
    print("Sumber:", " | ".join(decision.sources) or "-")
    print(
        "Skor teratas:",
        f"{decision.top_score:.6f}" if decision.top_score is not None else "-",
    )
    print(
        "Verifikasi:",
        decision.verification_error
        or ("lolos" if decision.outcome == "answered" else "tidak dijalankan"),
    )
    for i, chunk in enumerate(decision.retrieved, 1):
        print(f"\nS{i} ({chunk.score:.6f}) {chunk.label}\n{chunk.content}")


async def ask(pipeline: Pipeline, question: str | None) -> int:
    if question is not None:
        display(await pipeline.ask(question, []))
        return 0
    history: list[ChatMessage] = []
    print("Ketik /keluar untuk selesai.")
    while True:
        try:
            message = (await asyncio.to_thread(input, "Pertanyaan> ")).strip()
        except EOFError:
            return 0
        if message == "/keluar":
            return 0
        if not message:
            continue
        decision = await pipeline.ask(message, history)
        display(decision)
        if decision.outcome == "handoff":
            history = []
            print("Riwayat direset setelah pengalihan.")
        elif decision.answer:
            history = [
                *history[-4:],
                ChatMessage(sender="customer", body=message),
                ChatMessage(sender="ai", body=decision.answer),
            ]


@asynccontextmanager
async def open_search(
    settings: Settings, kind: str
) -> AsyncIterator[tuple[Search, int]]:
    """Muat data/documents, lalu berikan pencarian dan jumlah potongannya."""
    if kind == "memory":
        index = await asyncio.to_thread(build_index, settings)
        yield index, len(index.chunks)
        return
    # Database terpisah agar unggahan demo tidak mengubah hasil evaluasi.
    name = f"{settings.postgres_db}_eval"
    await asyncio.to_thread(ensure_database, settings, name)
    await asyncio.to_thread(migrate, settings, name)
    encoder = await asyncio.to_thread(Embedder, settings)
    engine = create_engine(settings, name)
    try:
        async with engine.connect() as connection:
            # Dua evaluasi bersamaan akan saling mengganti isi database ini.
            guard = await connection.execution_options(isolation_level="AUTOCOMMIT")
            if not await guard.scalar(select(func.pg_try_advisory_lock(_EVAL_LOCK))):
                raise ValueError(
                    "Evaluasi atau kalibrasi lain sedang berjalan. Tunggu sampai selesai."
                )
            total = await replace_documents(engine, encoder, settings)
            yield PgIndex(engine, encoder, settings.embedding_model), total
    finally:
        await engine.dispose()


async def run_calibration(args: argparse.Namespace) -> int:
    data = await asyncio.to_thread((EVALS / "dev.json").read_bytes)
    async with open_search(Settings(), args.search) as (index, total):
        await calibrate(
            index, total, Dataset.model_validate_json(data), args.output, args.search
        )
    return 0


async def create_admin(settings: Settings, email: str) -> int:
    email = email.strip().lower()
    if "@" not in email:
        raise ValueError("Email tidak valid.")
    password = getpass("Kata sandi (minimal 12 karakter): ")
    if len(password) < 12:
        raise ValueError("Kata sandi minimal 12 karakter.")
    if getpass("Ulangi kata sandi: ") != password:
        raise ValueError("Kata sandi tidak sama.")
    await asyncio.to_thread(migrate, settings)
    engine = create_engine(settings)
    try:
        async with AsyncSession(engine) as session, session.begin():
            session.add(
                Admin(email=email, password_hash=PasswordHasher().hash(password))
            )
    except IntegrityError as exc:
        raise ValueError("Akun admin dengan email itu sudah ada.") from exc
    finally:
        await engine.dispose()
    print("Akun admin dibuat.")
    return 0


async def run(args: argparse.Namespace) -> int:
    if args.command == "eval":
        if args.set == "final" and not args.allow_final:
            raise ValueError("Set uji akhir terkunci. Diperlukan --allow-final.")
        if args.attempts is not None and args.attempts < 1:
            raise ValueError("Jumlah percobaan minimal satu.")
    settings = Settings()
    limiter = (
        RateLimiter(settings.gemini_requests_per_minute)
        if args.command == "eval"
        else None
    )
    client = GeminiClient(settings, ANSWER, limiter)
    try:
        if args.command == "ask":
            return await ask(
                Pipeline(
                    settings, await asyncio.to_thread(build_index, settings), client
                ),
                args.question,
            )
        directory = run_directory(args.run_id)
        data = await asyncio.to_thread((EVALS / f"{args.set}.json").read_bytes)
        evaluation = await asyncio.to_thread(
            prepare_run,
            directory,
            settings,
            data,
            args.attempts,
            args.threshold_note,
            search=args.search,
        )
        async with open_search(settings, args.search) as (index, _):

            async def prepare() -> None:
                if isinstance(index, PgIndex):
                    await teach(index, settings, evaluation.dataset)

            status = await evaluate(
                directory, evaluation, Pipeline(settings, index, client), prepare
            )
        print("Hasil evaluasi di", directory)
        if status:
            print(
                f"Lanjutkan dengan perintah eval yang sama dan --run-id {args.run_id}."
            )
        return status
    finally:
        await client.close()


def main() -> int:
    args = parser().parse_args()
    try:
        if args.command == "report":
            directory = run_directory(args.run_id)
            report(directory, load_run(directory))
            print("Laporan diperbarui di", directory / "report.md")
            return 0
        if args.command == "calibrate":
            return asyncio.run(run_calibration(args))
        if args.command == "create-admin":
            return asyncio.run(create_admin(Settings(), args.email))
        return asyncio.run(run(args))
    except ValidationError:
        print("Konfigurasi atau data tidak sesuai skema.", file=sys.stderr)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except (OperationalError, psycopg.OperationalError):
        print(
            "Database tidak dapat dihubungi. Jalankan: docker compose up -d db",
            file=sys.stderr,
        )
    except OSError:
        print(
            "Berkas tidak dapat dibaca atau ditulis. Periksa lokasi dan izin.",
            file=sys.stderr,
        )
    except KeyboardInterrupt:
        return 130
    return 1
