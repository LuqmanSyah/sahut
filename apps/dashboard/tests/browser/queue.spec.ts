import { expect, type Page, test } from "@playwright/test";
import { axe, hold, login, mock, neverReloaded, noSideScroll } from "./helpers";

const rows = (page: Page) =>
  page.getByRole("main").locator("ol").getByRole("listitem");
const finished = (page: Page) =>
  page.getByRole("link", { name: "Selesai", exact: true });
const queue = /\/api\/v1\/admin\/handoffs\?status=open&/;

async function idOf(page: Page, name: string) {
  const href = await page.getByRole("link", { name }).getAttribute("href");
  expect(href).toMatch(/^\/percakapan\//);
  return href?.split("/").at(-1);
}

test("antrean mendahulukan yang terlama dan menghitung yang perlu dibalas", async ({
  page,
}) => {
  await login(page);
  const list = rows(page);
  await expect(list).toHaveText([
    /9 jam.*Menunggu.*“Rok Plisket Kala muat pinggang 85 cm\?”.*AI tidak tersedia/,
    /3 jam 10 menit.*Menunggu.*jahitan sobek.*Komplain, ringkasan dibuat AI$/,
    /22 menit.*Perlu dibalas.*LS-72.*Menanyakan pesanan, ringkasan dibuat AI$/,
    /Baru saja.*Menunggu.*toko fisiknya.*Jawaban tidak ada di dokumen$/,
    /Sudah dibalas.*Ditangani.*langsung dengan admin.*Minta bicara dengan admin/,
  ]);
  await expect(
    page
      .getByRole("navigation", { name: "Utama" })
      .getByRole("link", { name: /Antrean/ }),
  ).toContainText("4 perlu dibalas");
  await expect(page).toHaveTitle("(4) Antrean | Sahut");
  await page.setViewportSize({ width: 320, height: 568 });
  await axe(page);
  await noSideScroll(page);
});

test("pengalihan, ringkasan dan tanda perlu dibalas muncul langsung", async ({
  page,
}) => {
  await login(page);
  const human = await idOf(page, "langsung dengan admin");
  const row = rows(page).filter({ hasText: "langsung dengan admin" });
  await expect(row).toContainText("Ditangani");
  await mock(page, "handoff", "Warna berbeda dari foto.");
  await expect(rows(page)).toHaveCount(6);
  const id = await idOf(page, "Warna berbeda");
  await mock(page, `summary?handoff=${id}`, "Pelanggan ingin menukar warna.");
  await expect(
    page.getByRole("link", { name: "Pelanggan ingin menukar warna." }),
  ).toHaveAttribute("href", `/percakapan/${id}`);
  await mock(page, `message?handoff=${human}`, "Masih ada?");
  await expect(row).toContainText("Perlu dibalas");
  expect(await neverReloaded(page)).toBe(true);
});

test("tab Selesai mengurutkan yang terbaru dan bisa ditinggalkan lewat tombol kembali", async ({
  page,
}) => {
  await login(page);
  const open = page.getByRole("link", { name: "Belum selesai" });
  await expect(open).toHaveAttribute("aria-current", "page");
  await finished(page).click();
  await expect(page).toHaveURL("/?selesai");
  await expect(finished(page)).toHaveAttribute("aria-current", "page");
  await expect(open).not.toHaveAttribute("aria-current", "page");
  await expect(rows(page)).toHaveText([
    /Kapan Kemeja Linen Sore/,
    /Kapan Rok Plisket Kala/,
    /Kalian jual sepatu juga/,
  ]);
  await page.goBack();
  await expect(page).toHaveURL("/");
  await expect(open).toHaveAttribute("aria-current", "page");
  await expect(rows(page)).toHaveCount(5);
});

test("Muat lagi mempertahankan 60 percakapan setelah ringkasan berubah", async ({
  page,
}) => {
  await login(page, "ramai@lemarisenja.test");
  await expect(rows(page)).toHaveCount(50);
  await page.getByRole("link", { name: "Muat lagi" }).click();
  await expect(rows(page)).toHaveCount(60);
  const id = await idOf(page, "LS-60?");
  await mock(page, `summary?handoff=${id}`, "Menanyakan pengiriman terakhir.");
  await expect(rows(page).last()).toContainText(
    "Menanyakan pengiriman terakhir.",
  );
  await expect(rows(page)).toHaveCount(60);
});

test("daftar yang mencapai batas menjelaskan jumlah yang ditampilkan", async ({
  page,
}) => {
  await login(page);
  const response = await page.request.get(
    "/api/v1/admin/handoffs?status=open&limit=1",
  );
  const { items } = await response.json();
  await page.route(queue, (route) =>
    route.fulfill({
      json: {
        items: [{ ...items[0], id: crypto.randomUUID() }],
        next_cursor: "YQ==",
      },
    }),
  );
  await page.goto("/?halaman=19");
  await page.getByRole("link", { name: "Muat lagi" }).click();
  await expect(page).toHaveURL("/?halaman=20");
  await expect(rows(page)).toHaveCount(20);
  await expect(
    page.getByText("Hanya 1.000 teratas yang ditampilkan."),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Muat lagi" })).toHaveCount(0);
});

test("kedua tab menjelaskan antrean kosong", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await login(page, "kosong@lemarisenja.test");
  await expect(
    page.getByText("Tidak ada percakapan yang menunggu."),
  ).toBeVisible();
  await finished(page).click();
  await expect(
    page.getByText("Belum ada percakapan yang ditandai selesai."),
  ).toBeVisible();
  await axe(page);
  await noSideScroll(page);
});

test("kerangka antrean mengikuti pilihan kurangi gerakan", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await login(page);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await expect(page).toHaveURL("/dokumen");
  const release = await hold(page, queue);
  await page.getByRole("link", { name: /Antrean/ }).click();
  const pending = page
    .getByRole("status")
    .filter({ hasText: "Memuat halaman" });
  const blocks = pending.locator('[data-slot="skeleton"]');
  await expect(blocks.first()).toBeVisible();
  const durations = await blocks.evaluateAll((nodes) =>
    nodes.map((el) =>
      Number.parseFloat(getComputedStyle(el).animationDuration),
    ),
  );
  expect(Math.max(...durations)).toBeLessThan(0.001);
  await release();
  await expect(rows(page)).toHaveCount(5);
});

test("antrean bisa dicoba lagi setelah 503 dan mempertahankan data saat pembaruan gagal", async ({
  page,
}) => {
  // Menu dan antrean membaca URL yang sama. Mulai dari dokumen agar menu sudah terisi.
  await page.goto("/dokumen");
  await login(page);
  let down = true;
  await page.route(queue, (route) =>
    down
      ? route.fulfill({
          status: 503,
          json: { error: { code: "internal_error", message: "Server sibuk." } },
        })
      : route.continue(),
  );
  await page.getByRole("link", { name: /Antrean/ }).click();
  await expect(
    page.getByRole("heading", { name: "Antrean tidak bisa dimuat" }),
  ).toBeVisible();
  down = false;
  await page.getByRole("button", { name: "Coba lagi" }).click();
  await expect(rows(page)).toHaveCount(5);
  down = true;
  await mock(page, "handoff", "Paket tertukar.");
  await expect(page.getByRole("alert")).toContainText(
    "Data di halaman ini mungkin bukan yang terbaru.",
  );
  await expect(rows(page)).toHaveCount(5);
  await expect(rows(page).first()).toContainText("Rok Plisket Kala");
});
