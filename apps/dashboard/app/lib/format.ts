import type { HandoffItem, Reason, StoreDocument } from "./api";

const MINUTE = 60_000;
export const WORKDAY = 8 * 60 * MINUTE;

export const reasons: Record<Reason, string> = {
  human_request: "Minta bicara dengan admin",
  complaint: "Komplain",
  order_specific: "Menanyakan pesanan",
  ai_unavailable: "AI tidak tersedia",
  not_found: "Jawaban tidak ada di dokumen",
  conflicting_sources: "Isi dokumen bertentangan",
  unverified_answer: "Jawaban AI tidak lolos pemeriksaan",
};

export const senders = {
  customer: "Pelanggan",
  ai: "Asisten AI",
  admin: "Admin",
  system: "Pemberitahuan",
};

export const documentTypes: Record<StoreDocument["type"], string> = {
  faq: "FAQ",
  policy: "Kebijakan",
  catalog: "Katalog",
};

export function handoffLabel(
  item: Pick<HandoffItem, "status" | "needs_reply">,
) {
  if (item.status === "resolved") return "Selesai";
  if (item.status === "waiting_admin") return "Menunggu";
  return item.needs_reply ? "Perlu dibalas" : "Ditangani";
}

/** Lama menunggu, dibulatkan ke bawah: "Baru saja", "14 menit", "2 jam 5 menit", "3 hari". */
export function duration(milliseconds: number) {
  const minutes = Math.floor(milliseconds / MINUTE);
  if (minutes < 1) return "Baru saja";
  if (minutes < 60) return `${minutes} menit`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24)
    return minutes % 60 ? `${hours} jam ${minutes % 60} menit` : `${hours} jam`;
  const days = Math.floor(hours / 24);
  return hours % 24 ? `${days} hari ${hours % 24} jam` : `${days} hari`;
}

const time = new Intl.DateTimeFormat("id-ID", {
  hour: "2-digit",
  minute: "2-digit",
});
const day = new Intl.DateTimeFormat("id-ID", {
  weekday: "long",
  day: "numeric",
  month: "long",
});
const date = new Intl.DateTimeFormat("id-ID", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export const clock = (iso: string) => time.format(new Date(iso));
export const dayOf = (iso: string) => day.format(new Date(iso));
export const dateTime = (iso: string) => date.format(new Date(iso));
