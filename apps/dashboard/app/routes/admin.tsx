import { useEffect, useRef, useState } from "react";
import {
  Form,
  Link,
  Outlet,
  useLocation,
  useNavigation,
  useRevalidator,
} from "react-router";
import { Mark } from "~/components/brand";
import { focusTitle, PageError } from "~/components/page";
import { PageSkeleton } from "~/components/skeletons";
import { api } from "~/lib/api";
import { drafts } from "~/lib/drafts";
import { connect } from "~/lib/live";
import { useNotice } from "~/lib/notice";
import { load } from "~/lib/route";
import type { Route } from "./+types/admin";

export function clientLoader({ request }: Route.ClientLoaderArgs) {
  return load(request, "shell", async () => {
    const [admin, open] = await Promise.all([
      api.me(request.signal),
      api.handoffs("open", 1, request.signal),
    ]);
    drafts.own(admin.id);
    const waiting = open.items.filter((item) => item.needs_reply).length;
    return {
      admin,
      waiting: waiting ? `${waiting}${open.more ? "+" : ""}` : null,
      // Kosong berarti tidak semuanya diketahui, jadi semua event dianggap penting.
      conversations: open.more
        ? null
        : open.items.map((item) => item.conversation_id),
    };
  });
}

/** Muat ulang data saat ada event. Mengembalikan apakah koneksinya tersambung. */
function useLive(conversations: string[] | null) {
  const { revalidate } = useRevalidator();
  const [online, setOnline] = useState(true);
  const known = useRef(conversations);
  useEffect(() => {
    known.current = conversations;
  }, [conversations]);
  useEffect(() => {
    let timer: number | undefined;
    // Beberapa event sering datang bersamaan, jadi cukup dimuat ulang sekali.
    function refresh() {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        // Sampai daftar yang baru tiba, semua event dianggap penting.
        known.current = null;
        void revalidate();
      }, 150);
    }
    const disconnect = connect({
      onEvent({ type, conversation_id }) {
        const handledByAi =
          type === "message.created" &&
          known.current !== null &&
          !known.current.some((id) => id === conversation_id);
        if (!handledByAi) refresh();
      },
      onOnline(connected) {
        setOnline(connected);
        // Saat putus, permintaan ini sekaligus memeriksa apakah sesinya habis.
        refresh();
      },
    });
    return () => {
      window.clearTimeout(timer);
      disconnect();
    };
  }, [revalidate]);
  return online;
}

/** Setelah pindah halaman, lanjutkan dari judulnya, bukan dari tautan yang tadi ditekan. */
function useTitleFocus(pathname: string) {
  const previous = useRef(pathname);
  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    focusTitle();
  }, [pathname]);
}

const pages = [
  { to: "/", name: "Antrean", within: /^\/(percakapan\/.*)?$/ },
  { to: "/pertanyaan", name: "Pertanyaan", within: /^\/pertanyaan/ },
  { to: "/dokumen", name: "Dokumen", within: /^\/dokumen/ },
];

export default function Admin({ loaderData }: Route.ComponentProps) {
  const online = useLive(loaderData.conversations);
  const notice = useNotice();
  const { pathname } = useLocation();
  const { state, location } = useNavigation();
  useTitleFocus(pathname);
  const target = location?.pathname;
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[14rem_minmax(0,1fr)]">
      <a
        href="#isi"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-3"
      >
        Lewati ke isi
      </a>
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 bg-night px-5 py-3 text-white *:focus-visible:outline-sunset md:sticky md:top-0 md:h-dvh md:flex-col md:flex-nowrap md:items-stretch md:justify-start md:gap-8 md:py-7">
        <p className="flex items-center gap-3 leading-tight">
          <Mark className="w-9 text-sunset" />
          <span>
            <strong className="block text-xl tracking-tight">Sahut</strong>
            <span className="text-sm text-[#c9c5da]">Lemari Senja</span>
          </span>
        </p>
        <nav aria-label="Utama" className="order-last w-full md:order-none">
          <ul className="-mx-3 flex flex-wrap md:grid md:gap-1">
            {pages.map(({ to, name, within }) => {
              const active = within.test(pathname);
              return (
                <li key={to}>
                  <Link
                    to={to}
                    aria-current={pathname === to ? "page" : undefined}
                    data-active={active || undefined}
                    className="flex min-h-11 items-center gap-2 rounded-lg px-3 text-[#c9c5da] hover:text-white focus-visible:outline-sunset data-active:bg-white/10 data-active:font-semibold data-active:text-white md:justify-between"
                  >
                    {name}
                    {to === "/" && loaderData.waiting && (
                      <span className="min-w-6 rounded-full bg-sunset px-1.5 text-center text-sm font-semibold text-night">
                        {loaderData.waiting}
                        <span className="sr-only"> perlu dibalas</span>
                      </span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        <Form method="post" action="/keluar" className="md:mt-auto">
          <p className="hidden text-sm text-[#c9c5da] md:block">
            {loaderData.admin.email}
          </p>
          <button
            type="submit"
            className="min-h-11 underline underline-offset-4 hover:text-sunset focus-visible:outline-sunset"
          >
            Keluar
          </button>
        </Form>
      </header>
      <main id="isi" tabIndex={-1} className="outline-none">
        <div role="status" className="sticky top-0 z-20">
          {!online && (
            <p className="bg-sunset px-5 py-2 text-center font-medium">
              Koneksi terputus. Menyambungkan ulang...
            </p>
          )}
        </div>
        <div className="mx-auto max-w-4xl px-5 py-7 md:px-10 md:py-10">
          {state === "loading" && target && target !== pathname ? (
            <PageSkeleton path={target} />
          ) : (
            <Outlet />
          )}
        </div>
        <div
          role="status"
          className="pointer-events-none fixed inset-x-4 bottom-5 flex justify-center md:left-60"
        >
          {notice && (
            <p className="animate-in rounded-lg bg-night px-5 py-3 font-medium text-white fade-in slide-in-from-bottom-2">
              {notice}
            </p>
          )}
        </div>
      </main>
    </div>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  return (
    <main className="mx-auto max-w-xl px-5 py-16">
      <PageError error={error} title="Dashboard tidak bisa dimuat" />
    </main>
  );
}
