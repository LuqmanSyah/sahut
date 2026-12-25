import { expect, test } from "@playwright/test";
import { login, mock, neverReloaded } from "./helpers";

test("koneksi pulih dan mengambil pengalihan yang terlewat", async ({
  page,
}) => {
  await login(page);
  const warning = page.getByText("Koneksi terputus. Menyambungkan ulang...");
  const check = page.waitForResponse("**/admin/me");
  await mock(page, "drop?seconds=2");
  await expect(warning).toBeVisible();
  // Tunggu pemeriksaan sesi saat putus sebelum mengubah data.
  await check;
  // Koneksi pertama setelah putus masih ditolak selama dua detik.
  await page.waitForResponse("**/admin/me");
  await mock(page, "handoff", "Paket belum sampai.");
  await expect(warning).toBeVisible();
  await expect(warning).toBeHidden({ timeout: 8000 });
  await expect(
    page.getByRole("link", { name: /Paket belum sampai/ }),
  ).toBeVisible();
  expect(await neverReloaded(page)).toBe(true);
});

test("pembaruan yang gagal disusul oleh event berikutnya", async ({ page }) => {
  await login(page, "kosong@lemarisenja.test");
  const queue = "**/admin/handoffs?status=open&**";
  await page.route(queue, (route) =>
    route.fulfill({
      status: 503,
      json: { error: { code: "internal_error", message: "Server sibuk." } },
    }),
  );
  await mock(page, "handoff", "Paket belum sampai.");
  await expect(page.getByRole("alert")).toContainText("Server sibuk.");
  await page.unroute(queue);
  const response = await page.request.get("/api/v1/admin/handoffs?status=open");
  const { items } = await response.json();
  // Daftar di menu masih kosong, jadi percakapan ini belum dikenal dashboard.
  await mock(page, `message?handoff=${items[0].id}`, "Sudah seminggu.");
  await expect(
    page.getByRole("link", { name: "Sudah seminggu." }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("keyboard melewati menu dan fokus mengikuti judul halaman", async ({
  page,
}) => {
  await login(page);
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Lewati ke isi" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByRole("link", { name: "Dokumen" }).click();
  await expect(
    page.getByRole("heading", { name: "Dokumen", exact: true }),
  ).toBeFocused();
  await page.goto("/alamat-tidak-ada");
  await expect(
    page.getByRole("heading", { name: "Halaman tidak ditemukan" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Buka antrean" }).click();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("heading", { name: "Antrean" })).toBeFocused();
});
