import type { HandoffItem, StoreDocument } from "~/lib/api";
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

export function DocumentBadge({
  item,
}: {
  item: Pick<StoreDocument, "status" | "is_active">;
}) {
  if (item.status === "processing")
    return <Badge variant="urgent">Diproses</Badge>;
  if (item.status === "failed") return <Badge variant="bad">Gagal</Badge>;
  return item.is_active ? (
    <Badge variant="calm">Aktif</Badge>
  ) : (
    <Badge>Nonaktif</Badge>
  );
}
