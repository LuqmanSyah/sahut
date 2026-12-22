// Kata kunci demo: admin, gangguan, batas, proses, gagal, hilang, putus,
// lama, diam, balas, selesai, html. Gunakan "balas" setelah pengalihan.
// API di port 8100. Halaman toko di http://localhost:5174, dan halaman HTML
// kosong untuk test di /polos. Halaman harus disajikan server sungguhan, karena
// Chrome menolak akses ke localhost dari halaman tiruan Playwright.
import type { ServerWebSocket } from "bun";
import { type Message, record, type Status } from "../src/api";

const origin = "http://localhost:5174";
const headers = {
  "Access-Control-Allow-Origin": origin,
  "Access-Control-Allow-Headers": "Authorization, Content-Type",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Expose-Headers": "Retry-After",
};
const business_hours = {
  label: "Senin–Sabtu, pukul 09.00–17.00 WIB",
  is_open: false,
};
const config = {
  greeting: "Halo! Saya asisten AI Lemari Senja. Ada yang bisa saya bantu?",
  notice:
    "Lemari Senja adalah toko fiktif untuk demo. Jangan memasukkan data pribadi di chat ini.",
  example_questions: [
    "Berapa harga Kemeja Linen Sore?",
    "Bagaimana cara menukar ukuran?",
    "Berapa lama pengiriman ke luar Pulau Jawa?",
  ],
  message_max_chars: 500,
  business_hours,
};
type Session = {
  conversation?: Conversation;
  deadline?: ReturnType<typeof setTimeout>;
};
type Peer = ServerWebSocket<Session>;
type Conversation = {
  id: string;
  token: string;
  status: Status;
  messages: Message[];
  clients: Set<Peer>;
  sent: Map<string, Message>;
  offlineUntil: number;
  busy: boolean;
};
const conversations = new Map<string, Conversation>();
const starts = new Map<string, Conversation>();
const attempts = new Set<string>();

function json(value: unknown, status = 200) {
  return Response.json(value, { status, headers });
}
function error(
  status: number,
  code: string,
  message: string,
  retry_after?: number,
) {
  return Response.json(
    { error: { code, message, retry_after } },
    {
      status,
      headers: {
        ...headers,
        ...(retry_after ? { "Retry-After": String(retry_after) } : {}),
      },
    },
  );
}
const unauthorized = () =>
  error(401, "unauthorized", "Percakapan tidak tersedia.");
const unavailable = () =>
  error(503, "internal_error", "Terjadi kesalahan di server.");
const invalid = () =>
  error(422, "validation_error", "Isi permintaan tidak sesuai.");
function emit(c: Conversation, type: string, data: unknown) {
  for (const peer of c.clients)
    peer.send(JSON.stringify({ type, conversation_id: c.id, data }));
}
function change(c: Conversation, status: Status) {
  c.status = status;
  emit(c, "conversation.status_changed", {
    status,
    business_hours: status === "waiting_admin" ? business_hours : undefined,
  });
}
function append(
  c: Conversation,
  sender: Message["sender"],
  body: string,
  sources: string[] = [],
) {
  const message: Message = {
    id: crypto.randomUUID(),
    seq: c.messages.length + 1,
    sender,
    body,
    sources,
    created_at: new Date().toISOString(),
  };
  c.messages.push(message);
  emit(c, "message.created", message);
  return message;
}
function reply(c: Conversation, words: Set<string>) {
  if (c.status === "resolved") change(c, "ai_active");
  if (c.status !== "ai_active") {
    if (words.has("selesai")) change(c, "resolved");
    else if (words.has("balas"))
      setTimeout(() => {
        append(
          c,
          "admin",
          "Halo, saya admin Lemari Senja. Saya bantu cek ukurannya.",
        );
        change(c, "admin_active");
      }, 600);
    return;
  }
  c.busy = true;
  emit(c, "ai.typing", { is_typing: true });
  if (words.has("putus")) {
    c.offlineUntil = Date.now() + 6000;
    for (const peer of c.clients) peer.close(1012);
  }
  setTimeout(
    () => {
      c.busy = false;
      emit(c, "ai.typing", { is_typing: false });
      if (words.has("diam")) return;
      if (words.has("admin") || words.has("gangguan")) {
        const prefix = words.has("gangguan")
          ? "Asisten AI sedang tidak tersedia. "
          : "";
        append(
          c,
          "system",
          prefix +
            "Percakapan ini saya teruskan ke admin. Admin bekerja " +
            business_hours.label +
            ". Saat ini admin sedang di luar jam kerja. Buka lagi chat ini di browser yang sama untuk melihat balasannya.",
        );
        change(c, "waiting_admin");
      } else if (words.has("selesai")) change(c, "resolved");
      else if (words.has("html"))
        append(c, "ai", "<img src=x onerror=alert(1)> **tebal**");
      else if (words.has("pengiriman"))
        append(c, "ai", "Pengiriman ke luar Pulau Jawa membutuhkan 4–8 hari.", [
          "Pengiriman",
        ]);
      else if (words.has("menukar"))
        append(
          c,
          "ai",
          "Ajukan penukaran ukuran dalam 7 hari setelah barang diterima.",
          ["Penukaran ukuran"],
        );
      else
        append(c, "ai", "Harga Kemeja Linen Sore Rp189.000.", [
          "Katalog",
          "Kemeja Linen Sore",
        ]);
    },
    words.has("lama") ? 4000 : 600,
  );
}
function post(data: unknown, existing?: Conversation) {
  if (
    !record(data) ||
    typeof data.body !== "string" ||
    typeof data.client_message_id !== "string" ||
    !/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(data.client_message_id)
  )
    return invalid();
  const id = data.client_message_id;
  const text = data.body.trim();
  if (!text) return error(422, "validation_error", "Pesan tidak boleh kosong.");
  if ([...text].length > 500)
    return error(422, "message_too_long", "Pesan maksimal 500 karakter.");
  const body = text.replace(
    /[\w.+%-]+@[\w.-]+\.[a-z]{2,}/gi,
    "[email disamarkan]",
  );
  const words = new Set(body.toLowerCase().split(/\W+/));
  if (words.has("batas"))
    return error(
      429,
      "rate_limited",
      "Terlalu banyak pesan. Coba lagi dalam 5 detik.",
      5,
    );
  const first = !attempts.has(id);
  attempts.add(id);
  if (first && words.has("gagal")) return unavailable();
  const c: Conversation = existing ??
    starts.get(id) ?? {
      id: crypto.randomUUID(),
      token: "",
      status: "ai_active",
      messages: [],
      clients: new Set(),
      sent: new Map(),
      offlineUntil: 0,
      busy: false,
    };
  let message = c.sent.get(id);
  if (!message) {
    if (words.has("proses") || c.busy)
      return error(
        409,
        "message_in_progress",
        "Pesan sebelumnya masih diproses.",
      );
    message = append(c, "customer", body);
    c.sent.set(id, message);
    reply(c, words);
  }
  if (!existing) {
    starts.set(id, c);
    conversations.delete(c.token);
    c.token = crypto.randomUUID();
    conversations.set(c.token, c);
  }
  if (first && words.has("hilang")) return unavailable();
  return existing
    ? json({ message }, 202)
    : json(
        { conversation_id: c.id, status: c.status, token: c.token, message },
        201,
      );
}

Bun.serve<Session>({
  port: 8100,
  async fetch(req, server) {
    const url = new URL(req.url),
      path = url.pathname;
    if (path === "/healthz") return json({ status: "ok" });
    if (path === "/__test/messages" && req.method === "POST") {
      const data: unknown = await req.json().catch(() => null);
      if (
        !record(data) ||
        typeof data.token !== "string" ||
        typeof data.body !== "string"
      )
        return invalid();
      const c = conversations.get(data.token);
      if (!c) return unauthorized();
      const sender = data.sender;
      if (
        sender !== "admin" &&
        sender !== "ai" &&
        sender !== "system" &&
        sender !== "customer"
      )
        return invalid();
      const message = append(c, sender, data.body);
      if (sender === "admin") change(c, "admin_active");
      return json({ message });
    }
    const from = req.headers.get("origin");
    if (
      from !== origin &&
      (from || req.method !== "GET" || path === "/ws/widget")
    )
      return error(403, "origin_not_allowed", "Origin tidak terdaftar.");
    if (req.method === "OPTIONS")
      return new Response(null, { status: 204, headers });
    if (path === "/ws/widget" && server.upgrade(req, { data: {} })) return;
    if (path === "/api/v1/widget/config" && req.method === "GET")
      return json(config);
    const c = conversations.get(
      req.headers.get("authorization")?.match(/^Bearer (.+)$/i)?.[1] ?? "",
    );
    if (path === "/api/v1/widget/conversation" && req.method === "GET") {
      if (!c) return unauthorized();
      const seq = Number(url.searchParams.get("after_seq"));
      if (!Number.isInteger(seq) || seq < 0 || seq > 2147483647)
        return invalid();
      return json({
        conversation_id: c.id,
        status: c.status,
        business_hours,
        messages: c.messages.filter((m) => m.seq > seq),
      });
    }
    if (req.method === "POST") {
      const data: unknown = await req.json().catch(() => null);
      if (path === "/api/v1/widget/conversations") return post(data);
      if (path === "/api/v1/widget/conversation/messages")
        return c ? post(data, c) : unauthorized();
    }
    return error(404, "not_found", "Data tidak ditemukan.");
  },
  websocket: {
    open(ws) {
      ws.data.deadline = setTimeout(() => ws.close(4401), 5000);
    },
    message(ws, raw) {
      if (ws.data.conversation) return;
      clearTimeout(ws.data.deadline);
      let auth: unknown;
      try {
        auth = JSON.parse(raw.toString());
      } catch {
        ws.close(4401);
        return;
      }
      const c =
        record(auth) && auth.type === "auth" && typeof auth.token === "string"
          ? conversations.get(auth.token)
          : undefined;
      if (!c) {
        ws.close(4401);
        return;
      }
      if (c.offlineUntil > Date.now()) {
        ws.close(1012);
        return;
      }
      ws.data.conversation = c;
      c.clients.add(ws);
      ws.send(
        JSON.stringify({
          type: "auth.ok",
          conversation_id: c.id,
          data: { status: c.status, last_seq: c.messages.length },
        }),
      );
    },
    close(ws) {
      clearTimeout(ws.data.deadline);
      ws.data.conversation?.clients.delete(ws);
    },
  },
});

const dist = new URL("../dist/", import.meta.url);
const plain = `<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Toko fiktif</title><script src="/widget.js" data-api-url="http://localhost:8100" async></script></head><body></body></html>`;

Bun.serve({
  port: 5174,
  async fetch(req) {
    const { pathname } = new URL(req.url);
    const html = { headers: { "Content-Type": "text/html; charset=utf-8" } };
    if (pathname === "/polos") return new Response(plain, html);
    if (pathname === "/") {
      const page = await Bun.file(new URL("index.html", dist)).text();
      return new Response(
        page.replace("localhost:8000", "localhost:8100"),
        html,
      );
    }
    const file = Bun.file(new URL(`.${pathname}`, dist));
    return (await file.exists())
      ? new Response(file)
      : new Response(null, { status: 404 });
  },
});
