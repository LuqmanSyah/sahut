import { useEffect, useState } from "react";
import { useFetcher } from "react-router";
import type { StoreDocument } from "~/lib/api";
import { documentTypes } from "~/lib/format";
import type { clientAction } from "~/routes/documents";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";

const formats: Record<StoreDocument["type"], { accept: string; hint: string }> =
  {
    faq: {
      accept: ".md,.txt",
      hint: "File .md atau .txt, maksimal 2 MB. Satu judul untuk tiap pertanyaan.",
    },
    policy: {
      accept: ".md,.txt",
      hint: "File .md atau .txt, maksimal 2 MB. Satu judul untuk tiap kebijakan.",
    },
    catalog: {
      accept: ".csv",
      hint: "File .csv, maksimal 2 MB, dengan kolom nama, harga, bahan, warna, ukuran, dan stok.",
    },
  };
const types = ["faq", "policy", "catalog"] as const;

export function DocumentForm({
  item,
  onDone,
}: {
  item: StoreDocument | undefined;
  onDone: () => void;
}) {
  const { Form, state, data } = useFetcher<typeof clientAction>();
  const [chosen, setChosen] = useState<StoreDocument["type"]>("faq");
  const type = item?.type ?? chosen;
  const uploading = state !== "idle";
  const problem = uploading ? null : data?.problem;

  useEffect(() => {
    if (data?.ok) onDone();
  }, [data, onDone]);

  return (
    <Form
      method="post"
      encType="multipart/form-data"
      className="grid gap-5"
      onSubmit={(event) => {
        if (uploading) event.preventDefault();
      }}
    >
      {item ? (
        <input type="hidden" name="id" value={item.id} />
      ) : (
        <fieldset>
          <legend className="mb-1 font-medium">Jenis dokumen</legend>
          <div className="flex flex-wrap gap-x-5">
            {types.map((value) => (
              <label key={value} className="flex min-h-11 items-center gap-2">
                <input
                  type="radio"
                  name="type"
                  value={value}
                  checked={type === value}
                  onChange={() => setChosen(value)}
                  className="size-5 accent-night"
                />
                {documentTypes[value]}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor="file">File</Label>
        <Input
          key={formats[type].accept}
          id="file"
          name="file"
          type="file"
          accept={formats[type].accept}
          required
          aria-describedby={problem ? "file-hint file-gagal" : "file-hint"}
          aria-invalid={problem ? true : undefined}
        />
        <p id="file-hint" className="text-sm text-muted-foreground">
          {formats[type].hint}
        </p>
      </div>
      <label className="flex gap-3">
        <input
          type="checkbox"
          name="is_fictional"
          value="true"
          required
          className="mt-0.5 size-5 shrink-0 accent-night"
        />
        <span>
          Isi file ini fiktif dan tidak memuat data pribadi. Potongannya dikirim
          ke layanan gratis Gemini.
        </span>
      </label>
      <p
        id="file-gagal"
        role="alert"
        className="font-medium text-destructive empty:hidden"
      >
        {problem}
      </p>
      {uploading && (
        <progress
          aria-label="Mengunggah dokumen"
          className="h-2 w-full accent-night"
        />
      )}
      <Button type="submit" aria-disabled={uploading}>
        {uploading
          ? "Mengunggah..."
          : item
            ? "Unggah versi baru"
            : "Unggah dokumen"}
      </Button>
    </Form>
  );
}
