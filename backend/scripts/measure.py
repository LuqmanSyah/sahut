"""Ukur waktu balasan AI (NF-01) dan balasan admin (NF-04, NF-06) pada server berjalan.

Percakapannya fiktif. Jika --email diisi, yang dialihkan ke admin ditandai selesai di
akhir. Semua pesan datang dari satu IP, jadi naikkan dulu IP_CONVERSATIONS_PER_HOUR,
IP_MESSAGES_PER_MINUTE, dan IP_MESSAGES_PER_DAY di server yang diukur. Tiap pertanyaan
dan tiap percakapan yang dialihkan memakai satu panggilan Gemini, belum termasuk
percobaan ulang.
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
from typing import Any, NamedTuple
from uuid import uuid4

import httpx2
from websockets.asyncio.client import ClientConnection, connect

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


class Customer(NamedTuple):
    socket: ClientConnection
    token: str
    conversation_id: str


async def receive(
    socket: ClientConnection, kind: str, *senders: str
) -> tuple[dict[str, Any], float]:
    """Tunggu event tertentu dan catat waktu tibanya. Event lain dilewati."""
    async with asyncio.timeout(30):
        while True:
            event: dict[str, Any] = json.loads(await socket.recv())
            if event["type"] == kind and (
                not senders or event["data"]["sender"] in senders
            ):
                return event["data"], perf_counter()


class Server:
    def __init__(self, http: httpx2.AsyncClient, url: str, store: str) -> None:
        self.http, self.url, self.store = http, url, store
        self.admin = {"Origin": url}
        self.conversations: set[str] = set()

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
    async def customer(self, body: str) -> AsyncIterator[Customer]:
        """Mulai percakapan dengan WebSocket terbuka, seperti widget."""
        response = await self.http.post(
            "/api/v1/widget/conversations",
            json={"client_message_id": str(uuid4()), "body": body},
            headers={"Origin": self.store},
        )
        created = response.raise_for_status().json()
        token, conversation_id = created["token"], created["conversation_id"]
        self.conversations.add(conversation_id)
        address = self.url.replace("http", "ws", 1) + "/ws/widget"
        async with connect(
            address, additional_headers={"Origin": self.store}
        ) as socket:
            await socket.send(json.dumps({"type": "auth", "token": token}))
            yield Customer(socket, token, conversation_id)

    async def first_reply(self, customer: Customer) -> tuple[str, float]:
        """Tunggu balasan pertama. Hasilnya pengirim dan waktu tibanya."""
        ready, _ = await receive(customer.socket, "auth.ok")
        if ready["last_seq"] < 2:
            message, arrived = await receive(
                customer.socket, "message.created", "ai", "system"
            )
            return message["sender"], arrived
        # Balasannya mendahului WebSocket, jadi dibaca lewat REST.
        response = await self.http.get(
            "/api/v1/widget/conversation",
            headers={"Authorization": f"Bearer {customer.token}"},
        )
        messages = response.raise_for_status().json()["messages"]
        return messages[1]["sender"], perf_counter()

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
        _, arrived = await waiting
        return arrived - start

    async def handoffs(self) -> dict[str, str]:
        """Pengalihan yang masih terbuka, per percakapan yang dibuat skrip ini."""
        found: dict[str, str] = {}
        cursor = None
        while True:
            response = await self.http.get(
                "/api/v1/admin/handoffs",
                params={"limit": 50} | ({"cursor": cursor} if cursor else {}),
                headers=self.admin,
            )
            page = response.raise_for_status().json()
            for item in page["items"]:
                if item["conversation_id"] in self.conversations:
                    found[item["conversation_id"]] = item["id"]
            if not (cursor := page["next_cursor"]):
                return found

    async def resolve(self) -> None:
        for handoff_id in (await self.handoffs()).values():
            response = await self.http.post(
                f"/api/v1/admin/handoffs/{handoff_id}/resolve",
                json={"last_seq": 1000},
                headers=self.admin,
            )
            if response.is_error:
                print(f"Belum ditandai selesai: {handoff_id} ({response.status_code})")


async def measure_answers(
    server: Server, count: int, pause: float
) -> tuple[list[float], int]:
    """NF-01: dari pesan dikirim sampai balasan AI diterima widget."""
    times, handed_off = [], 0
    for number in range(count):
        start = perf_counter()
        async with server.customer(QUESTIONS[number % len(QUESTIONS)]) as customer:
            sender, arrived = await server.first_reply(customer)
        if sender == "ai":
            times.append(arrived - start)
        else:
            handed_off += 1
        await asyncio.sleep(max(0, pause - (perf_counter() - start)))
    return times, handed_off


async def measure_replies(server: Server, count: int, rounds: int) -> list[float]:
    """NF-04 dan NF-06: balasan admin ke semua percakapan pada saat yang sama."""
    times: list[float] = []
    async with AsyncExitStack() as stack:
        customers = []
        for _ in range(count):
            customer = await stack.enter_async_context(
                server.customer("Mau bicara dengan admin")
            )
            await server.first_reply(customer)
            customers.append(customer)
        handoffs = await server.handoffs()
        for _ in range(rounds):
            times += await asyncio.gather(
                *(
                    server.reply(customer.socket, handoffs[customer.conversation_id])
                    for customer in customers
                )
            )
    return times


def show(name: str, times: list[float]) -> None:
    if len(times) < 2:
        print(f"{name}: hanya {len(times)} sampel, belum bisa dihitung")
        return
    p95 = quantiles(times, n=20)[-1]
    print(
        f"{name}: median {median(times):.2f} detik, p95 {p95:.2f} detik, "
        f"terlama {max(times):.2f} detik ({len(times)} sampel)"
    )


async def main(args: argparse.Namespace) -> None:
    url, store = args.url.rstrip("/"), args.store.rstrip("/")
    async with httpx2.AsyncClient(base_url=url, timeout=30) as http:
        server = Server(http, url, store)
        if args.email:
            await server.login(args.email, getpass("Kata sandi admin: "))
        try:
            if args.conversations:
                times = await measure_replies(server, args.conversations, args.rounds)
                show(f"Balasan admin, {args.conversations} percakapan terbuka", times)
            if args.answers:
                times, handed_off = await measure_answers(
                    server, args.answers, args.pause
                )
                show("Balasan AI", times)
                print(f"Dialihkan ke admin, tidak ikut dihitung: {handed_off}")
        finally:
            if args.email:
                await server.resolve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="alamat Sahut")
    parser.add_argument("--store", required=True, help="alamat toko, sebagai Origin")
    parser.add_argument("--email", help="akun admin, wajib untuk --conversations")
    parser.add_argument(
        "--answers", type=int, default=0, help="jumlah pertanyaan ke AI"
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=5,
        help="jarak antar pertanyaan dalam detik, minimal 60 dibagi RPM Gemini",
    )
    parser.add_argument(
        "--conversations", type=int, default=0, help="percakapan bersamaan"
    )
    parser.add_argument("--rounds", type=int, default=5, help="balasan per percakapan")
    arguments = parser.parse_args()
    if arguments.conversations and not arguments.email:
        parser.error("--conversations membutuhkan --email")
    sys.exit(asyncio.run(main(arguments)))
