import { expect, test } from "@playwright/test";
import { ask, history, login, neverReloaded, upload, visit } from "./helpers";

const documents = "../../backend/data/documents";

test.beforeAll(async ({ browser }) => {
  const page = await login(browser);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await expect(page.getByText("Belum ada dokumen.")).toBeVisible();
  await page.getByRole("button", { name: "Unggah dokumen" }).click();
  await upload(page, `${documents}/faq.md`);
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
  // FR-25: selama belum dibalas, ringkasannya mengikuti pesan terbaru.
  await ask(shop, "Yang sobek jahitan bahunya.");
  await expect(row).toContainText("Pelanggan menulis: Yang sobek jahitan");
  await row.getByRole("link").click();
  await expect(admin.getByRole("heading", { name: "Komplain" })).toBeVisible();
  const summary = admin.getByRole("region", { name: "Ringkasan" });
  await expect(summary).toContainText("Dibuat AI");
  // FR-23: jawaban AI sebelumnya beserta sumbernya.
  await expect(summary.getByRole("listitem")).toContainText(
    /tidak menerima COD.*Sumber: FAQ Lemari Senja/s,
  );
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
