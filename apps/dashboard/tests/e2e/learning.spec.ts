import { type Browser, expect, type Page, test } from "@playwright/test";
import { ask, history, login, neverReloaded, upload, visit } from "./helpers";

/** Pelanggan baru di browsernya sendiri bertanya satu kali. */
async function askAsNewCustomer(browser: Browser, question: string) {
  const shop = await visit(await browser.newContext());
  await ask(shop, question);
  return shop;
}

async function expectHandoff(shop: Page) {
  await expect(history(shop)).toContainText("saya teruskan ke admin");
  await shop.context().close();
}

test("jawaban admin dipakai AI hanya setelah disetujui", async ({
  browser,
}) => {
  const admin = await login(browser);
  await admin.getByRole("link", { name: "Pertanyaan" }).click();
  // Komplain dan pertanyaan pesanan dari test lain tidak masuk daftar (FR-17).
  await expect(admin.getByText("Tidak ada pertanyaan baru.")).toBeVisible();

  const first = "Ada toko fisiknya nggak?";
  await expectHandoff(await askAsNewCustomer(browser, first));
  await admin.getByRole("link", { name: first }).click();
  await admin
    .getByLabel("Pertanyaan", { exact: true })
    .fill("Apakah Lemari Senja punya toko fisik?");
  const answer = "Belum ada toko fisik. Kami hanya melayani pembelian online.";
  await admin.getByLabel("Jawaban", { exact: true }).fill(answer);
  await admin.getByRole("button", { name: "Simpan draf" }).click();
  await expect(admin.getByText("Draf disimpan.")).toBeVisible();

  // Draf belum dipakai AI (AB-08).
  await expectHandoff(
    await askAsNewCustomer(browser, "Lemari Senja ada toko offline?"),
  );
  await admin.getByRole("button", { name: "Setujui dan pakai" }).click();
  await expect(admin.getByText("Jawaban disetujui")).toBeVisible();

  const shop = await askAsNewCustomer(
    browser,
    "Mau lihat langsung, toko offline-nya di mana?",
  );
  await expect(history(shop)).toContainText(answer);
  await expect(history(shop)).toContainText("Jawaban admin");
  await shop.context().close();

  // FR-24: jawaban yang dinonaktifkan tidak dipakai lagi.
  await admin.getByRole("link", { name: "Disetujui" }).click();
  await admin.getByRole("link", { name: "punya toko fisik" }).click();
  await admin.getByRole("button", { name: "Nonaktifkan" }).click();
  await expect(admin.getByText("Jawaban dinonaktifkan.")).toBeVisible();
  await expectHandoff(
    await askAsNewCustomer(browser, "Toko offline-nya di kota mana?"),
  );
  expect(await neverReloaded(admin)).toBe(true);
  await admin.context().close();
});

test("versi baru menggantikan dokumen lama mulai pertanyaan berikutnya", async ({
  browser,
}) => {
  const gift = (answer: string) => ({
    name: "kado.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(
      `# Layanan Kado\n\n## Bisa dibungkus kado?\n${answer}\n`,
    ),
  });
  const admin = await login(browser);
  await admin.getByRole("link", { name: "Dokumen" }).click();
  await admin.getByRole("button", { name: "Unggah dokumen" }).click();
  await upload(admin, gift("Bungkus kado gratis."));
  const row = admin.getByRole("listitem").filter({ hasText: "Layanan Kado" });
  await expect(row).toContainText("Aktif");
  const shop = await askAsNewCustomer(browser, "Bisa dibungkus kado?");
  await expect(history(shop)).toContainText("Bungkus kado gratis.");

  await row.getByRole("button", { name: "Ganti" }).click();
  await upload(
    admin,
    gift("Bungkus kado sedang tidak tersedia."),
    "Unggah versi baru",
  );
  await expect(row).toContainText("versi 2");
  await expect(row).not.toContainText("sedang diproses");
  await ask(shop, "Jadi bisa dibungkus kado?");
  await expect(history(shop)).toContainText("sedang tidak tersedia");

  await row.getByRole("button", { name: "Nonaktifkan" }).click();
  await admin
    .getByRole("alertdialog")
    .getByRole("button", { name: "Nonaktifkan" })
    .click();
  await expect(row).toContainText("Nonaktif");
  await ask(shop, "Kalau bungkus kado biasa?");
  await expectHandoff(shop);
  expect(await neverReloaded(admin)).toBe(true);
  await admin.context().close();
});
