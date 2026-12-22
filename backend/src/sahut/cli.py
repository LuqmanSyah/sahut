import argparse
import asyncio
import sys
from pathlib import Path
from typing import Never

from pydantic import ValidationError

from .config import EVALS, Settings
from .evaluation import (
    Dataset,
    calibrate,
    evaluate,
    load_run,
    prepare_run,
    report,
    run_directory,
)
from .llm import GeminiClient, RateLimiter
from .models import ChatMessage, Decision
from .pipeline import Pipeline
from .retrieval import build_index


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
    client = GeminiClient(settings, limiter)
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
            prepare_run, directory, settings, data, args.attempts, args.threshold_note
        )
        pipeline = Pipeline(
            settings, await asyncio.to_thread(build_index, settings), client
        )
        status = await evaluate(directory, evaluation, pipeline)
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
            dataset = Dataset.model_validate_json((EVALS / "dev.json").read_bytes())
            calibrate(build_index(Settings()), dataset, args.output)
            return 0
        return asyncio.run(run(args))
    except ValidationError:
        print("Konfigurasi atau data tidak sesuai skema.", file=sys.stderr)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except OSError:
        print(
            "Berkas tidak dapat dibaca atau ditulis. Periksa lokasi dan izin.",
            file=sys.stderr,
        )
    except KeyboardInterrupt:
        return 130
    return 1
