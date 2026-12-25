import { afterEach, expect, test } from "bun:test";
import { ApiError } from "../../app/lib/api";
import { act, forget, load, pageCount, returnPath } from "../../app/lib/route";

const origin = "https://lemarisenja.test";
const path = "/dokumen?halaman=2";
const request = new Request(origin + path);
const fail = (status: number) => () =>
  Promise.reject(new ApiError(status, "Gagal."));
afterEach(forget);

test("tujuan setelah login mempertahankan path dan query lokal", () => {
  const login = `${origin}/login`;
  expect(returnPath(login)).toBe("/");
  const back = (to: string) =>
    returnPath(`${login}?kembali=${encodeURIComponent(to)}`);
  expect(back(path)).toBe(path);
  for (const to of [
    "https://jahat.test/",
    "//jahat.test/",
    "/\\jahat.test",
    "/..//jahat.test",
    "/.//jahat.test/masuk",
    "javascript:alert(1)",
    "/login",
  ])
    expect(back(to)).toBe("/");
});

test("jumlah halaman dibatasi antara satu dan dua puluh", () => {
  expect(pageCount(new URLSearchParams())).toBe(1);
  for (const [halaman, expected] of [
    ["", 1],
    ["3", 3],
    ["0", 1],
    ["-2", 1],
    ["abc", 1],
    ["999", 20],
  ] as const)
    expect(pageCount(new URLSearchParams({ halaman }))).toBe(expected);
});

async function redirected(result: Promise<unknown>, location: string) {
  const response: unknown = await result.catch((error) => error);
  expect(response).toBeInstanceOf(Response);
  if (response instanceof Response) {
    expect(response.status).toBe(302);
    expect(response.headers.get("Location")).toBe(location);
  }
}

test("load mengarahkan sesi habis ke login dan melewatkan parameter untuk beranda", async () => {
  await redirected(
    load(request, path, fail(401)),
    "/login?kembali=%2Fdokumen%3Fhalaman%3D2",
  );
  await redirected(load(new Request(`${origin}/`), "/", fail(401)), "/login");
});

test("load melempar 503 saat pemuatan pertama gagal", async () => {
  await expect(load(request, path, fail(503))).rejects.toMatchObject({
    init: { status: 503 },
    data: "Gagal.",
  });
});

test("load mempertahankan data terakhir jika pemuatan ulang gagal", async () => {
  expect(await load(request, path, async () => ({ items: [1] }))).toEqual({
    items: [1],
    problem: null,
  });
  expect(await load<{ items: number[] }>(request, path, fail(503))).toEqual({
    items: [1],
    problem: "Gagal.",
  });
});

test("load mengubah 422 menjadi halaman tidak ditemukan", async () => {
  await expect(load(request, path, fail(422))).rejects.toMatchObject({
    init: { status: 404 },
  });
});

test("act mengembalikan hasil atau pesan penolakan server", async () => {
  expect(await act(request, async () => 42)).toEqual({
    ok: true,
    result: 42,
    problem: null,
    unsure: false,
  });
  // Tanpa jawaban yang jelas, perubahannya mungkin sudah tersimpan.
  for (const [status, unsure] of [
    [409, false],
    [422, false],
    [0, true],
    [502, true],
  ] as const)
    expect(await act(request, fail(status))).toEqual({
      ok: false,
      result: null,
      problem: "Gagal.",
      unsure,
    });
});

test("act mengarahkan sesi habis ke login", async () => {
  await redirected(
    act(request, fail(401)),
    "/login?kembali=%2Fdokumen%3Fhalaman%3D2",
  );
});
