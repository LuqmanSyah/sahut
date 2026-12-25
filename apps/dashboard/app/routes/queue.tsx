import { Link } from "react-router";
import { HandoffBadge } from "~/components/badges";
import {
  Empty,
  PageError,
  PageHeader,
  StaleNotice,
  TabLinks,
} from "~/components/page";
import { Sun } from "~/components/sun";
import { Button } from "~/components/ui/button";
import { api, type HandoffItem } from "~/lib/api";
import { dateTime, duration, reasons } from "~/lib/format";
import { load, pageCount } from "~/lib/route";
import { useNow } from "~/lib/use-now";
import type { Route } from "./+types/queue";

export function clientLoader({ request }: Route.ClientLoaderArgs) {
  const { searchParams } = new URL(request.url);
  const status = searchParams.has("selesai") ? "resolved" : "open";
  const amount = pageCount(searchParams);
  return load(request, request.url, async () => ({
    status,
    amount,
    ...(await api.handoffs(status, amount, request.signal)),
  }));
}

function waitingText({ waiting_since, resolved_at }: HandoffItem, now: number) {
  if (resolved_at) return `Selesai ${dateTime(resolved_at)}`;
  if (!waiting_since) return "Sudah dibalas";
  return duration(now - Date.parse(waiting_since));
}

function Row({ item, now }: { item: HandoffItem; now: number }) {
  const waited = item.waiting_since
    ? now - Date.parse(item.waiting_since)
    : null;
  return (
    <li className="relative flex items-start gap-4 border-b py-5 hover:bg-muted">
      {!item.resolved_at && <Sun waited={waited} />}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <strong className="text-lg leading-tight">
            {waitingText(item, now)}
          </strong>
          <HandoffBadge item={item} />
        </div>
        <Link
          to={`/percakapan/${item.id}`}
          className="mt-1 line-clamp-2 after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:outline-3 focus-visible:after:outline-ring"
        >
          {item.summary ?? `“${item.customer_message}”`}
        </Link>
        <p className="mt-1 text-sm text-muted-foreground">
          {reasons[item.reason]}
        </p>
      </div>
    </li>
  );
}

export default function Queue({ loaderData }: Route.ComponentProps) {
  const { items, more, amount, status, problem } = loaderData;
  const now = useNow();
  const open = status === "open";
  const waiting = items.filter((item) => item.needs_reply).length;
  return (
    <>
      <PageHeader title="Antrean">
        {waiting
          ? `${waiting}${more ? "+" : ""} percakapan menunggu balasanmu. Yang paling lama ada di atas.`
          : "Percakapan yang dialihkan AI ke kamu."}
      </PageHeader>
      <StaleNotice problem={problem} />
      <TabLinks
        label="Status percakapan"
        items={[
          { to: "/", name: "Belum selesai", current: open },
          { to: "/?selesai", name: "Selesai", current: !open },
        ]}
      />
      {items.length ? (
        <ol>
          {items.map((item) => (
            <Row key={item.id} item={item} now={now} />
          ))}
        </ol>
      ) : (
        <Empty>
          <p>
            {open
              ? "Tidak ada percakapan yang menunggu."
              : "Belum ada percakapan yang ditandai selesai."}
          </p>
        </Empty>
      )}
      {more && (
        <Button asChild variant="outline" className="mt-6">
          <Link
            to={`/?${open ? "" : "selesai&"}halaman=${amount + 1}`}
            preventScrollReset
          >
            Muat lagi
          </Link>
        </Button>
      )}
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return <PageError error={error} title="Antrean tidak bisa dimuat" />;
}
