"""Ukur waktu balasan AI (NF-01) dan balasan admin (NF-04, NF-06) pada server berjalan.

Percakapannya fiktif dan ditandai selesai di akhir. Semua pesan datang dari satu IP,
jadi naikkan dulu IP_CONVERSATIONS_PER_HOUR, IP_MESSAGES_PER_MINUTE, dan
IP_MESSAGES_PER_DAY di server yang diukur. Tiap pertanyaan dan tiap percakapan yang
dialihkan memakai satu panggilan Gemini.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from getpass import getpass
from statistics import median, quantiles
from time import perf_counter
from typing import Any
from uuid import uuid4

import httpx2
from websockets.asyncio.client import ClientConnection, connect

SECONDS_PER_QUESTION = 5  # Kuota gratis Gemini juga dibatasi per menit.
QUESTIONS = (
    "Harga Dress Midi Layung berapa?",
    "Kaos Katun Rembulan ada warna apa saja?",
    "Celana Kulot Jingga bahannya apa?",
    "Rok Plisket Kala muat untuk pinggang 80 cm?",
    "Kirim ke Surabaya berapa hari?",
    "Bisa bayar pakai e-wallet?",
    "Lingkar dada ukuran L berapa cm?",
    "Barang yang salah kirim harus dilaporkan kapan?",
    "Kemeja Linen Sore ukuran XL masih ada?",
    "Gratis ongkir mulai belanja berapa?",
)


async def receive(socket: ClientConnection, kind: str, *senders: str) -> dict[str, Any]:
    """Tunggu event tertentu. Event lain dilewati."""
    async with asyncio.timeout(30):
        while True:
            event: dict[str, Any] = json.loads(await socket.recv())
            if event["type"] == kind and (
                not senders or event["data"]["sender"] in senders
            ):
                return event


class Server:
    def __init__(self, http: httpx2.AsyncClient, url: str, store: str) -> None:
        self.http, self.url, self.store = http, url, store
        self.admin = {"Origin": url}

    async def login(self, email: str, password: str) -> None:
        response = await self.http.post(
            "/api/v1/admin/login",
            json={"email": email, "password": password},
            headers=self.admin,
        )
        response.raise_for_status()
        # Cookie berlabel Secure tidak dikirim otomatis ke http://localhost.
        self.admin["Cookie"] = response.headers["set-cookie"].split(";")[0]

    @asynccontextmanager
    async def customer(self, body: str) -> AsyncIterator[tuple[ClientConnection, str]]:
        """Mulai percakapan dan tunggu balasannya, seperti widget yang baru dibuka."""
        response = await self.http.post(
            "/api/v1/widget/conversations",
            json={"client_message_id": str(uuid4()), "body": body},
            headers={"Origin": self.store},
        )
        created = response.raise_for_status().json()
        address = self.url.replace("http", "ws", 1) + "/ws/widget"
        async with connect(
            address, additional_headers={"Origin": self.store}
        ) as socket:
            await socket.send(json.dumps({"type": "auth", "token": created["token"]}))
            if (await receive(socket, "auth.ok"))["data"]["last_seq"] < 2:
                await receive(socket, "message.created", "ai", "system")
            yield socket, created["conversation_id"]

    async def reply(self, socket: ClientConnection, handoff_id: str) -> float:
        """Balas sebagai admin, lalu hitung detik sampai widget menerimanya."""
        waiting = asyncio.create_task(receive(socket, "message.created", "admin"))
        start = perf_counter()
        response = await self.http.post(
            f"/api/v1/admin/handoffs/{handoff_id}/messages",
            json={"client_message_id": str(uuid4()), "body": "Halo, saya bantu cek."},
            headers=self.admin,
        )
        response.raise_for_status()
        await waiting
        return perf_counter() - start

    async def handoffs(self) -> dict[str, dict[str, Any]]:
        response = await self.http.get(
            "/api/v1/admin/handoffs", params={"limit": 50}, headers=self.admin
        )
        return {
            item["conversation_id"]: item
            for item in response.raise_for_status().json()["items"]
        }

    async def resolve(self, handoff_id: str) -> None:
        response = await self.http.post(
            f"/api/v1/admin/handoffs/{handoff_id}/resolve",
            json={"last_seq": 1000},
            headers=self.admin,
        )
        response.raise_for_status()


async def measure_answers(server: Server, count: int) -> list[float]:
    """NF-01: dari pesan dikirim sampai balasan AI diterima widget."""
    times = []
    for number in range(count):
        start = perf_counter()
        async with server.customer(QUESTIONS[number % len(QUESTIONS)]):
            times.append(perf_counter() - start)
        await asyncio.sleep(max(0, SECONDS_PER_QUESTION - times[-1]))
    return times


async def measure_replies(server: Server, count: int, rounds: int) -> list[float]:
    """NF-04 dan NF-06: balasan admin ke semua percakapan pada saat yang sama."""
    times: list[float] = []
    async with AsyncExitStack() as stack:
        customers = [
            await stack.enter_async_context(server.customer("Mau bicara dengan admin"))
            for _ in range(count)
        ]
        handoffs = await server.handoffs()
        ids = [handoffs[conversation]["id"] for _, conversation in customers]
        for _ in range(rounds):
            times += await asyncio.gather(
                *(
                    server.reply(socket, handoff_id)
                    for (socket, _), handoff_id in zip(customers, ids, strict=True)
                )
            )
    for handoff_id in ids:
        await server.resolve(handoff_id)
    return times


def show(name: str, times: list[float]) -> None:
    p95 = quantiles(times, n=20)[-1]
    print(
        f"{name}: median {median(times):.2f} detik, p95 {p95:.2f} detik, "
        f"terlama {max(times):.2f} detik ({len(times)} sampel)"
    )


async def main(args: argparse.Namespace) -> None:
    url, store = args.url.rstrip("/"), args.store.rstrip("/")
    async with httpx2.AsyncClient(base_url=url, timeout=30) as http:
        server = Server(http, url, store)
        if args.conversations:
            await server.login(args.email, getpass("Kata sandi admin: "))
            times = await measure_replies(server, args.conversations, args.rounds)
            show(f"Balasan admin, {args.conversations} percakapan terbuka", times)
        if args.answers:
            show("Balasan AI", await measure_answers(server, args.answers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="alamat Sahut")
    parser.add_argument("--store", required=True, help="alamat toko, sebagai Origin")
    parser.add_argument("--email", help="akun admin untuk mengukur balasan admin")
    parser.add_argument(
        "--answers", type=int, default=0, help="jumlah pertanyaan ke AI"
    )
    parser.add_argument(
        "--conversations", type=int, default=0, help="percakapan bersamaan"
    )
    parser.add_argument("--rounds", type=int, default=5, help="balasan per percakapan")
    sys.exit(asyncio.run(main(parser.parse_args())))
