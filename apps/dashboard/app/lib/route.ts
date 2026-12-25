import { data, redirect } from "react-router";
import { ApiError } from "./api";

const HOME = "/";
export const MAX_PAGES = 20;
const seen = new Map<string, unknown>();

/** Alamat tujuan setelah login. Hanya alamat di dashboard ini yang diterima. */
export function returnPath(url: string) {
  const { origin, searchParams } = new URL(url);
  const wanted = searchParams.get("kembali");
  if (!wanted?.startsWith("/")) return HOME;
  const target = new URL(wanted, origin);
  // "/..//situs.lain" menjadi "//situs.lain", yang dibaca sebagai alamat luar.
  return target.origin === origin &&
    !target.pathname.startsWith("//") &&
    target.pathname !== "/login"
    ? target.pathname + target.search
    : HOME;
}

function loginPath(request: Request) {
  const { pathname, search } = new URL(request.url);
  const from = pathname + search;
  return from === HOME
    ? "/login"
    : `/login?kembali=${encodeURIComponent(from)}`;
}

/**
 * Muat data halaman. Jika pemuatan ulang gagal, data terakhir tetap dipakai agar
 * halaman yang sedang dibaca tidak hilang.
 */
export async function load<T extends object>(
  request: Request,
  key: string,
  read: () => Promise<T>,
) {
  try {
    const fresh = await read();
    seen.set(key, fresh);
    return { ...fresh, problem: null };
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 401) {
      seen.clear();
      throw redirect(loginPath(request));
    }
    const last = seen.get(key) as T | undefined;
    if (last && (error.status === 0 || error.status >= 500))
      return { ...last, problem: error.message };
    // ID yang salah ketik ditolak dengan 422 sebelum datanya dicari.
    if (error.status === 422)
      throw data("Halaman tidak ditemukan.", { status: 404 });
    throw data(error.message, { status: error.status || 503 });
  }
}

/** Jalankan perubahan. Penolakan server dikembalikan sebagai pesan, bukan halaman error. */
export async function act<T>(request: Request, change: () => Promise<T>) {
  try {
    return {
      ok: true as const,
      result: await change(),
      problem: null,
      unsure: false,
    };
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 401) throw redirect(loginPath(request));
    return {
      ok: false as const,
      result: null,
      problem: error.message,
      // Tanpa jawaban yang jelas, perubahannya mungkin sudah tersimpan.
      unsure: error.status === 0 || error.status >= 500,
    };
  }
}

/** Jumlah halaman yang dimuat lewat "Muat lagi". */
export function pageCount(params: URLSearchParams) {
  const wanted = Math.trunc(Number(params.get("halaman")));
  return wanted > 1 ? Math.min(wanted, MAX_PAGES) : 1;
}

export function forget() {
  seen.clear();
}
