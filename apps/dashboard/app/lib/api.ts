import {
  count,
  flag,
  type Guard,
  type Infer,
  list,
  nullable,
  object,
  oneOf,
  record,
  text,
} from "./guard";

const reason = oneOf(
  "human_request",
  "complaint",
  "order_specific",
  "ai_unavailable",
  "not_found",
  "conflicting_sources",
  "unverified_answer",
);
const message = object({
  id: text,
  seq: count,
  sender: oneOf("customer", "ai", "admin", "system"),
  body: text,
  sources: list(text),
  created_at: text,
});
const handoffFields = {
  id: text,
  conversation_id: text,
  status: oneOf("waiting_admin", "admin_active", "resolved"),
  reason,
  summary: nullable(text),
  summary_status: oneOf("pending", "ready", "fallback"),
  customer_message: text,
  needs_reply: flag,
  waiting_since: nullable(text),
  created_at: text,
  resolved_at: nullable(text),
};
const handoffItem = object(handoffFields);
const handoff = object({ ...handoffFields, messages: list(message) });
const storeDocument = object({
  id: text,
  type: oneOf("faq", "catalog", "policy"),
  title: text,
  is_active: flag,
  filename: text,
  version_no: count,
  status: oneOf("processing", "active", "replaced", "failed"),
  error_message: nullable(text),
  active_version_no: nullable(count),
  created_at: text,
});
const question = object({
  id: text,
  status: oneOf("new", "draft", "approved", "ignored"),
  customer_message: text,
  handoff_id: nullable(text),
  reason: nullable(reason),
  question: nullable(text),
  draft_answer: nullable(text),
  approved_answer: nullable(text),
  is_active: flag,
  created_at: text,
  approved_at: nullable(text),
});
const admin = object({ id: text, email: text });

type Draft = { question: string; answer: string };
export type Reason = Infer<typeof reason>;
export type Message = Infer<typeof message>;
export type HandoffItem = Infer<typeof handoffItem>;
export type Handoff = Infer<typeof handoff>;
export type StoreDocument = Infer<typeof storeDocument>;
export type Question = Infer<typeof question>;

const page = <T>(item: Guard<T>) =>
  object({ items: list(item), next_cursor: nullable(text) });
const none = (value: unknown): value is null => value === null;
const sent = object({ message });
const resolved = object({ id: text, resolved_at: text });

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const UNREACHABLE = "Server tidak bisa dihubungi. Periksa koneksi internet.";
const BROKEN = "Server sedang bermasalah.";

async function request<T>(
  path: string,
  valid: Guard<T>,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/admin${path}`, init);
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError(0, UNREACHABLE);
  }
  const body: unknown =
    response.status === 204 ? null : await response.json().catch(() => null);
  if (response.ok && valid(body)) return body;
  const reported =
    record(body) && record(body.error) && typeof body.error.message === "string"
      ? body.error.message
      : BROKEN;
  throw new ApiError(response.ok ? 502 : response.status, reported);
}

function post<T>(
  path: string,
  valid: Guard<T>,
  body?: unknown,
  method = "POST",
) {
  return request(path, valid, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const PAGE_SIZE = 50;

/** Ambil halaman pertama sampai `pages`, agar "Muat lagi" bertahan saat data dimuat ulang. */
async function pages<T extends { id: string }>(
  path: string,
  item: Guard<T>,
  pages: number,
  signal: AbortSignal,
) {
  const items = new Map<string, T>();
  let cursor: string | null = null;
  for (let number = 0; number < pages; number++) {
    const url: string = `${path}limit=${PAGE_SIZE}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`;
    const data = await request(url, page(item), { signal });
    for (const row of data.items) {
      // Baris yang pindah urutan di antara dua permintaan bisa terkirim dua kali.
      items.delete(row.id);
      items.set(row.id, row);
    }
    cursor = data.next_cursor;
    if (!cursor) break;
  }
  return { items: [...items.values()], more: cursor !== null };
}

export const api = {
  login: (email: string, password: string) =>
    post("/login", admin, { email, password }),
  logout: () => post("/logout", none),
  me: (signal: AbortSignal) => request("/me", admin, { signal }),
  handoffs: (
    status: "open" | "resolved",
    amount: number,
    signal: AbortSignal,
  ) => pages(`/handoffs?status=${status}&`, handoffItem, amount, signal),
  handoff: (id: string, signal: AbortSignal) =>
    request(`/handoffs/${encodeURIComponent(id)}`, handoff, { signal }),
  reply: (id: string, body: string, clientMessageId: string) =>
    post(`/handoffs/${encodeURIComponent(id)}/messages`, sent, {
      client_message_id: clientMessageId,
      body,
    }),
  resolve: (id: string, lastSeq: number) =>
    post(`/handoffs/${encodeURIComponent(id)}/resolve`, resolved, {
      last_seq: lastSeq,
    }),
  documents: (amount: number, signal: AbortSignal) =>
    pages("/documents?", storeDocument, amount, signal),
  /** Tanpa ID menjadi dokumen baru. Dengan ID menjadi versi penggantinya. */
  upload: (form: FormData, id?: string) =>
    request(
      id ? `/documents/${encodeURIComponent(id)}/versions` : "/documents",
      storeDocument,
      { method: "POST", body: form },
    ),
  deactivate: (id: string) =>
    post(`/documents/${encodeURIComponent(id)}/deactivate`, storeDocument),
  questions: (
    status: Question["status"],
    amount: number,
    signal: AbortSignal,
  ) => pages(`/failed-questions?status=${status}&`, question, amount, signal),
  question: (id: string, signal: AbortSignal) =>
    request(`/failed-questions/${encodeURIComponent(id)}`, question, {
      signal,
    }),
  saveDraft: (id: string, draft: Draft) =>
    post(
      `/failed-questions/${encodeURIComponent(id)}/draft`,
      question,
      draft,
      "PUT",
    ),
  /** `draft` adalah yang dilihat admin. Server menolak jika isinya sudah berubah. */
  approve: (id: string, draft: Draft) =>
    post(
      `/failed-questions/${encodeURIComponent(id)}/approve`,
      question,
      draft,
    ),
  changeQuestion: (id: string, action: "ignore" | "restore" | "deactivate") =>
    post(`/failed-questions/${encodeURIComponent(id)}/${action}`, question),
};
