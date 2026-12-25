import { useCallback, useState } from "react";
import { Link } from "react-router";
import { DocumentBadge } from "~/components/badges";
import { DocumentForm } from "~/components/document-form";
import { Empty, PageError, PageHeader, StaleNotice } from "~/components/page";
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

export async function clientAction({ request }: Route.ClientActionArgs) {
  const form = await request.formData();
  const outcome = await act(request, () => api.upload(form));
  if (outcome.ok) notify(`${outcome.result.title} sudah diunggah.`);
  return outcome;
}

function Upload() {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>Unggah dokumen</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle>Unggah dokumen</DialogTitle>
        <DialogDescription>
          AI mulai memakai isinya setelah statusnya Aktif.
        </DialogDescription>
        <DocumentForm onDone={close} />
      </DialogContent>
    </Dialog>
  );
}

function Row({ item }: { item: StoreDocument }) {
  return (
    <li className="border-b py-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="text-lg">{item.title}</h2>
        <DocumentBadge item={item} />
      </div>
      <p className="mt-1 text-muted-foreground">
        {documentTypes[item.type]} dari {item.filename}, diunggah{" "}
        {dateTime(item.created_at)}
      </p>
      {item.error_message && (
        <p className="mt-1 font-medium text-destructive">
          {item.error_message}
        </p>
      )}
    </li>
  );
}

export default function Documents({ loaderData }: Route.ComponentProps) {
  const { items, more, amount, problem } = loaderData;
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
      {more && (
        <Button asChild variant="outline" className="mt-6">
          <Link to={`/dokumen?halaman=${amount + 1}`} preventScrollReset>
            Muat lagi
          </Link>
        </Button>
      )}
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return <PageError error={error} title="Dokumen tidak bisa dimuat" />;
}
