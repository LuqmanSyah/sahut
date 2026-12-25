import type { ReactNode } from "react";
import {
  isRouteErrorResponse,
  Link,
  useRevalidator,
  useRouteLoaderData,
} from "react-router";
import { PAGE_SIZE } from "~/lib/api";
import { MAX_PAGES } from "~/lib/route";
import type { clientLoader } from "~/routes/admin";
import { Button } from "./ui/button";

/** Lanjutkan dari judul halaman, bukan dari elemen yang baru saja hilang. */
export function focusTitle() {
  const title = document.querySelector<HTMLElement>("#isi h1");
  if (!title) return;
  title.tabIndex = -1;
  title.focus({ preventScroll: true });
}

/** Judul tab memuat jumlah yang perlu dibalas, agar terlihat saat tab lain terbuka. */
export function PageTitle({ children }: { children: string }) {
  const shell = useRouteLoaderData<typeof clientLoader>("routes/admin");
  const waiting = shell?.waiting ? `(${shell.waiting}) ` : "";
  return <title>{`${waiting}${children} | Sahut`}</title>;
}

export function PageHeader({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <header className="mb-6">
      <PageTitle>{title}</PageTitle>
      <h1 className="text-3xl">{title}</h1>
      {children && <p className="mt-1 text-muted-foreground">{children}</p>}
    </header>
  );
}

export function RetryButton() {
  const { revalidate, state } = useRevalidator();
  const busy = state !== "idle";
  return (
    <Button
      variant="outline"
      aria-disabled={busy}
      onClick={() => {
        if (!busy) void revalidate();
      }}
    >
      {busy ? "Memuat..." : "Coba lagi"}
    </Button>
  );
}

/** Pemuatan ulang gagal, tetapi data terakhir masih bisa dibaca. */
export function StaleNotice({ problem }: { problem: string | null }) {
  if (!problem) return null;
  return (
    <div
      role="alert"
      className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive p-3"
    >
      <p>
        <strong className="text-destructive">{problem}</strong> Data di halaman
        ini mungkin bukan yang terbaru.
      </p>
      <RetryButton />
    </div>
  );
}

export function PageError({ error, title }: { error: unknown; title: string }) {
  const known = isRouteErrorResponse(error);
  const missing = known && error.status === 404;
  const detail =
    known && typeof error.data === "string"
      ? error.data
      : "Terjadi kesalahan di dashboard.";
  return (
    <section role="alert" className="py-6">
      <PageTitle>{missing ? "Tidak ditemukan" : title}</PageTitle>
      <h1 className="text-2xl">{missing ? detail : title}</h1>
      <p className="mt-2 mb-5 text-muted-foreground">
        {missing
          ? "Mungkin sudah dihapus, atau alamatnya salah."
          : `${detail} Coba lagi sebentar lagi.`}
      </p>
      {missing ? <QueueLink /> : <RetryButton />}
    </section>
  );
}

export function QueueLink() {
  return (
    <Button asChild>
      <Link to="/">Buka antrean</Link>
    </Button>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg bg-muted px-5 py-10 text-center">{children}</div>
  );
}

/** Halaman berikutnya ditambahkan ke daftar yang sudah tampil. */
export function LoadMore({ to, amount }: { to: string; amount: number }) {
  if (amount >= MAX_PAGES)
    return (
      <p className="mt-6 text-muted-foreground">
        Hanya {(MAX_PAGES * PAGE_SIZE).toLocaleString("id-ID")} teratas yang
        ditampilkan.
      </p>
    );
  return (
    <Button asChild variant="outline" className="mt-6">
      <Link to={`${to}halaman=${amount + 1}`} preventScrollReset>
        Muat lagi
      </Link>
    </Button>
  );
}

/** Tab berupa tautan, sehingga tombol kembali di browser dan muat ulang berfungsi. */
export function TabLinks({
  label,
  items,
}: {
  label: string;
  items: { to: string; name: string; current: boolean }[];
}) {
  return (
    <nav aria-label={label} className="mb-2 border-b">
      <ul className="flex flex-wrap gap-x-6">
        {items.map(({ to, name, current }) => (
          <li key={to}>
            <Link
              to={to}
              aria-current={current ? "page" : undefined}
              className="-mb-px inline-flex min-h-11 items-center border-b-3 border-transparent text-muted-foreground hover:text-foreground aria-[current]:border-night aria-[current]:font-semibold aria-[current]:text-foreground"
            >
              {name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
