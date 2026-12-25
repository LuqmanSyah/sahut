import {
  type Browser,
  type BrowserContext,
  expect,
  type Page,
  test,
} from "@playwright/test";

const documents = "../../backend/data/documents";

async function login(browser: Browser) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto("/");
  await page.getByLabel("Email").fill("raka@lemarisenja.test");
  await page.getByLabel("Kata sandi").fill("kata-sandi-fiktif");
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByRole("heading", { name: "Antrean" })).toBeVisible();
  // Hilang jika halaman dimuat ulang.
  await page.evaluate(() => Object.assign(window, { stillHere: true }));
  return page;
}

const neverReloaded = (page: Page) =>
  page.evaluate(() => "stillHere" in window);

/** Pelanggan di browser lain, dengan widget yang terbuka. */
async function visit(context: BrowserContext) {
  const page = await context.newPage();
  await page.goto("/toko/");
  await page.locator(".launcher").click();
  await expect(page.getByRole("textbox", { name: "Pesan" })).toBeEditable();
  return page;
}

async function ask(shop: Page, text: string) {
  const send = shop.getByRole("button", { name: "Kirim", exact: true });
  await expect(send).toBeEnabled();
  await shop.getByRole("textbox", { name: "Pesan" }).fill(text);
  await send.click();
}

const history = (shop: Page) => shop.locator(".history");

test.beforeAll(async ({ browser }) => {
  const page = await login(browser);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await expect(page.getByText("Belum ada dokumen.")).toBeVisible();
  await page.getByRole("button", { name: "Unggah dokumen" }).click();
  const dialog = page.getByRole("dialog");
  await dialog
    .getByLabel("File", { exact: true })
    .setInputFiles(`${documents}/faq.md`);
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Unggah dokumen" }).click();
  await expect(page.getByText("Aktif", { exact: true })).toBeVisible();
  expect(await neverReloaded(page)).toBe(true);
  await page.context().close();
});

test("komplain ditangani admin sampai selesai tanpa memuat ulang halaman", async ({
  browser,
}) => {
  const admin = await login(browser);
  const customer = await browser.newContext();
  let shop = await visit(customer);

  await ask(shop, "Bisa COD?");
  await expect(history(shop)).toContainText("tidak menerima COD");
  await expect(admin.getByText("Tidak ada percakapan")).toBeVisible();

  await ask(shop, "Baju yang saya terima sobek, saya mau komplain.");
  await expect(history(shop)).toContainText("saya teruskan ke admin");

  // FR-12: antrean bertambah sendiri, lalu ringkasannya menyusul (FR-16).
  const row = admin.getByRole("listitem").filter({ hasText: "Komplain" });
  await expect(row).toContainText("Menunggu");
  await expect(row).toContainText("Pelanggan menulis: Baju yang saya terima");
  await row.getByRole("link").click();
  await expect(admin.getByRole("heading", { name: "Komplain" })).toBeVisible();
  const summary = admin.getByRole("region", { name: "Ringkasan" });
  await expect(summary).toContainText("Dibuat AI");
  await expect(admin.getByRole("log")).toContainText("Bisa COD?");

  // FR-13, FR-15, dan NF-04: balasan sampai ke widget dalam satu detik.
  const answer = "Maaf ya, kak. Kami kirim gantinya hari ini.";
  await admin.getByLabel("Balasan untuk pelanggan").fill(answer);
  const started = Date.now();
  await admin.getByRole("button", { name: "Kirim balasan" }).click();
  await expect(history(shop)).toContainText(answer);
  expect(Date.now() - started).toBeLessThan(1000);
  await expect(admin.getByText("Ditangani", { exact: true })).toBeVisible();

  // Pelanggan menutup halaman, lalu admin membalas lagi.
  await shop.close();
  const later = "Nomor resinya menyusul sore ini.";
  await admin.getByLabel("Balasan untuk pelanggan").fill(later);
  await admin.getByRole("button", { name: "Kirim balasan" }).click();
  await expect(admin.getByRole("log")).toContainText(later);
  shop = await customer.newPage();
  await shop.goto("/toko/");
  await expect(shop.locator(".launcher")).toHaveAccessibleName(
    "Tanya toko, 1 pesan belum dibaca",
  );
  await shop.locator(".launcher").click();
  await expect(history(shop)).toContainText(answer);
  await expect(history(shop)).toContainText(later);

  // Pesan baru setelah dibalas menandai antrean, dan AI tetap diam (FR-11).
  await ask(shop, "Bisa COD?");
  await expect(admin.getByText("Perlu dibalas", { exact: true })).toBeVisible();
  await expect(admin.getByRole("log").getByText("Bisa COD?")).toHaveCount(2);
  await expect(history(shop).getByText("tidak menerima COD")).toHaveCount(1);

  // FR-14: konfirmasi, keluar dari antrean, lalu AI kembali melayani.
  await admin.getByRole("button", { name: "Tandai selesai" }).click();
  const confirm = admin.getByRole("alertdialog");
  await expect(confirm).toContainText("belum dibalas");
  await confirm.getByRole("button", { name: "Tandai selesai" }).click();
  await expect(admin.getByRole("heading", { name: "Antrean" })).toBeVisible();
  await expect(admin.getByText("Tidak ada percakapan")).toBeVisible();
  await expect(shop.getByText("Percakapan selesai.").first()).toBeVisible();
  await ask(shop, "Kalau gitu, bisa COD nggak?");
  await expect(history(shop).getByText("tidak menerima COD")).toHaveCount(2);

  await admin.getByRole("link", { name: "Selesai", exact: true }).click();
  await expect(
    admin.getByRole("listitem").filter({ hasText: "Komplain" }),
  ).toHaveCount(1);
  expect(await neverReloaded(admin)).toBe(true);
  await admin.context().close();
  await customer.close();
});

test("admin tetap bisa bekerja saat ringkasan gagal dibuat", async ({
  browser,
}) => {
  const admin = await login(browser);
  const customer = await browser.newContext();
  const shop = await visit(customer);
  const question = "Paket saya sampai mana ya? (tanpa ringkasan)";
  await ask(shop, question);

  const row = admin.getByRole("listitem").filter({ hasText: question });
  await expect(row).toContainText("Menanyakan pesanan");
  await row.getByRole("link").click();
  const summary = admin.getByRole("region", { name: "Ringkasan" });
  await expect(summary).toContainText("Ringkasan AI tidak tersedia.");
  await expect(summary.locator("blockquote")).toHaveText(question);
  await expect(summary).not.toContainText("Dibuat AI");

  const answer = "Paketnya sedang di Bandung, kak.";
  await admin.getByLabel("Balasan untuk pelanggan").fill(answer);
  await admin.keyboard.press("Control+Enter");
  await expect(history(shop)).toContainText(answer);
  await expect(shop.getByText("Dilayani admin")).toBeVisible();
  await admin.getByRole("button", { name: "Tandai selesai" }).click();
  await expect(admin.getByRole("heading", { name: "Antrean" })).toBeVisible();
  await admin.context().close();
  await customer.close();
});
