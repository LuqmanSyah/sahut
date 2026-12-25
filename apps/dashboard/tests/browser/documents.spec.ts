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
  ]);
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
      "nama,harga,bahan,warna,ukuran,stok\nRok,100,Katun,Biru,M,1\nRok,x,Katun,Biru,S,2",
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
  await submit.click();
  await expect(dialog.getByRole("alert")).toHaveText(
    "Baris 3: harga harus berupa angka.",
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
