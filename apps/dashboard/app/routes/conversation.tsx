import {
  Fragment,
  type KeyboardEvent,
  type SubmitEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link, redirect, useFetcher } from "react-router";
import { HandoffBadge } from "~/components/badges";
import { PageError, PageHeader, StaleNotice } from "~/components/page";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "~/components/ui/alert-dialog";
import { Badge } from "~/components/ui/badge";
import { Button } from "~/components/ui/button";
import { Label } from "~/components/ui/label";
import { Textarea } from "~/components/ui/textarea";
import { api, type Handoff, type Message } from "~/lib/api";
import { discardReply, drafts, replyId } from "~/lib/drafts";
import {
  clock,
  dateTime,
  dayOf,
  duration,
  reasons,
  senders,
} from "~/lib/format";
import { notify } from "~/lib/notice";
import { act, load } from "~/lib/route";
import { useNow } from "~/lib/use-now";
import { cn } from "~/lib/utils";
import type { Route } from "./+types/conversation";

export function clientLoader({ request, params }: Route.ClientLoaderArgs) {
  return load(request, request.url, () =>
    api.handoff(params.id, request.signal),
  );
}

export async function clientAction({
  request,
  params: { id },
}: Route.ClientActionArgs) {
  const form = await request.formData();
  if (form.has("last_seq")) {
    const outcome = await act(request, () =>
      api.resolve(id, Number(form.get("last_seq"))),
    );
    if (!outcome.ok) return outcome;
    discardReply(id);
    notify("Percakapan ditandai selesai. AI kembali melayani pelanggan.");
    throw redirect("/");
  }
  return act(request, () =>
    api.reply(id, String(form.get("body")), String(form.get("message_id"))),
  );
}

function Summary({ handoff }: { handoff: Handoff }) {
  const start = Date.parse(handoff.created_at);
  // Sapaan tidak punya sumber. Jawaban setelah pengalihan ini selesai tidak ikut.
  const answers = handoff.messages.filter(
    ({ sender, sources, created_at }) =>
      sender === "ai" && sources.length > 0 && Date.parse(created_at) < start,
  );
  return (
    <section
      aria-labelledby="ringkasan"
      className="mb-8 rounded-xl bg-muted p-5"
    >
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <h2 id="ringkasan" className="text-xl">
          Ringkasan
        </h2>
        {handoff.summary && (
          <Badge className="bg-white font-normal">Dibuat AI</Badge>
        )}
      </div>
      {handoff.summary && <p className="max-w-prose">{handoff.summary}</p>}
      {handoff.summary_status === "pending" && (
        <p role="status" className="text-muted-foreground">
          {handoff.summary
            ? "Ringkasan sedang diperbarui."
            : "Ringkasan sedang dibuat. Riwayatnya sudah bisa dibaca dan dibalas."}
        </p>
      )}
      {handoff.summary_status === "fallback" && (
        <>
          <p className="mb-2 text-muted-foreground">
            Ringkasan AI tidak tersedia. Ini pesan terakhir pelanggan:
          </p>
          <blockquote className="max-w-prose border-l-3 border-night pl-4 whitespace-pre-wrap">
            {handoff.customer_message}
          </blockquote>
        </>
      )}
      {answers.length > 0 && (
        <>
          <h3 className="mt-5 mb-1 font-semibold">Yang sudah dijawab AI</h3>
          <ul className="grid max-w-prose gap-2">
            {answers.map(({ id, body, sources }) => (
              <li key={id}>
                <p className="whitespace-pre-wrap">{body}</p>
                <p className="text-sm text-muted-foreground">
                  Sumber: {sources.join("; ")}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

const bubbles: Record<Message["sender"], string> = {
  customer: "bg-muted",
  ai: "border",
  admin: "bg-night text-white",
  system: "",
};

function Bubble({ message }: { message: Message }) {
  const { sender, body, sources, created_at } = message;
  if (sender === "system")
    return (
      <li className="mx-auto max-w-prose text-center text-sm text-muted-foreground">
        <span className="sr-only">{senders.system}: </span>
        {body}
      </li>
    );
  return (
    <li
      className={cn(
        "w-fit max-w-[90%] sm:max-w-[75%]",
        sender !== "customer" && "ml-auto",
      )}
    >
      <p className="mb-1 flex flex-wrap gap-x-2 text-sm">
        <strong>{senders[sender]}</strong>
        <time dateTime={created_at} className="text-muted-foreground">
          {clock(created_at)}
        </time>
      </p>
      <p
        className={cn(
          "rounded-lg px-4 py-2.5 whitespace-pre-wrap",
          bubbles[sender],
        )}
      >
        {body}
      </p>
      {sources.length > 0 && (
        <p className="mt-1 text-sm text-muted-foreground">
          Sumber: {sources.join("; ")}
        </p>
      )}
    </li>
  );
}

/** Ikuti pesan baru jika admin memang sedang membaca bagian bawah. */
function useFollow(messages: Message[]) {
  const last = messages.at(-1);
  const seq = last?.seq ?? 0;
  const sender = last?.sender;
  const seen = useRef(seq);
  useEffect(() => {
    if (seq === seen.current) return;
    seen.current = seq;
    const page = document.documentElement;
    const below = page.scrollHeight - page.scrollTop - page.clientHeight;
    if (sender === "admin" || below < 300)
      page.scrollTo({ top: page.scrollHeight });
  }, [seq, sender]);
}

function History({ messages }: { messages: Message[] }) {
  useFollow(messages);
  return (
    <section aria-labelledby="riwayat">
      <h2 id="riwayat" className="sr-only">
        Riwayat percakapan
      </h2>
      <div role="log" aria-labelledby="riwayat">
        <ol className="grid gap-5">
          {messages.map((message, index) => {
            const day = dayOf(message.created_at);
            const before = messages[index - 1];
            return (
              <Fragment key={message.id}>
                {day !== (before && dayOf(before.created_at)) && (
                  <li className="text-center text-sm text-muted-foreground">
                    {day}
                  </li>
                )}
                <Bubble message={message} />
              </Fragment>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

function Composer({ id }: { id: string }) {
  const { submit, state, data } = useFetcher<typeof clientAction>();
  const [text, setText] = useState(() => drafts.read(id) ?? "");
  const sending = state !== "idle";
  const problem = sending ? null : data?.problem;

  function write(value: string) {
    setText(value);
    drafts.write(id, value);
  }

  useEffect(() => {
    if (!data?.ok) return;
    setText("");
    discardReply(id);
  }, [data, id]);

  function send(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending) return;
    void submit(
      { body: text, message_id: replyId(id, text) },
      { method: "post" },
    );
  }

  function shortcut(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  return (
    <form
      onSubmit={send}
      className="z-10 -mx-5 mt-8 border-t bg-background px-5 pt-3 pb-5 md:-mx-10 md:px-10 [@media(min-height:36rem)]:sticky [@media(min-height:36rem)]:bottom-0"
    >
      <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-x-4">
        <Label htmlFor="balasan">Balasan untuk pelanggan</Label>
        <span
          id="balasan-cara"
          className="hidden text-sm text-muted-foreground sm:block"
        >
          Ctrl+Enter untuk mengirim
        </span>
      </div>
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_auto]">
        <Textarea
          id="balasan"
          value={text}
          onChange={(event) => write(event.target.value)}
          onKeyDown={shortcut}
          readOnly={sending}
          required
          aria-describedby={
            problem ? "balasan-cara balasan-gagal" : "balasan-cara"
          }
          aria-invalid={problem ? true : undefined}
          className="max-h-48 min-h-18"
        />
        <Button type="submit" aria-disabled={sending}>
          {sending ? "Mengirim..." : "Kirim balasan"}
        </Button>
      </div>
      <p
        id="balasan-gagal"
        role="alert"
        className="mt-2 font-medium text-destructive empty:hidden"
      >
        {problem &&
          (data?.unsure
            ? `Balasan belum pasti terkirim. ${problem} Kirim lagi saja, pelanggan tetap hanya menerimanya sekali.`
            : `Balasan belum terkirim. ${problem}`)}
      </p>
    </form>
  );
}

/**
 * Peringatan beserta pesan terakhir saat peringatannya muncul. Pesan yang datang
 * setelah itu belum dibaca, sehingga server harus menolaknya.
 */
type Question = { warning: string; lastSeq: number };

function Resolve({ handoff }: { handoff: Handoff }) {
  const { submit, state, data } = useFetcher<typeof clientAction>();
  const [question, setQuestion] = useState<Question | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const busy = state !== "idle";

  function resolve(lastSeq: number) {
    void submit({ last_seq: lastSeq }, { method: "post" });
  }

  function ask() {
    if (busy) return;
    const lastSeq = handoff.messages.at(-1)?.seq ?? 0;
    const warning = handoff.needs_reply
      ? "Pesan terakhir pelanggan belum dibalas. Jika ditandai selesai, AI yang menjawab pesan berikutnya."
      : drafts.read(handoff.id) &&
        "Balasan yang kamu tulis belum dikirim dan akan hilang jika percakapan ini ditandai selesai.";
    if (warning) setQuestion({ warning, lastSeq });
    else resolve(lastSeq);
  }

  return (
    <div className="grid justify-items-start gap-2 sm:justify-items-end">
      <Button ref={button} variant="outline" aria-disabled={busy} onClick={ask}>
        {busy ? "Menandai..." : "Tandai selesai"}
      </Button>
      <p
        role="alert"
        className="max-w-xs font-medium text-destructive empty:hidden"
      >
        {!busy && data?.problem}
      </p>
      <AlertDialog
        open={question !== null}
        onOpenChange={(open) => !open && setQuestion(null)}
      >
        <AlertDialogContent
          onCloseAutoFocus={(event) => {
            // Dialog ini tidak selalu dibuka, jadi tidak memakai AlertDialogTrigger.
            event.preventDefault();
            button.current?.focus();
          }}
        >
          <AlertDialogTitle>Tandai selesai sekarang?</AlertDialogTitle>
          <AlertDialogDescription>{question?.warning}</AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Batal</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => question && resolve(question.lastSeq)}
            >
              Tandai selesai
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function Status({ handoff }: { handoff: Handoff }) {
  const now = useNow();
  const { waiting_since, resolved_at } = handoff;
  if (resolved_at) return `Ditandai selesai ${dateTime(resolved_at)}.`;
  if (!waiting_since) return "Balasan terakhir dari kamu.";
  const waited = now - Date.parse(waiting_since);
  return waited < 60_000 ? "Baru saja masuk." : `Menunggu ${duration(waited)}.`;
}

export default function Conversation({ loaderData }: Route.ComponentProps) {
  const { problem, ...handoff } = loaderData;
  return (
    <>
      <Link
        to={handoff.resolved_at ? "/?selesai" : "/"}
        className="mb-3 inline-flex min-h-11 items-center underline underline-offset-4"
      >
        Kembali ke antrean
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-x-6">
        <PageHeader title={reasons[handoff.reason]}>
          <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
            <HandoffBadge item={handoff} />
            <span>
              <Status handoff={handoff} />
            </span>
          </span>
        </PageHeader>
        {!handoff.resolved_at && (
          <div className="mb-6">
            <Resolve handoff={handoff} />
          </div>
        )}
      </div>
      <StaleNotice problem={problem} />
      <Summary handoff={handoff} />
      <History messages={handoff.messages} />
      {!handoff.resolved_at && <Composer key={handoff.id} id={handoff.id} />}
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return <PageError error={error} title="Percakapan tidak bisa dimuat" />;
}
