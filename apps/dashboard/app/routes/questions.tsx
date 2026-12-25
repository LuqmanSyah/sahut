import { useEffect } from "react";
import { Link, useFetcher } from "react-router";
import { AnswerBadge } from "~/components/badges";
import {
  Empty,
  focusTitle,
  LoadMore,
  PageError,
  PageHeader,
  StaleNotice,
  TabLinks,
} from "~/components/page";
import { Button } from "~/components/ui/button";
import { api, type Question } from "~/lib/api";
import { dateTime, reasons } from "~/lib/format";
import { notify } from "~/lib/notice";
import { act, load, pageCount } from "~/lib/route";
import type { Route } from "./+types/questions";

const HOME = "/pertanyaan";
const tabs: {
  status: Question["status"];
  to: string;
  name: string;
  empty: string;
}[] = [
  {
    status: "new",
    to: HOME,
    name: "Baru",
    empty: "Tidak ada pertanyaan baru.",
  },
  {
    status: "draft",
    to: `${HOME}?tab=draf`,
    name: "Draf",
    empty:
      "Tidak ada draf. Jawaban yang disimpan sebelum disetujui muncul di sini.",
  },
  {
    status: "approved",
    to: `${HOME}?tab=disetujui`,
    name: "Disetujui",
    empty: "Belum ada jawaban yang disetujui.",
  },
  {
    status: "ignored",
    to: `${HOME}?tab=diabaikan`,
    name: "Diabaikan",
    empty: "Tidak ada pertanyaan yang diabaikan.",
  },
];

export function clientLoader({ request }: Route.ClientLoaderArgs) {
  const { pathname, searchParams } = new URL(request.url);
  const wanted = searchParams.get("tab");
  const tab = tabs.find(({ to }) => to === `${pathname}?tab=${wanted}`);
  const status = tab?.status ?? "new";
  const amount = pageCount(searchParams);
  return load(request, request.url, async () => ({
    status,
    amount,
    ...(await api.questions(status, amount, request.signal)),
  }));
}

export async function clientAction({ request }: Route.ClientActionArgs) {
  const form = await request.formData();
  const action = form.get("action") === "restore" ? "restore" : "ignore";
  const outcome = await act(request, () =>
    api.changeQuestion(String(form.get("id")), action),
  );
  if (outcome.ok)
    notify(
      action === "ignore"
        ? "Pertanyaan diabaikan."
        : "Pertanyaan dikembalikan.",
    );
  return outcome;
}

function Triage({ item }: { item: Question }) {
  const { Form, state, data } = useFetcher<typeof clientAction>();
  const busy = state !== "idle";
  const restore = item.status === "ignored";

  useEffect(() => {
    // Baris ini sebentar lagi hilang, jadi fokusnya dipindahkan lebih dulu.
    if (data?.ok) focusTitle();
  }, [data]);

  return (
    <Form
      method="post"
      className="relative shrink-0"
      onSubmit={(event) => {
        if (busy) event.preventDefault();
      }}
    >
      <input type="hidden" name="id" value={item.id} />
      <Button
        type="submit"
        variant="outline"
        name="action"
        value={restore ? "restore" : "ignore"}
        aria-disabled={busy}
        aria-label={`${restore ? "Kembalikan" : "Abaikan"} “${item.customer_message}”`}
      >
        {restore ? "Kembalikan" : "Abaikan"}
      </Button>
      <p
        role="alert"
        className="mt-2 max-w-48 font-medium text-destructive empty:hidden"
      >
        {!busy && data?.problem}
      </p>
    </Form>
  );
}

function Row({ item }: { item: Question }) {
  const answer = item.approved_answer ?? item.draft_answer;
  return (
    <li className="relative flex flex-wrap items-start justify-between gap-x-6 gap-y-3 border-b py-5 hover:bg-muted">
      <div className="min-w-0 flex-1 basis-72">
        <Link
          to={`${HOME}/${item.id}`}
          className="line-clamp-3 text-lg leading-snug font-semibold after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:outline-3 focus-visible:after:outline-ring"
        >
          {item.question ?? `“${item.customer_message}”`}
        </Link>
        {answer && item.status !== "ignored" && (
          <p className="mt-1 line-clamp-2">{answer}</p>
        )}
        <p className="mt-1 text-sm text-muted-foreground">
          {item.reason && `${reasons[item.reason]}, `}
          {item.reason ? "ditanyakan" : "Ditanyakan"}{" "}
          {dateTime(item.created_at)}
        </p>
        {item.status === "approved" && (
          <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
            <AnswerBadge item={item} />
            {item.draft_answer && "Ada perubahan yang belum disetujui."}
          </p>
        )}
      </div>
      {item.status !== "approved" && <Triage item={item} />}
    </li>
  );
}

export default function Questions({ loaderData }: Route.ComponentProps) {
  const { items, more, amount, status, problem } = loaderData;
  const current = tabs.find((tab) => tab.status === status) ?? tabs[0];
  return (
    <>
      <PageHeader title="Pertanyaan gagal dijawab">
        Tulis jawabannya sekali, lalu AI bisa menjawab pertanyaan serupa.
      </PageHeader>
      <StaleNotice problem={problem} />
      <TabLinks
        label="Status pertanyaan"
        items={tabs.map(({ to, name }) => ({
          to,
          name,
          current: to === current?.to,
        }))}
      />
      {items.length ? (
        <ul>
          {items.map((item) => (
            <Row key={item.id} item={item} />
          ))}
        </ul>
      ) : (
        <Empty>
          <p>{current?.empty}</p>
        </Empty>
      )}
      {more && current && (
        <LoadMore
          to={`${current.to}${current.to.includes("?") ? "&" : "?"}`}
          amount={amount}
        />
      )}
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return <PageError error={error} title="Pertanyaan tidak bisa dimuat" />;
}
