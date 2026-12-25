import { afterEach, expect, mock, spyOn, test } from "bun:test";
import { ApiError, api, type HandoffItem } from "../../app/lib/api";

afterEach(() => mock.restore());
const signal = new AbortController().signal;

async function failure(status: number, message: string) {
  const error: unknown = await api.me(signal).catch((error) => error);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status, message });
}

test("respons sukses dengan bentuk salah menjadi 502", async () => {
  spyOn(globalThis, "fetch").mockResolvedValue(Response.json({ id: "a" }));
  await failure(502, "Server sedang bermasalah.");
});

test("pesan kesalahan server dipertahankan", async () => {
  const message = "Silakan masuk lebih dulu.";
  spyOn(globalThis, "fetch").mockResolvedValue(
    Response.json(
      { error: { code: "unauthorized", message } },
      { status: 401 },
    ),
  );
  await failure(401, message);
});

test("halaman HTML dari server memakai pesan umum", async () => {
  spyOn(globalThis, "fetch").mockResolvedValue(
    new Response("<h1>Gagal</h1>", {
      status: 500,
      headers: { "Content-Type": "text/html" },
    }),
  );
  await failure(500, "Server sedang bermasalah.");
});

test("jaringan putus menjadi status nol", async () => {
  spyOn(globalThis, "fetch").mockRejectedValue(new TypeError());
  await failure(0, "Server tidak bisa dihubungi. Periksa koneksi internet.");
});

test("pembatalan lewat signal meneruskan kesalahan asli", async () => {
  const controller = new AbortController();
  const reason = new DOMException("Batal", "AbortError");
  const fetch = spyOn(globalThis, "fetch").mockRejectedValue(reason);
  controller.abort(reason);
  await expect(api.me(controller.signal)).rejects.toBe(reason);
  expect(fetch.mock.calls[0]?.[1]?.signal).toBe(controller.signal);
});

test("dua halaman antrean digabung memakai cursor dan more dari halaman terakhir", async () => {
  const item: HandoffItem = {
    id: crypto.randomUUID(),
    conversation_id: crypto.randomUUID(),
    status: "waiting_admin",
    reason: "complaint",
    summary: null,
    summary_status: "pending",
    customer_message: "Jahitannya sobek.",
    needs_reply: true,
    waiting_since: "2026-12-23T10:00:00Z",
    created_at: "2026-12-23T10:00:00Z",
    resolved_at: null,
  };
  const second = {
    ...item,
    id: crypto.randomUUID(),
    conversation_id: crypto.randomUUID(),
  };
  const fetch = spyOn(globalThis, "fetch");
  const path = "/api/v1/admin/handoffs?status=open&limit=50";
  // Percakapan pertama dibalas di antara dua permintaan, jadi muncul lagi di akhir.
  const answered = { ...item, needs_reply: false, waiting_since: null };
  for (const next_cursor of [null, "YQ=="]) {
    fetch.mockClear();
    fetch
      .mockResolvedValueOnce(
        Response.json({ items: [item], next_cursor: "Yg==" }),
      )
      .mockResolvedValueOnce(
        Response.json({ items: [second, answered], next_cursor }),
      );
    expect(await api.handoffs("open", 2, signal)).toEqual({
      items: [second, answered],
      more: next_cursor !== null,
    });
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      path,
      `${path}&cursor=Yg%3D%3D`,
    ]);
  }
});
