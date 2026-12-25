import { expect, test } from "@playwright/test";
import { axe, hold, login, neverReloaded, noSideScroll } from "./helpers";

test("daftar dokumen menjelaskan status dan penyebab kegagalan", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await expect(page.getByRole("main").getByRole("listitem")).toHaveText([
    /FAQ Lemari Senja.*Aktif/,
    /Kebijakan Toko.*Aktif/,
    /Katalog.*Diproses/,
    /Katalog Lama.*Gagal.*Pemrosesan gagal\. Unggah ulang dokumennya\./,
    /Panduan Ukuran.*Aktif.*ukuran-baru\.md.*versi 2.*Pemrosesan gagal\. Unggah ulang dokumennya\..*AI masih memakai versi 1\./,
    /Kebijakan Promo.*Nonaktif.*promo\.md/,
  ]);
  const promo = page
    .getByRole("listitem")
    .filter({ hasText: "Kebijakan Promo" });
  await expect(promo.getByRole("button", { name: /Nonaktifkan/ })).toHaveCount(
    0,
  );
  await page.setViewportSize({ width: 320, height: 568 });
  await axe(page);
  await noSideScroll(page);
  await page.getByRole("button", { name: "Unggah dokumen" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await axe(page);
  await noSideScroll(page);
});

test("unggahan mengikuti jenis, mewajibkan data fiktif dan menjelaskan file yang ditolak", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await page.getByRole("button", { name: "Unggah dokumen" }).click();
  const dialog = page.getByRole("dialog");
  const file = dialog.getByLabel("File", { exact: true });
  await expect(file).toHaveAttribute("accept", ".md,.txt");
  await dialog.getByRole("radio", { name: "Katalog" }).check();
  await expect(file).toHaveAttribute("accept", ".csv");
  await file.setInputFiles({
    name: "rusak.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "nama,harga,bahan,warna,ukuran,stok\nRok,100,Katun,Biru,M,1\nRok,,Katun,Biru,S,2",
    ),
  });
  let uploads = 0;
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith("/admin/documents"))
      uploads++;
  });
  const submit = dialog.getByRole("button", { name: "Unggah dokumen" });
  await submit.click();
  const check = dialog.getByRole("checkbox", { name: /Isi file ini fiktif/ });
  await expect(check).toBeFocused();
  expect(uploads).toBe(0);
  await check.check();
  const release = await hold(page, "**/admin/documents");
  await submit.click();
  await expect(dialog.getByRole("progressbar")).toBeVisible();
  // Jika dialognya tertutup, alasan penolakannya tidak akan terbaca.
  await page.keyboard.press("Escape");
  await release();
  await expect(dialog.getByRole("alert")).toHaveText(
    "Baris 3: nilai wajib harga kosong.",
  );
  expect(uploads).toBe(1);
  await expect(dialog).toBeVisible();
  await dialog.getByRole("radio", { name: "Kebijakan" }).check();
  await expect(file).toHaveAttribute("accept", ".md,.txt");
});

test("dokumen pertama menampilkan progres lalu aktif tanpa muat ulang", async ({
  page,
}) => {
  await login(page, "kosong@lemarisenja.test");
  await page.getByRole("link", { name: "Dokumen" }).click();
  await expect(
    page.getByText(
      "Belum ada dokumen. AI belum bisa menjawab sampai ada dokumen aktif.",
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Unggah dokumen" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("File", { exact: true }).setInputFiles({
    name: "Pengiriman.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# Kapan paket dikirim?\nSetiap Senin."),
  });
  await dialog.getByRole("checkbox").check();
  const release = await hold(page, "**/admin/documents");
  await dialog.getByRole("button", { name: "Unggah dokumen" }).click();
  await expect(
    dialog.getByRole("button", { name: "Mengunggah..." }),
  ).toBeDisabled();
  await expect(
    dialog.getByRole("progressbar", { name: "Mengunggah dokumen" }),
  ).toBeVisible();
  await release();
  await expect(dialog).toBeHidden();
  const row = page.getByRole("listitem").filter({ hasText: "Pengiriman.md" });
  await expect(row).toContainText("Diproses");
  await expect(row).toContainText("Aktif");
  expect(await neverReloaded(page)).toBe(true);
});

test("AI memakai versi lama sampai penggantinya berhasil diproses", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await page.setViewportSize({ width: 320, height: 568 });
  const row = page
    .getByRole("listitem")
    .filter({ hasText: "FAQ Lemari Senja" });
  const replace = row.getByRole("button", { name: "Ganti FAQ Lemari Senja" });
  const deactivate = row.getByRole("button", { name: /Nonaktifkan/ });
  const dialog = page.getByRole("dialog", { name: "Ganti FAQ Lemari Senja" });
  const file = dialog.getByLabel("File", { exact: true });
  for (const [version, name] of [
    [2, "baru.md"],
    [3, "gagal.md"],
  ] as const) {
    await replace.click();
    await expect(file).toHaveAttribute("accept", ".md,.txt");
    await expect(dialog.getByRole("radio")).toHaveCount(0);
    if (version === 2) {
      await axe(page);
      await noSideScroll(page);
    }
    await file.setInputFiles({
      name,
      mimeType: "text/markdown",
      buffer: Buffer.from(
        "# FAQ Lemari Senja\n## Kapan paket dikirim?\nSetiap Senin.",
      ),
    });
    await dialog.getByRole("checkbox").check();
    await dialog.getByRole("button", { name: "Unggah versi baru" }).click();
    await expect(dialog).toBeHidden();
    await expect(replace).toBeFocused();
    await expect(row).toContainText(`${name}, versi ${version} diunggah`);
    await expect(row).toContainText(
      `Versi ${version} sedang diproses. AI masih memakai versi ${version - 1}.`,
    );
    await expect(replace).toBeDisabled();
    await expect(deactivate).toBeDisabled();
    await expect(replace).toBeEnabled();
    await expect(deactivate).toBeEnabled();
    await expect(row.getByText("Aktif", { exact: true })).toBeVisible();
    await expect(
      page.getByRole("status").filter({
        hasText: `Versi ${version} FAQ Lemari Senja ${version === 2 ? "sudah dipakai AI" : "gagal diproses"}.`,
      }),
    ).toBeVisible();
    if (version === 2) {
      await expect(row).not.toContainText("AI masih memakai");
      await expect(row).not.toContainText("Pemrosesan gagal");
    } else {
      await expect(row).toContainText(
        "Pemrosesan gagal. Unggah ulang dokumennya.",
      );
      await expect(row).toContainText("AI masih memakai versi 2.");
    }
  }
  expect(await neverReloaded(page)).toBe(true);
});

test("dokumen hanya dinonaktifkan setelah dikonfirmasi", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Dokumen" }).click();
  await page.setViewportSize({ width: 320, height: 568 });
  const row = page
    .getByRole("listitem")
    .filter({ hasText: "FAQ Lemari Senja" });
  const button = row.getByRole("button", {
    name: "Nonaktifkan FAQ Lemari Senja",
  });
  const dialog = page.getByRole("alertdialog", {
    name: "Nonaktifkan FAQ Lemari Senja?",
  });
  const confirm = dialog.getByRole("button", { name: "Nonaktifkan" });
  let requests = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/deactivate")) requests++;
  });
  await button.click();
  await expect(dialog).toBeVisible();
  await axe(page);
  await noSideScroll(page);
  await dialog.getByRole("button", { name: "Batal" }).click();
  await expect(button).toBeFocused();
  expect(requests).toBe(0);

  const message = "Dokumen ini masih diproses. Tunggu sampai selesai.";
  await page.route(
    "**/documents/*/deactivate",
    (route) =>
      route.fulfill({
        status: 409,
        json: { error: { code: "invalid_state", message } },
      }),
    { times: 1 },
  );
  await button.click();
  await confirm.click();
  await expect(row.getByRole("alert")).toHaveText(message);
  await expect(row.getByText("Aktif", { exact: true })).toBeVisible();

  await button.click();
  await confirm.click();
  await expect(row.getByText("Nonaktif", { exact: true })).toBeVisible();
  await expect(button).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Dokumen", exact: true }),
  ).toBeFocused();
  await expect(
    page.getByText("FAQ Lemari Senja dinonaktifkan. AI tidak memakainya lagi."),
  ).toBeVisible();
  expect(requests).toBe(2);
});
