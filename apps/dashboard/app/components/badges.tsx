import type { HandoffItem, Question, StoreDocument } from "~/lib/api";
import { handoffLabel } from "~/lib/format";
import { Badge } from "./ui/badge";

export function HandoffBadge({
  item,
}: {
  item: Pick<HandoffItem, "status" | "needs_reply">;
}) {
  const settled = item.status === "resolved" ? "quiet" : "calm";
  return (
    <Badge variant={item.needs_reply ? "urgent" : settled}>
      {handoffLabel(item)}
    </Badge>
  );
}

/** Yang masih dipakai AI tetap Aktif, walaupun versi penggantinya belum berhasil. */
export function DocumentBadge({
  item,
}: {
  item: Pick<StoreDocument, "status" | "is_active">;
}) {
  if (item.is_active) return <Badge variant="calm">Aktif</Badge>;
  if (item.status === "processing")
    return <Badge variant="urgent">Diproses</Badge>;
  if (item.status === "failed") return <Badge variant="bad">Gagal</Badge>;
  return <Badge>Nonaktif</Badge>;
}

export function AnswerBadge({
  item,
}: {
  item: Pick<Question, "status" | "is_active">;
}) {
  if (item.is_active) return <Badge variant="calm">Dipakai AI</Badge>;
  if (item.status === "new") return <Badge variant="urgent">Baru</Badge>;
  if (item.status === "draft") return <Badge>Draf</Badge>;
  return <Badge>{item.status === "ignored" ? "Diabaikan" : "Nonaktif"}</Badge>;
}
