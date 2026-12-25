import { useCallback, useEffect, useRef, useState } from "react";
import { useFetcher, useFetchers } from "react-router";
import { DocumentBadge } from "~/components/badges";
import { DocumentForm } from "~/components/document-form";
import {
  Empty,
  focusTitle,
  LoadMore,
  PageError,
  PageHeader,
  StaleNotice,
} from "~/components/page";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "~/components/ui/alert-dialog";
import { Button } from "~/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "~/components/ui/dialog";
import { api, type StoreDocument } from "~/lib/api";
import { dateTime, documentTypes } from "~/lib/format";
import { notify } from "~/lib/notice";
import { act, load, pageCount } from "~/lib/route";
import type { Route } from "./+types/documents";

export function clientLoader({ request }: Route.ClientLoaderArgs) {
  const amount = pageCount(new URL(request.url).searchParams);
  return load(request, request.url, async () => ({
    amount,
    ...(await api.documents(amount, request.signal)),
  }));
}

const versionTitle = ({ title, version_no }: StoreDocument) =>
  `${version_no > 1 ? `Versi ${version_no} ` : ""}${title}`;

export async function clientAction({ request }: Route.ClientActionArgs) {
  const form = await request.formData();
  const id = form.get("id");
  if (typeof id === "string" && !form.has("file")) {
    const outcome = await act(request, () => api.deactivate(id));
    if (outcome.ok)
      notify(
        `${outcome.result.title} dinonaktifkan. AI tidak memakainya lagi.`,
      );
    return outcome;
  }
  const outcome = await act(request, () =>
    api.upload(form, typeof id === "string" ? id : undefined),
  );
  if (outcome.ok) notify(`${versionTitle(outcome.result)} sudah diunggah.`);
  return outcome;
}

/** Tanpa `item` mengunggah dokumen baru. Dengan `item` mengunggah versi penggantinya. */
function Upload({ item }: { item?: StoreDocument }) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const busy = item?.status === "processing";
  const uploading = useFetchers().some(({ state }) => state !== "idle");
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        // Jika ditutup sebelum dijawab server, alasan penolakannya tidak terlihat.
        if (!uploading) setOpen(next && !busy);
      }}
    >
      <DialogTrigger asChild>
        {item ? (
          <Button
            variant="outline"
            aria-label={`Ganti ${item.title}`}
            aria-disabled={busy}
          >
            Ganti
          </Button>
        ) : (
          <Button>Unggah dokumen</Button>
        )}
      </DialogTrigger>
      <DialogContent>
        <DialogTitle>
          {item ? `Ganti ${item.title}` : "Unggah dokumen"}
        </DialogTitle>
        <DialogDescription>
          {item?.is_active
            ? "Versi lama tetap dipakai AI sampai versi barunya selesai diproses."
            : "AI mulai memakai isinya setelah statusnya Aktif."}
        </DialogDescription>
        <DocumentForm item={item} onDone={close} />
      </DialogContent>
    </Dialog>
  );
}

function Deactivate({ item }: { item: StoreDocument }) {
  const { submit, state, data } = useFetcher<typeof clientAction>();
  const busy = state !== "idle" || item.status === "processing";

  useEffect(() => {
    // Tombol ini sebentar lagi hilang, jadi fokusnya dipindahkan lebih dulu.
    if (data?.ok) focusTitle();
  }, [data]);

  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button
          variant="outline"
          aria-label={`Nonaktifkan ${item.title}`}
          aria-disabled={busy}
          onClick={(event) => {
            if (busy) event.preventDefault();
          }}
        >
          Nonaktifkan
        </Button>
      </AlertDialogTrigger>
      <p
        role="alert"
        className="basis-full font-medium text-destructive empty:hidden"
      >
        {state === "idle" && data?.problem}
      </p>
      <AlertDialogContent>
        <AlertDialogTitle>Nonaktifkan {item.title}?</AlertDialogTitle>
        <AlertDialogDescription>
          AI berhenti memakai isinya mulai pertanyaan berikutnya. Untuk
          memakainya lagi, unggah versi baru.
        </AlertDialogDescription>
        <AlertDialogFooter>
          <AlertDialogCancel>Batal</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            onClick={() => submit({ id: item.id }, { method: "post" })}
          >
            Nonaktifkan
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function Row({ item }: { item: StoreDocument }) {
  const { version_no: version, active_version_no: active } = item;
  return (
    <li className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 border-b py-5">
      <div className="min-w-0 flex-1 basis-72">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 className="text-lg">{item.title}</h2>
          <DocumentBadge item={item} />
        </div>
        <p className="mt-1 text-muted-foreground">
          {documentTypes[item.type]} dari {item.filename},{" "}
          {version > 1 && `versi ${version} `}diunggah{" "}
          {dateTime(item.created_at)}
        </p>
        {item.error_message && (
          <p className="mt-1 font-medium text-destructive">
            {item.error_message}
          </p>
        )}
        {active !== null && active !== version && (
          <p className="mt-1">
            {item.status === "processing" &&
              `Versi ${version} sedang diproses. `}
            AI masih memakai versi {active}.
          </p>
        )}
      </div>
      <div className="flex shrink-0 flex-wrap gap-3">
        <Upload item={item} />
        {item.is_active && <Deactivate item={item} />}
      </div>
    </li>
  );
}

/** Kabarkan hasil pemrosesan, karena baru muncul jauh setelah unggahannya diterima. */
function useResults(items: StoreDocument[]) {
  const before = useRef(items);
  useEffect(() => {
    for (const item of items) {
      const last = before.current.find(({ id }) => id === item.id);
      if (last?.status !== "processing" || item.status === "processing")
        continue;
      const result =
        item.status === "failed" ? "gagal diproses" : "sudah dipakai AI";
      notify(`${versionTitle(item)} ${result}.`);
    }
    before.current = items;
  }, [items]);
}

export default function Documents({ loaderData }: Route.ComponentProps) {
  const { items, more, amount, problem } = loaderData;
  useResults(items);
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-6">
        <PageHeader title="Dokumen">
          AI hanya menjawab dari dokumen yang aktif.
        </PageHeader>
        {items.length > 0 && (
          <div className="mb-6">
            <Upload />
          </div>
        )}
      </div>
      <StaleNotice problem={problem} />
      {items.length ? (
        <ul className="border-t">
          {items.map((item) => (
            <Row key={item.id} item={item} />
          ))}
        </ul>
      ) : (
        <Empty>
          <p className="mb-5">
            Belum ada dokumen. AI belum bisa menjawab sampai ada dokumen aktif.
          </p>
          <Upload />
        </Empty>
      )}
      {more && <LoadMore to="/dokumen?" amount={amount} />}
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return <PageError error={error} title="Dokumen tidak bisa dimuat" />;
}
