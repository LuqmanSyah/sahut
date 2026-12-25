import type { Config, Hours, Input, Message, Status } from "./api";

export const labels = {
  ai: "Asisten AI",
  admin: "Admin",
  customer: "Anda",
  system: "Pemberitahuan",
};
export const statuses = {
  ai_active: "Dilayani Asisten AI",
  waiting_admin: "Menunggu admin",
  admin_active: "Dilayani admin",
  resolved:
    "Percakapan selesai. Kirim pesan untuk bertanya lagi ke Asisten AI.",
};
export const loadingError = "Chat sedang tidak bisa dimuat.";
export const typingLabel = "AI sedang mengetik";
export const reconnectLabel = "Menyambungkan ulang...";
const missing = "Balasan belum diterima. Coba kirim pesan lagi.";
const unsent = "Gagal terkirim";
export type State = {
  open: boolean;
  phase: "idle" | "loading" | "ready" | "error";
  config?: Config;
  hours?: Hours;
  status: Status;
  draft: string;
  pending?: Input;
  failed: Input[];
  messages: Message[];
  held: Message[];
  lastRead: number;
  stopped: number;
  remaining: number;
  error: string;
  announcement: string;
  reconnecting: boolean;
};
export const initial: State = {
  open: false,
  phase: "idle",
  status: "ai_active",
  draft: "",
  failed: [],
  messages: [],
  held: [],
  lastRead: 0,
  stopped: 0,
  remaining: 0,
  error: "",
  announcement: "",
  reconnecting: false,
};

export function lengthOf(text: string) {
  return [...text.trim()].length;
}
export function countdown(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  if (seconds < 60) return `${seconds} detik`;
  if (seconds < 3600) return `${minutes} menit ${seconds % 60} detik`;
  return `${Math.floor(minutes / 60)} jam ${minutes % 60} menit`;
}
export function unread(s: State) {
  return s.messages.filter((m) => m.sender !== "customer" && m.seq > s.lastRead)
    .length;
}
export function lastSeq(s: State) {
  return s.messages.at(-1)?.seq ?? 0;
}
export function typing(s: State) {
  if (s.pending) return s.status === "ai_active" || s.status === "resolved";
  const last = s.messages.at(-1);
  return (
    s.status === "ai_active" &&
    last?.sender === "customer" &&
    last.seq !== s.stopped
  );
}
export function blocked(s: State) {
  return s.phase !== "ready" || !!s.pending || typing(s) || s.remaining > 0;
}
export function tooLong(s: State) {
  const n = lengthOf(s.draft),
    max = s.config?.message_max_chars;
  return max && n > max
    ? `Pesan terlalu panjang: ${n} dari maksimal ${max} karakter.`
    : "";
}
export function sources(m: Message) {
  return m.sources.length ? `Sumber: ${m.sources.join("; ")}` : "";
}

export function merge(messages: Message[], incoming: Message[]) {
  const bySeq = new Map(messages.map((m) => [m.seq, m]));
  for (const m of incoming) if (!bySeq.has(m.seq)) bySeq.set(m.seq, m);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}
type Action =
  | { type: "patch"; values: Partial<State> }
  | { type: "receive"; messages: Message[]; history?: boolean }
  | { type: "send"; input: Input; keepDraft: boolean }
  | { type: "sent"; message: Message; status?: Status }
  | { type: "reject"; status: number; message: string; seconds?: number }
  | { type: "timeout" }
  | { type: "tick"; remaining: number };

// Balasan POST bisa hilang padahal pesannya tersimpan, misalnya saat sinyal putus.
// Jika pesan itu lalu datang dari server, satu tanda gagal dengan isi sama dibuang.
export function reduce(s: State, a: Action): State {
  const next = step(s, a);
  const known = new Set(s.messages.map((m) => m.seq));
  if (a.type === "sent") known.add(a.message.seq);
  const failed = [...next.failed];
  for (const { sender, seq, body } of next.messages) {
    if (sender !== "customer" || known.has(seq)) continue;
    const index = failed.findIndex((m) => m.body.trim() === body);
    if (index >= 0) failed.splice(index, 1);
  }
  if (failed.length === next.failed.length) return next;
  const error = next.error === unsent && !failed.length ? "" : next.error;
  return { ...next, failed, error };
}

function step(s: State, a: Action): State {
  switch (a.type) {
    case "patch":
      return { ...s, ...a.values };
    case "receive": {
      const hold = (m: Message) => !!s.pending && m.sender === "customer";
      const messages = merge(
        s.messages,
        a.messages.filter((m) => !hold(m)),
      );
      const held = merge(s.held, a.messages.filter(hold));
      const seen = new Set(s.messages.map((m) => m.seq));
      const replies = messages.filter(
        (m) => !seen.has(m.seq) && m.sender !== "customer",
      );
      const announcement = a.history
        ? ""
        : replies
            .map((m) => `${labels[m.sender]}: ${m.body} ${sources(m)}`.trim())
            .join("\n");
      return {
        ...s,
        messages,
        held,
        announcement: announcement || s.announcement,
        error: replies.length && s.error === missing ? "" : s.error,
      };
    }
    case "send":
      return {
        ...s,
        pending: a.input,
        failed: s.failed.filter(
          (m) => m.client_message_id !== a.input.client_message_id,
        ),
        draft: a.keepDraft ? s.draft : "",
        error: "",
        announcement: "",
      };
    case "sent":
      return {
        ...s,
        pending: undefined,
        held: [],
        messages: merge(s.messages, [a.message, ...s.held]),
        status: a.status ?? s.status,
      };
    case "reject": {
      const draft = [s.pending?.body, s.draft].filter(Boolean).join("\n");
      if (a.status === 401)
        return {
          ...initial,
          open: s.open,
          config: s.config,
          phase: s.config ? "ready" : "idle",
          draft,
          error:
            "Percakapan lama tidak tersedia. Pesan berikutnya memulai percakapan baru.",
        };
      const next = {
        ...s,
        pending: undefined,
        held: [],
        messages: merge(s.messages, s.held),
      };
      if (!a.status && s.pending)
        return {
          ...next,
          failed: [...s.failed, s.pending],
          error: unsent,
        };
      if (a.status === 429) {
        const remaining = a.seconds ?? 60;
        return {
          ...next,
          draft,
          remaining,
          error:
            "Terlalu banyak pesan. Coba lagi dalam " +
            countdown(remaining) +
            ".",
        };
      }
      return {
        ...next,
        draft,
        error:
          a.status === 409
            ? "AI masih memproses pesan sebelumnya. Tunggu balasannya, lalu kirim lagi."
            : a.message,
      };
    }
    case "timeout":
      return { ...s, stopped: lastSeq(s), error: missing };
    case "tick":
      return a.remaining
        ? { ...s, remaining: a.remaining }
        : {
            ...s,
            remaining: 0,
            error: "",
            announcement: "Pesan bisa dikirim lagi.",
          };
  }
}
