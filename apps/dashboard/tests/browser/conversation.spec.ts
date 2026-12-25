import { expect, type Page, test } from "@playwright/test";
import {
  axe,
  login,
  mock,
  neverReloaded,
  noSideScroll,
  openConversation,
  reply,
} from "./helpers";

const summary = (page: Page) => page.getByRole("region", { name: "Ringkasan" });
const resolve = (page: Page) =>
  page.getByRole("button", { name: "Tandai selesai" });
const send = (page: Page) =>
  page.getByRole("button", { name: "Kirim balasan" });

test.beforeEach(async ({ page }) => {
  await login(page);
});

test("ringkasan mendahului riwayat berlabel dan pesan HTML tetap teks", async ({
  page,
}) => {
  const id = await openConversation(page, "jahitan sobek");
  const log = page.getByRole("log");
  await expect(summary(page)).toContainText("Dibuat AI");
  await expect(summary(page)).toContainText("jahitan sobek");
  await expect(
    summary(page).getByRole("heading", { name: "Yang sudah dijawab AI" }),
  ).toBeVisible();
  const previous = summary(page).getByRole("listitem");
  await expect(previous).toContainText("Harga Kemeja Linen Sore Rp189.000.");
  await expect(previous).toContainText("Sumber: Katalog, Kemeja Linen Sore");
  await expect(summary(page).or(log)).toHaveText([
    /Ringkasan/,
    /Kemeja Linen Sore/,
  ]);
  await expect(log.getByText("Pelanggan", { exact: true })).toHaveCount(2);
  const answer = log
    .getByRole("listitem")
    .filter({ hasText: "Harga Kemeja Linen Sore Rp189.000." });
  await expect(answer.getByText("Asisten AI", { exact: true })).toBeVisible();
  await expect(answer).toContainText("Sumber: Katalog, Kemeja Linen Sore");
  const html = "<img src=x onerror=alert(1)>";
  await mock(page, `message?handoff=${id}`, html);
  await expect(log.getByText(html, { exact: true })).toBeVisible();
  await expect(log.getByRole("img")).toHaveCount(0);

  await page.getByRole("link", { name: "Kembali ke antrean" }).click();
  await openConversation(page, "LS-72");
  await expect(summary(page)).not.toContainText("Yang sudah dijawab AI");
  await expect(log.getByText("Admin", { exact: true })).toBeVisible();
  const dates = log.getByRole("listitem").filter({
    hasText: /^(Senin|Selasa|Rabu|Kamis|Jumat|Sabtu|Minggu),? \d+ /,
  });
  await expect(dates).toHaveCount(2);
  expect(new Set(await dates.allTextContents()).size).toBe(2);
});

test("ringkasan hanya mencantumkan jawaban AI sebelum percakapan dialihkan", async ({
  page,
}) => {
  await page.route("**/admin/handoffs/*", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.messages.push({
      ...json.messages[1],
      id: crypto.randomUUID(),
      seq: 99,
      body: "Stoknya ditambah pekan depan.",
      created_at: new Date().toISOString(),
    });
    await route.fulfill({ response, json });
  });
  await openConversation(page, "jahitan sobek");
  await expect(page.getByRole("log")).toContainText("Stoknya ditambah");
  await expect(summary(page).getByRole("listitem")).toHaveCount(1);
  await expect(summary(page)).not.toContainText("Stoknya ditambah");
});

test("ringkasan menyusul tanpa mengganggu tulisan dan Ctrl+Enter mengirim balasan pertama", async ({
  page,
}) => {
  const id = await openConversation(page, "toko fisiknya");
  await expect(summary(page)).toContainText("Ringkasan sedang dibuat.");
  await expect(page.getByRole("log")).toContainText("Ada toko fisiknya nggak?");
  const field = reply(page);
  await field.fill("Halo!");
  await field.press("Enter");
  await expect(field).toHaveValue("Halo!\n");
  await mock(page, `summary?handoff=${id}`, "Pelanggan mencari toko fisik.");
  await expect(summary(page)).toContainText("Pelanggan mencari toko fisik.");
  await expect(summary(page)).toContainText("Dibuat AI");
  await expect(field).toHaveValue("Halo!\n");
  await page.keyboard.insertText("Kami melayani secara daring.");
  await page.keyboard.press("Control+Enter");
  await expect(page.getByRole("log")).toContainText(
    "Halo! Kami melayani secara daring.",
  );
  await expect(page.getByText("Ditangani", { exact: true })).toBeVisible();
  await expect(field).toHaveValue("");
  await expect(field).toBeFocused();
  expect(await neverReloaded(page)).toBe(true);
});

test("ringkasan gagal mengutip pesan terakhir dan tetap bisa dibalas", async ({
  page,
}) => {
  await openConversation(page, "Rok Plisket Kala");
  await expect(summary(page)).toContainText("Ringkasan AI tidak tersedia.");
  await expect(summary(page).getByRole("blockquote")).toHaveText(
    "Rok Plisket Kala muat pinggang 85 cm?",
  );
  await expect(summary(page)).not.toContainText("Dibuat AI");
  await reply(page).fill("Saya cek ukurannya.");
  await send(page).click();
  await expect(page.getByRole("log")).toContainText("Saya cek ukurannya.");
});

test("draf bertahan saat dimuat ulang dan respons hilang tidak menggandakan balasan", async ({
  page,
}) => {
  const id = await openConversation(page, "toko fisiknya");
  const body = "Saat ini kami hanya melayani secara daring.";
  await reply(page).fill(body);
  await page.reload();
  await expect(reply(page)).toHaveValue(body);
  await page.route(
    "**/handoffs/*/messages",
    async (route) => {
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      await route.abort();
    },
    { times: 1 },
  );
  await expect(summary(page)).toContainText("Ringkasan sedang dibuat.");
  await send(page).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Balasan belum pasti terkirim. Server tidak bisa dihubungi. Periksa koneksi internet. Kirim lagi saja, pelanggan tetap hanya menerimanya sekali.",
  );
  await expect(reply(page)).toHaveValue(body);
  await page.reload();
  await expect(page.getByRole("log").getByText(body)).toHaveCount(1);
  await expect(reply(page)).toHaveValue(body);
  await send(page).click();
  await expect(reply(page)).toHaveValue("");
  await expect(page.getByRole("log").getByText(body)).toHaveCount(1);
  const replies = await mock(page, `replies?handoff=${id}`);
  expect(await replies.json()).toBe(1);
});

test("percakapan yang dibalas langsung selesai dan hanya bisa dibaca", async ({
  page,
}) => {
  const name = "langsung dengan admin";
  await openConversation(page, name);
  await resolve(page).click();
  await expect(page).toHaveURL("/");
  await expect(
    page.getByText(
      "Percakapan ditandai selesai. AI kembali melayani pelanggan.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("link", { name })).toHaveCount(0);
  await page.getByRole("link", { name: "Selesai", exact: true }).click();
  await openConversation(page, name);
  await expect(page.getByText("Selesai", { exact: true })).toBeVisible();
  await expect(reply(page)).toHaveCount(0);
  await expect(resolve(page)).toHaveCount(0);
});

test("Batal menjaga percakapan yang belum dibalas dan mengembalikan fokus", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const id = await openConversation(page, "jahitan sobek");
  const word = "a".repeat(200);
  await mock(page, `message?handoff=${id}`, word);
  await expect(page.getByRole("log").getByText(word)).toBeVisible();
  await axe(page);
  await noSideScroll(page);
  await resolve(page).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Pesan terakhir pelanggan belum dibalas.");
  await axe(page);
  await noSideScroll(page);
  await dialog.getByRole("button", { name: "Batal" }).click();
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(`/percakapan/${id}`);
  await expect(page.getByText("Menunggu", { exact: true })).toBeVisible();
  await expect(resolve(page)).toBeFocused();
});

test("pesan yang datang saat dialog terbuka membatalkan penyelesaian dan menjaga tulisan", async ({
  page,
}) => {
  const id = await openConversation(page, "langsung dengan admin");
  await reply(page).fill("Sebentar ya.");
  await resolve(page).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Balasan yang kamu tulis belum dikirim");
  await mock(page, `message?handoff=${id}`, "Barangnya juga salah warna.");
  // Riwayat di belakang dialog sudah memuatnya, tetapi admin belum membacanya.
  await expect(page.getByText("Barangnya juga salah warna.")).toBeVisible();
  await dialog.getByRole("button", { name: "Tandai selesai" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Ada pesan baru dari pelanggan. Baca dulu sebelum menandai selesai.",
  );
  await expect(page).toHaveURL(`/percakapan/${id}`);
  await expect(reply(page)).toHaveValue("Sebentar ya.");
});

test("balasan yang ditolak server disebut belum terkirim", async ({ page }) => {
  await openConversation(page, "langsung dengan admin");
  await reply(page).fill("a".repeat(2001));
  await send(page).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Balasan belum terkirim. Balasan maksimal 2000 karakter.",
  );
});

test("ID tidak dikenal dan ID tidak valid menawarkan jalan kembali ke antrean", async ({
  page,
}) => {
  await page.route("**/handoffs/bukan-uuid", (route) =>
    route.fulfill({
      status: 422,
      json: { error: { code: "validation_error", message: "ID tidak valid." } },
    }),
  );
  for (const id of [crypto.randomUUID(), "bukan-uuid"]) {
    await page.goto(`/percakapan/${id}`);
    await expect(
      page.getByRole("heading", { name: /tidak ditemukan/i }),
    ).toBeVisible();
    await page.getByRole("link", { name: "Buka antrean" }).click();
    await expect(page).toHaveURL("/");
  }
});
