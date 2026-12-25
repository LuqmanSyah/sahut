import { useEffect, useState } from "react";
import { Link, redirect, useFetcher } from "react-router";
import { AnswerBadge } from "~/components/badges";
import {
  focusTitle,
  PageError,
  PageHeader,
  StaleNotice,
} from "~/components/page";
import { Button } from "~/components/ui/button";
import { Label } from "~/components/ui/label";
import { Textarea } from "~/components/ui/textarea";
import { api, type Question } from "~/lib/api";
import { drafts } from "~/lib/drafts";
import { dateTime, reasons } from "~/lib/format";
import { notify } from "~/lib/notice";
import { act, load } from "~/lib/route";
import type { Route } from "./+types/question";

const fields = ["question", "answer"] as const;
type Field = (typeof fields)[number];
const unsaved = (id: string, field: Field) => `${id}:${field}`;

function forget(id: string) {
  for (const field of fields) drafts.write(unsaved(id, field), "");
}

export function clientLoader({ request, params }: Route.ClientLoaderArgs) {
  return load(request, request.url, () =>
    api.question(params.id, request.signal),
  );
}

const done = {
  ignore: "Pertanyaan diabaikan.",
  restore: "Pertanyaan dikembalikan.",
  deactivate: "Jawaban dinonaktifkan.",
};

export async function clientAction({
  request,
  params: { id },
}: Route.ClientActionArgs) {
  const form = await request.formData();
  const action = form.get("action");
  if (action === "ignore" || action === "restore" || action === "deactivate") {
    const outcome = await act(request, () => api.changeQuestion(id, action));
    if (outcome.ok) notify(done[action]);
    if (outcome.ok && action === "ignore") throw redirect("/pertanyaan");
    return outcome;
  }
  const outcome = await act(request, async () => {
    const saved = await api.saveDraft(id, {
      question: String(form.get("question")),
      answer: String(form.get("answer")),
    });
    if (action !== "approve") return saved;
    // Pakai yang tersimpan, karena server bisa menyamarkan data pribadi.
    return api.approve(id, {
      question: saved.question ?? "",
      answer: saved.draft_answer ?? "",
    });
  });
  if (!outcome.ok) return outcome;
  forget(id);
  if (action !== "approve") {
    notify("Draf disimpan. AI belum memakainya.");
    return outcome;
  }
  notify("Jawaban disetujui dan dipakai AI.");
  throw redirect("/pertanyaan");
}

/** Tombol yang langsung mengubah status, beserta pesan jika ditolak server. */
function Change({
  action,
  children,
}: {
  action: keyof typeof done;
  children: string;
}) {
  const { Form, state, data } = useFetcher<typeof clientAction>();
  const busy = state !== "idle";

  useEffect(() => {
    // Tombol ini sebentar lagi hilang, jadi fokusnya dipindahkan lebih dulu.
    if (data?.ok) focusTitle();
  }, [data]);

  return (
    <Form
      method="post"
      className="grid justify-items-start gap-2"
      onSubmit={(event) => {
        if (busy) event.preventDefault();
      }}
    >
      <Button
        type="submit"
        variant="outline"
        name="action"
        value={action}
        aria-disabled={busy}
      >
        {children}
      </Button>
      <p
        role="alert"
        className="max-w-xs font-medium text-destructive empty:hidden"
      >
        {!busy && data?.problem}
      </p>
    </Form>
  );
}

function AnswerForm({ item }: { item: Question }) {
  const { Form, state, data, formData } = useFetcher<typeof clientAction>();
  const [text, setText] = useState(() => ({
    question:
      drafts.read(unsaved(item.id, "question")) ??
      item.question ??
      item.customer_message,
    answer:
      drafts.read(unsaved(item.id, "answer")) ??
      item.draft_answer ??
      item.approved_answer ??
      "",
  }));
  const saving = state !== "idle";
  const approving = saving && formData?.get("action") === "approve";
  const problem = saving ? null : data?.problem;

  useEffect(() => {
    // Server bisa menyamarkan data pribadi, jadi tampilkan yang benar-benar tersimpan.
    if (data?.ok)
      setText({
        question: data.result.question ?? "",
        answer: data.result.draft_answer ?? "",
      });
  }, [data]);

  function write(field: Field, value: string) {
    setText((before) => ({ ...before, [field]: value }));
    drafts.write(unsaved(item.id, field), value);
  }

  return (
    <Form
      method="post"
      className="grid gap-6"
      onSubmit={(event) => {
        if (saving) event.preventDefault();
      }}
    >
      <div className="grid gap-1.5">
        <Label htmlFor="pertanyaan">Pertanyaan</Label>
        <Textarea
          id="pertanyaan"
          name="question"
          value={text.question}
          onChange={(event) => write("question", event.target.value)}
          readOnly={saving}
          required
          aria-describedby="pertanyaan-cara"
          className="min-h-11"
        />
        <p id="pertanyaan-cara" className="text-sm text-muted-foreground">
          Perjelas jika sulit dipahami tanpa membaca percakapannya. Pesan asli
          pelanggan tidak berubah.
        </p>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="jawaban">Jawaban</Label>
        <Textarea
          id="jawaban"
          name="answer"
          value={text.answer}
          onChange={(event) => write("answer", event.target.value)}
          readOnly={saving}
          required
          aria-describedby={
            problem ? "jawaban-cara jawaban-gagal" : "jawaban-cara"
          }
          aria-invalid={problem ? true : undefined}
          className="min-h-32"
        />
        <p id="jawaban-cara" className="text-sm text-muted-foreground">
          AI menjawab pelanggan dari teks ini, jadi tulis syarat dan angkanya
          dengan lengkap.
        </p>
      </div>
      <p
        id="jawaban-gagal"
        role="alert"
        className="font-medium text-destructive empty:hidden"
      >
        {problem}
      </p>
      <div className="flex flex-wrap gap-3">
        <Button
          type="submit"
          name="action"
          value="approve"
          aria-disabled={saving}
        >
          {approving ? "Menyetujui..." : "Setujui dan pakai"}
        </Button>
        <Button
          type="submit"
          variant="outline"
          name="action"
          value="draft"
          aria-disabled={saving}
        >
          {saving && !approving ? "Menyimpan..." : "Simpan draf"}
        </Button>
      </div>
    </Form>
  );
}

export default function QuestionPage({ loaderData }: Route.ComponentProps) {
  const { problem, ...item } = loaderData;
  const { status, handoff_id, reason } = item;
  return (
    <>
      <Link
        to="/pertanyaan"
        className="mb-3 inline-flex min-h-11 items-center underline underline-offset-4"
      >
        Kembali ke daftar pertanyaan
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-x-6">
        <PageHeader title="Tulis jawaban">
          <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
            <AnswerBadge item={item} />
            {reason && <span>{reasons[reason]}</span>}
          </span>
        </PageHeader>
        <div className="mb-6">
          {(status === "new" || status === "draft") && (
            <Change action="ignore">Abaikan</Change>
          )}
          {item.is_active && <Change action="deactivate">Nonaktifkan</Change>}
        </div>
      </div>
      <StaleNotice problem={problem} />
      <section aria-labelledby="pesan" className="mb-8">
        <h2 id="pesan" className="mb-2 text-xl">
          Pesan pelanggan
        </h2>
        <blockquote className="max-w-prose border-l-3 border-night pl-4 whitespace-pre-wrap">
          {item.customer_message}
        </blockquote>
        <p className="mt-2 text-sm text-muted-foreground">
          Ditanyakan {dateTime(item.created_at)}.{" "}
          {handoff_id ? (
            <Link
              to={`/percakapan/${handoff_id}`}
              className="text-foreground underline underline-offset-4"
            >
              Buka percakapannya
            </Link>
          ) : (
            "Percakapannya sudah dihapus."
          )}
        </p>
      </section>
      {item.approved_answer && (
        <section
          aria-labelledby="dipakai"
          className="mb-8 rounded-xl bg-muted p-5"
        >
          <h2 id="dipakai" className="mb-2 text-xl">
            {item.is_active
              ? "Jawaban yang dipakai AI"
              : "Jawaban yang dinonaktifkan"}
          </h2>
          <p className="max-w-prose whitespace-pre-wrap">
            {item.approved_answer}
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            {item.is_active
              ? "Tetap dipakai sampai perubahan di bawah disetujui."
              : "AI memakainya lagi setelah disetujui di bawah."}
          </p>
        </section>
      )}
      {status === "ignored" ? (
        <section className="rounded-xl bg-muted p-5">
          <p className="mb-4">
            Pertanyaan ini diabaikan. Kembalikan dulu jika ingin menulis
            jawabannya.
          </p>
          <Change action="restore">Kembalikan</Change>
        </section>
      ) : (
        <AnswerForm key={item.id} item={item} />
      )}
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return <PageError error={error} title="Pertanyaan tidak bisa dimuat" />;
}
