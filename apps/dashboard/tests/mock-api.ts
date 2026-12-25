// Satu dunia per sesi agar test paralel tidak saling mengubah antrean.
import type { ServerWebSocket } from "bun";
import type {
  Handoff,
  HandoffItem,
  Message,
  Question,
  StoreDocument,
} from "../app/lib/api";
import { record } from "../app/lib/guard";

type World = {
  admin: { id: string; email: string };
  handoffs: Handoff[];
  documents: StoreDocument[];
  questions: Question[];
  sent: Map<string, Message>;
  clients: Set<ServerWebSocket<World>>;
  expired: boolean;
  offlineUntil: number;
};
const sessions = new Map<string, World>();
const minute = 60_000;
const day = 1440 * minute;
const iso = (time: number) => new Date(time).toISOString();
const notice =
  "Percakapan ini saya teruskan ke admin. Admin bekerja Senin–Sabtu, pukul 09.00–17.00 WIB. Buka lagi chat ini di browser yang sama untuk melihat balasannya.";

function append(
  h: Handoff,
  sender: Message["sender"],
  body: string,
  time = Date.now(),
  sources: string[] = [],
) {
  const message: Message = {
    id: crypto.randomUUID(),
    seq: h.messages.length + 1,
    sender,
    body,
    sources,
    created_at: iso(time),
  };
  h.messages.push(message);
  if (sender === "admin") {
    h.status = "admin_active";
    h.needs_reply = false;
    h.waiting_since = null;
  } else if (sender === "customer") {
    h.customer_message = body;
    h.needs_reply = true;
    h.waiting_since ??= message.created_at;
  }
  return message;
}

function handoff(
  reason: Handoff["reason"],
  body: string,
  time: number,
  summary: string | null = null,
) {
  const h: Handoff = {
    id: crypto.randomUUID(),
    conversation_id: crypto.randomUUID(),
    status: "waiting_admin",
    reason,
    summary,
    summary_status: summary ? "ready" : "pending",
    customer_message: body,
    needs_reply: true,
    waiting_since: iso(time),
    created_at: iso(time),
    resolved_at: null,
    messages: [],
  };
  if (reason === "complaint" && summary) {
    append(
      h,
      "customer",
      "Kemeja Linen Sore harganya berapa?",
      time - 2 * minute,
    );
    append(h, "ai", "Harga Kemeja Linen Sore Rp189.000.", time - minute, [
      "Katalog, Kemeja Linen Sore",
    ]);
  }
  append(h, "customer", body, time);
  append(h, "system", notice, time);
  return h;
}

function resolve(h: Handoff, time: number) {
  h.status = "resolved";
  h.needs_reply = false;
  h.waiting_since = null;
  h.resolved_at = iso(time);
  return { id: h.id, status: h.status, resolved_at: h.resolved_at };
}

function question(h: Handoff): Question {
  return {
    id: crypto.randomUUID(),
    customer_message: h.customer_message,
    handoff_id: h.id,
    reason: h.reason,
    created_at: h.created_at,
    status: "new",
    question: null,
    draft_answer: null,
    approved_answer: null,
    approved_at: null,
    is_active: false,
  };
}

const failed = "Pemrosesan gagal. Unggah ulang dokumennya.";

function document(
  type: StoreDocument["type"],
  title: string,
  filename: string,
  status: StoreDocument["status"],
  time: number,
  active: number | null = status === "active" ? 1 : null,
): StoreDocument {
  return {
    id: crypto.randomUUID(),
    type,
    title,
    filename,
    status,
    version_no: 1,
    created_at: iso(time),
    is_active: active !== null,
    active_version_no: active,
    error_message: status === "failed" ? failed : null,
  };
}

function createWorld(email: string) {
  const world: World = {
    admin: { id: crypto.randomUUID(), email },
    handoffs: [],
    documents: [],
    questions: [],
    sent: new Map(),
    clients: new Set(),
    expired: false,
    offlineUntil: 0,
  };
  const now = Date.now();
  if (email === "kosong@lemarisenja.test") return world;
  if (email === "ramai@lemarisenja.test") {
    for (let i = 1; i <= 60; i++) {
      const time = now - (61 - i) * minute;
      world.handoffs.push(
        handoff("order_specific", `Bagaimana status pesanan LS-${i}?`, time),
      );
      const done = handoff(
        "not_found",
        `Kapan produk ${i} tersedia lagi?`,
        time - day,
      );
      resolve(done, time);
      world.handoffs.push(done);
      world.questions.push(question(done));
    }
    return world;
  }

  const complaint = handoff(
    "complaint",
    "Yang kemarin saya terima jahitannya sobek di bagian bahu. Saya mau komplain.",
    now - 190 * minute,
    "Pelanggan menerima Kemeja Linen Sore dengan jahitan sobek di bagian bahu dan meminta penggantian.",
  );
  const order = handoff(
    "order_specific",
    "Pesanan LS-72 sudah dikirim?",
    now - day - 22 * minute,
    "Pelanggan menanyakan nomor resi pesanan LS-72.",
  );
  append(
    order,
    "admin",
    "Pesanannya sudah kami kirim.",
    now - day - 21 * minute,
  );
  append(order, "customer", "Boleh minta nomor resinya?", now - 22 * minute);
  const shop = handoff("not_found", "Ada toko fisiknya nggak?", now - 40_000);
  const skirt = handoff(
    "ai_unavailable",
    "Rok Plisket Kala muat pinggang 85 cm?",
    now - 540 * minute,
  );
  skirt.summary_status = "fallback";
  const human = handoff(
    "human_request",
    "Bisa bicara dengan admin?",
    now - 45 * minute,
    "Pelanggan ingin bicara langsung dengan admin.",
  );
  append(human, "admin", "Halo, ada yang bisa saya bantu?", now - 40 * minute);
  world.handoffs.push(complaint, order, shop, skirt, human);
  function completed(body: string, days: number, reply: string) {
    const time = now - days * day;
    const done = handoff("not_found", body, time - 10 * minute, body);
    append(done, "admin", reply, time - minute);
    resolve(done, time);
    world.handoffs.push(done);
    return question(done);
  }
  world.questions.push(
    question(shop),
    {
      ...completed(
        "Kapan Kemeja Linen Sore tersedia lagi?",
        1,
        "Stok baru tersedia pekan depan.",
      ),
      status: "draft",
      question: "Kapan stok Kemeja Linen Sore ditambah?",
      draft_answer: "Stok baru datang setiap awal bulan.",
    },
    {
      ...completed(
        "Kapan Rok Plisket Kala tersedia lagi?",
        3,
        "Stok baru tersedia pekan depan.",
      ),
      status: "approved",
      question: "Kapan stok Rok Plisket Kala ditambah?",
      approved_answer: "Stok Rok Plisket Kala ditambah setiap Senin.",
      approved_at: iso(now - 3 * day),
      is_active: true,
    },
    {
      id: crypto.randomUUID(),
      status: "approved",
      customer_message: "bisa dibungkus kado ga",
      handoff_id: null,
      reason: null,
      question: "Apakah bisa dibungkus kado?",
      draft_answer: null,
      approved_answer: "Bisa, tanpa biaya tambahan.",
      is_active: true,
      created_at: iso(now - 40 * day),
      approved_at: iso(now - 39 * day),
    },
    {
      ...completed(
        "Kalian jual sepatu juga?",
        5,
        "Kami hanya menjual pakaian.",
      ),
      status: "ignored",
    },
  );
  world.documents.push(
    document("faq", "FAQ Lemari Senja", "faq.md", "active", now - day),
    document(
      "policy",
      "Kebijakan Toko",
      "kebijakan.md",
      "active",
      now - 2 * day,
    ),
    document("catalog", "Katalog", "katalog.csv", "processing", now - 3 * day),
    document(
      "catalog",
      "Katalog Lama",
      "katalog-lama.csv",
      "failed",
      now - 4 * day,
    ),
    {
      ...document(
        "faq",
        "Panduan Ukuran",
        "ukuran-baru.md",
        "failed",
        now - 5 * day,
        1,
      ),
      version_no: 2,
    },
    document(
      "policy",
      "Kebijakan Promo",
      "promo.md",
      "active",
      now - 6 * day,
      null,
    ),
  );
  return world;
}

function error(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status });
}
const invalid = () =>
  error(422, "validation_error", "Isi permintaan tidak sesuai.");
const missing = () => error(404, "not_found", "Data tidak ditemukan.");
const conflict = (message: string) => error(409, "invalid_state", message);
const processing = () =>
  conflict("Dokumen ini masih diproses. Tunggu sampai selesai.");
const empty = () => new Response(null, { status: 204 });
const cookie = (token: string) => ({
  "Set-Cookie": `sahut_session=${token}; HttpOnly; SameSite=Strict; Path=/${token ? "" : "; Max-Age=0"}`,
});

function login(token: string, data: unknown) {
  if (
    !record(data) ||
    typeof data.email !== "string" ||
    typeof data.password !== "string"
  )
    return invalid();
  if (data.password === "salah")
    return error(401, "unauthorized", "Email atau kata sandi salah.");
  const previous = sessions.get(token);
  const world =
    previous?.expired && previous.admin.email === data.email
      ? previous
      : createWorld(data.email);
  world.expired = false;
  if (previous) {
    sessions.delete(token);
    disconnect(previous);
  }
  const next = crypto.randomUUID();
  sessions.set(next, world);
  return Response.json(world.admin, { headers: cookie(next) });
}

function disconnect(world: World) {
  for (const client of world.clients) client.close(1012);
  world.clients.clear();
}

function emit(world: World, type: string, data: unknown, h?: Handoff) {
  const event = JSON.stringify({
    type,
    conversation_id: h?.conversation_id,
    data,
  });
  for (const client of world.clients) client.send(event);
}

function page<T extends { id: string }>(
  rows: T[],
  params: URLSearchParams,
  defaultLimit = 50,
) {
  const limit = Number(params.get("limit") ?? defaultLimit);
  const cursor = params.get("cursor");
  const start =
    cursor === null ? 0 : rows.findIndex((row) => row.id === cursor) + 1;
  if (
    !Number.isInteger(limit) ||
    limit < 1 ||
    limit > 50 ||
    (cursor !== null && !start)
  )
    return invalid();
  const items = rows.slice(start, start + limit);
  return Response.json({
    items,
    next_cursor: start + limit < rows.length ? items.at(-1)?.id : null,
  });
}

function item({ messages: _, ...fields }: Handoff): HandoffItem {
  return fields;
}

function queue(world: World, params: URLSearchParams) {
  const status = params.get("status") ?? "open";
  if (status !== "resolved" && status !== "open") return invalid();
  const resolved = status === "resolved";
  const rows = world.handoffs
    .filter((h) => (h.status === "resolved") === resolved)
    .map(item);
  rows.sort((a, b) =>
    resolved
      ? (b.resolved_at ?? "").localeCompare(a.resolved_at ?? "")
      : (a.waiting_since ?? "Z").localeCompare(b.waiting_since ?? "Z"),
  );
  return page(rows, params);
}

function change(world: World, h: Handoff, action: string, data: unknown) {
  if (!record(data)) return invalid();
  if (action === "resolve") {
    const last = data.last_seq;
    if (typeof last !== "number" || !Number.isSafeInteger(last))
      return invalid();
    if (h.messages.some((m) => m.sender === "customer" && m.seq > last))
      return error(
        409,
        "invalid_state",
        "Ada pesan baru dari pelanggan. Baca dulu sebelum menandai selesai.",
      );
    const result = resolve(h, Date.now());
    emit(world, "conversation.status_changed", result, h);
    return Response.json(result);
  }
  if (
    typeof data.client_message_id !== "string" ||
    typeof data.body !== "string"
  )
    return invalid();
  const key = `${h.id}:${data.client_message_id}`;
  let message = world.sent.get(key);
  if (!message) {
    if (h.status === "resolved")
      return error(
        409,
        "invalid_state",
        "Percakapan ini sudah ditandai selesai.",
      );
    const body = data.body.trim();
    if (!body)
      return error(422, "validation_error", "Balasan tidak boleh kosong.");
    if ([...body].length > 2000)
      return error(422, "message_too_long", "Balasan maksimal 2000 karakter.");
    message = append(h, "admin", body);
    world.sent.set(key, message);
    emit(world, "message.created", message, h);
  }
  return Response.json({ message }, { status: 201 });
}

function mask(text: string) {
  return text
    .trim()
    .replace(/[\w.+%-]+@(?:[\w-]+\.)+[a-zA-Z]{2,}\b/g, "[email disamarkan]");
}

function saveDraft(q: Question, data: unknown) {
  if (
    !record(data) ||
    typeof data.question !== "string" ||
    typeof data.answer !== "string"
  )
    return invalid();
  const question = mask(data.question);
  const answer = mask(data.answer);
  if (!question || !answer)
    return error(
      422,
      "validation_error",
      "Isi pertanyaan dan jawabannya lebih dulu.",
    );
  if ([...answer].length > 1500)
    return error(
      422,
      "message_too_long",
      "Jawabannya terlalu panjang untuk dibaca AI sekaligus. Ringkas dulu.",
    );
  if (q.status === "ignored")
    return conflict("Kembalikan dulu pertanyaan ini sebelum menulis jawaban.");
  q.question = question;
  q.draft_answer = answer;
  if (q.status === "new") q.status = "draft";
  return Response.json(q);
}

function changeQuestion(q: Question, action: string, data: unknown) {
  switch (action) {
    case "approve":
      if (q.status === "ignored" || !q.draft_answer)
        return conflict("Belum ada draf yang bisa disetujui.");
      if (!record(data)) return invalid();
      if (data.question !== q.question || data.answer !== q.draft_answer)
        return conflict(
          "Draf yang tersimpan berbeda dari yang kamu lihat. Periksa lagi, lalu setujui.",
        );
      if (q.draft_answer.includes("gagal diproses"))
        return error(
          500,
          "internal_error",
          "Jawaban belum dipakai AI karena gagal diproses. Drafnya tetap tersimpan, jadi coba setujui lagi.",
        );
      q.approved_answer = q.draft_answer;
      q.draft_answer = null;
      q.approved_at = iso(Date.now());
      q.status = "approved";
      q.is_active = true;
      break;
    case "ignore":
      if (q.status !== "new" && q.status !== "draft")
        return conflict(
          "Hanya pertanyaan yang belum disetujui yang bisa diabaikan.",
        );
      q.status = "ignored";
      break;
    case "restore":
      if (q.status !== "ignored")
        return conflict("Pertanyaan ini tidak sedang diabaikan.");
      q.status = q.draft_answer ? "draft" : "new";
      break;
    case "deactivate":
      if (!q.is_active) return conflict("Jawaban ini sudah tidak dipakai AI.");
      q.is_active = false;
      break;
    default:
      return missing();
  }
  return Response.json(q);
}

async function upload(world: World, req: Request, previous?: StoreDocument) {
  const form = await req.formData().catch(() => null);
  if (!form) return invalid();
  if (form.get("is_fictional") !== "true")
    return error(
      422,
      "validation_error",
      "Nyatakan dulu bahwa isi dokumen ini fiktif.",
    );
  const file = form.get("file");
  const type = previous?.type ?? form.get("type");
  if (!(file instanceof File)) return invalid();
  if (type !== "catalog" && type !== "faq" && type !== "policy")
    return invalid();
  const catalog = type === "catalog";
  if (!(catalog ? /\.csv$/i : /\.(md|txt)$/i).test(file.name))
    return error(
      422,
      "invalid_document",
      catalog
        ? "Format dokumen harus .csv."
        : "Format dokumen harus .md atau .txt.",
    );
  if (file.name.includes("rusak"))
    return error(
      422,
      "invalid_document",
      catalog
        ? "Baris 3: nilai wajib harga kosong."
        : "Gunakan # untuk judul dan ## untuk setiap bagian.",
    );
  if (previous?.status === "processing") return processing();
  const doc =
    previous ??
    document(
      type,
      file.name.replace(/\.[^.]+$/, ""),
      file.name,
      "processing",
      Date.now(),
    );
  if (previous) {
    doc.version_no++;
    doc.filename = file.name;
    doc.created_at = iso(Date.now());
    doc.status = "processing";
    doc.error_message = null;
  } else world.documents.unshift(doc);
  setTimeout(() => {
    if (file.name.includes("gagal")) {
      doc.status = "failed";
      doc.error_message = failed;
    } else {
      doc.status = "active";
      doc.is_active = true;
      doc.active_version_no = doc.version_no;
    }
    emit(world, "document.status_changed", doc);
  }, 1500);
  return Response.json(doc, { status: 202 });
}

async function mock(
  world: World,
  req: Request,
  { pathname, searchParams }: URL,
) {
  const h = world.handoffs.find(
    (row) => row.id === searchParams.get("handoff"),
  );
  if (req.method === "GET" && pathname === "/mock/replies")
    return h
      ? Response.json(h.messages.filter((m) => m.sender === "admin").length)
      : missing();
  if (req.method !== "POST") return missing();
  switch (pathname) {
    case "/mock/drop": {
      const seconds = Number(searchParams.get("seconds"));
      if (!Number.isFinite(seconds) || seconds < 0) return invalid();
      world.offlineUntil = Date.now() + seconds * 1000;
      disconnect(world);
      break;
    }
    case "/mock/expire":
      world.expired = true;
      disconnect(world);
      break;
    case "/mock/handoff":
    case "/mock/question": {
      const reason = pathname === "/mock/question" ? "not_found" : "complaint";
      const created = handoff(reason, await req.text(), Date.now());
      world.handoffs.push(created);
      emit(world, "handoff.created", item(created), created);
      if (reason === "not_found") {
        const q = question(created);
        world.questions.unshift(q);
        emit(
          world,
          "failed_question.created",
          { failed_question_id: q.id, handoff_id: created.id, reason },
          created,
        );
      }
      break;
    }
    case "/mock/message":
      if (!h) return missing();
      emit(
        world,
        "message.created",
        append(h, "customer", await req.text()),
        h,
      );
      break;
    case "/mock/summary":
      if (!h) return missing();
      h.summary = (await req.text()) || null;
      h.summary_status = h.summary ? "ready" : "fallback";
      emit(world, "handoff.summary_updated", item(h), h);
      break;
    default:
      return missing();
  }
  return empty();
}

const dist = new URL("../build/client/", import.meta.url);
const admin = "/api/v1/admin";
Bun.serve<World>({
  port: 5176,
  async fetch(req, server) {
    const url = new URL(req.url);
    const path = url.pathname;
    const get = req.method === "GET",
      post = req.method === "POST";
    if (get && path === "/healthz") return Response.json({ status: "ok" });
    if (
      !path.startsWith(`${admin}/`) &&
      !path.startsWith("/mock/") &&
      path !== "/ws/admin"
    ) {
      if (!get) return missing();
      const file = Bun.file(new URL(`.${path}`, dist));
      return new Response(
        !path.endsWith("/") && (await file.exists())
          ? file
          : Bun.file(new URL("index.html", dist)),
      );
    }
    const token =
      req.headers
        .get("cookie")
        ?.match(/(?:^|;\s*)sahut_session=([^;]+)/)?.[1] ?? "";
    if (post && path === `${admin}/login`)
      return login(token, await req.json().catch(() => null));
    const world = sessions.get(token);
    if (!world || world.expired)
      return error(401, "unauthorized", "Silakan masuk lebih dulu.");
    if (path === "/ws/admin") {
      if (world.offlineUntil > Date.now())
        return error(503, "internal_error", "Koneksi terputus.");
      if (server.upgrade(req, { data: world })) return;
      return invalid();
    }
    if (path.startsWith("/mock/")) return mock(world, req, url);
    const route = path.slice(admin.length);
    if (get && route === "/me") return Response.json(world.admin);
    if (post && route === "/logout") {
      sessions.delete(token);
      disconnect(world);
      return new Response(null, { status: 204, headers: cookie("") });
    }
    if (route === "/documents") {
      if (get) return page(world.documents, url.searchParams);
      if (post) return upload(world, req);
    }
    const doc = route.match(/^\/documents\/([^/]+)\/(versions|deactivate)$/);
    if (post && doc) {
      const row = world.documents.find((d) => d.id === doc[1]);
      if (!row) return error(404, "not_found", "Dokumen tidak ditemukan.");
      if (doc[2] === "versions") return upload(world, req, row);
      if (row.status === "processing") return processing();
      if (!row.is_active)
        return conflict("Dokumen ini sudah tidak dipakai AI.");
      row.is_active = false;
      row.active_version_no = null;
      return Response.json(row);
    }
    if (get && route === "/failed-questions") {
      const status = url.searchParams.get("status") ?? "new";
      if (!["new", "draft", "approved", "ignored"].includes(status))
        return error(
          422,
          "validation_error",
          "Isi permintaan tidak sesuai: status.",
        );
      const rows = world.questions.filter((q) => q.status === status);
      rows.sort((a, b) => b.created_at.localeCompare(a.created_at));
      return page(rows, url.searchParams, 20);
    }
    const target = route.match(/^\/failed-questions\/([^/]+)(?:\/([^/]+))?$/);
    if (target) {
      const q = world.questions.find((row) => row.id === target[1]);
      if (!q) return error(404, "not_found", "Pertanyaan tidak ditemukan.");
      const action = target[2];
      if (get && !action) return Response.json(q);
      if (req.method === "PUT" && action === "draft")
        return saveDraft(q, await req.json().catch(() => null));
      if (post && action)
        return changeQuestion(q, action, await req.json().catch(() => null));
    }
    if (get && route === "/handoffs") return queue(world, url.searchParams);
    const match = route.match(/^\/handoffs\/([^/]+)(?:\/(messages|resolve))?$/);
    if (!match) return missing();
    const h = world.handoffs.find((row) => row.id === match[1]);
    if (!h) return missing();
    if (get && !match[2]) return Response.json(h);
    if (post && match[2])
      return change(world, h, match[2], await req.json().catch(() => null));
    return missing();
  },
  websocket: {
    open(ws) {
      ws.data.clients.add(ws);
    },
    message() {},
    close(ws) {
      ws.data.clients.delete(ws);
    },
  },
});
