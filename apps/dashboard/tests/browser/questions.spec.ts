import { expect, type Page, test } from "@playwright/test";
import { axe, hold, login, mock, neverReloaded, noSideScroll } from "./helpers";

const shop = "Ada toko fisiknya nggak?";
const skirt = "Kapan stok Rok Plisket Kala ditambah?";
const shirt = "Kapan stok Kemeja Linen Sore ditambah?";
const saved = "Draf disimpan. AI belum memakainya.";
const approved = "Jawaban disetujui dan dipakai AI.";
const link = (page: Page, name: string) => page.getByRole("link", { name });
const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
const title = (page: Page) => page.getByRole("heading", { level: 1 });
const question = (page: Page) =>
  page.getByRole("textbox", { name: "Pertanyaan" });
const answer = (page: Page) => page.getByRole("textbox", { name: "Jawaban" });
const row = (page: Page, hasText: string) =>
  page.getByRole("listitem").filter({ hasText });

/** Ubah draf yang sedang dibuka, seperti dari tab atau perangkat lain. */
async function saveElsewhere(page: Page, answer: string, text = shop) {
  const id = page.url().split("/").at(-1);
  const path = `/api/v1/admin/failed-questions/${id}/draft`;
  const change = await page.request.put(path, {
    data: { question: text, answer },
  });
  expect(change.ok()).toBe(true);
}

async function openShop(page: Page) {
  await login(page);
  await link(page, "Pertanyaan").click();
  await link(page, shop).click();
  await expect(title(page)).toHaveText("Tulis jawaban");
}

test("pertanyaan diperjelas dan disetujui tanpa mengubah pesan pelanggan", async ({
  page,
}) => {
  await login(page);
  const conversation = await link(page, shop).getAttribute("href");
  expect(conversation).toMatch(/^\/percakapan\//);
  await link(page, "Pertanyaan").click();
  await expect(link(page, "Baru")).toHaveAttribute("aria-current", "page");
  await expect(row(page, shop)).toContainText("Jawaban tidak ada di dokumen");
  await link(page, shop).click();
  await expect(title(page)).toBeFocused();
  await expect(question(page)).toHaveValue(shop);
  await expect(link(page, "Buka percakapannya")).toHaveAttribute(
    "href",
    String(conversation),
  );
  const clarified = "Apakah Lemari Senja punya toko fisik?";
  const body = "Saat ini kami hanya melayani secara daring.";
  await question(page).fill(clarified);
  await answer(page).fill(body);
  await button(page, "Simpan draf").click();
  await expect(page.getByText(saved)).toBeVisible();
  await expect(page.getByText("Draf", { exact: true })).toBeVisible();
  await expect(page.getByRole("blockquote")).toHaveText(shop);
  await link(page, "Kembali ke daftar pertanyaan").click();
  await expect(page.getByText("Tidak ada pertanyaan baru.")).toBeVisible();
  await link(page, "Draf").click();
  await expect(row(page, clarified)).toContainText(body);
  await link(page, clarified).click();
  await expect(answer(page)).toHaveValue(body);
  await button(page, "Setujui dan pakai").click();
  await expect(page).toHaveURL("/pertanyaan");
  await expect(page.getByText(approved)).toBeVisible();
  await link(page, "Disetujui").click();
  await expect(row(page, clarified)).toContainText("Dipakai AI");
  await expect(row(page, clarified)).toContainText(body);
});

test("persetujuan gagal menjelaskan kesalahan dan menyimpan draf untuk diperbaiki", async ({
  page,
}) => {
  await openShop(page);
  const text = "Jawaban ini gagal diproses.";
  const message =
    "Jawaban belum dipakai AI karena gagal diproses. Drafnya tetap tersimpan, jadi coba setujui lagi.";
  await answer(page).fill(text);
  await button(page, "Setujui dan pakai").click();
  const alert = page.getByRole("alert");
  await expect(alert).toHaveText(message);
  await expect(answer(page)).toHaveValue(text);
  await page.reload();
  await expect(page.getByText("Draf", { exact: true })).toBeVisible();
  await expect(answer(page)).toHaveValue(text);
  await answer(page).fill("Kami hanya melayani secara daring.");
  await button(page, "Setujui dan pakai").click();
  await expect(page).toHaveURL("/pertanyaan");
  await expect(page.getByText(approved)).toBeVisible();
});

test("draf yang berubah di tab lain ditampilkan dulu sebelum disetujui", async ({
  page,
}) => {
  await openShop(page);
  const approve = button(page, "Setujui dan pakai");
  const changed = page.getByText(
    "Draf yang tersimpan berbeda dari yang kamu lihat. Periksa lagi, lalu setujui.",
  );
  await answer(page).fill("Saat ini hanya daring.");
  const release = await hold(page, "**/failed-questions/*/approve");
  const pending = page.waitForRequest("**/failed-questions/*/approve");
  await approve.click();
  await pending;
  await saveElsewhere(page, "Toko ada di Jalan Senja.");
  await release();
  await expect(changed).toBeVisible();
  await expect(answer(page)).toHaveValue("Toko ada di Jalan Senja.");

  // Halaman ini belum tahu drafnya berubah lagi, jadi tidak boleh menimpanya.
  await saveElsewhere(page, "Toko ada di Jalan Fajar.");
  await approve.click();
  await expect(answer(page)).toHaveValue("Toko ada di Jalan Fajar.");
  await expect(changed).toBeVisible();
  await approve.click();
  await expect(page).toHaveURL("/pertanyaan");
  await link(page, "Disetujui").click();
  await expect(row(page, shop)).toContainText("Toko ada di Jalan Fajar.");
});

test("kolom yang belum diubah mengikuti draf terbaru tanpa menimpa tulisan", async ({
  page,
}) => {
  await openShop(page);
  const mine = "Saat ini hanya daring.";
  await answer(page).fill(mine);
  await saveElsewhere(page, "Di Jalan Senja.", "Di mana tokonya?");
  await mock(page, "question", "Ada parkirnya?");
  await expect(question(page)).toHaveValue("Di mana tokonya?");
  await expect(answer(page)).toHaveValue(mine);
});

test("jawaban lama tetap dipakai sampai dinonaktifkan atau diganti", async ({
  page,
}) => {
  await login(page);
  await link(page, "Pertanyaan").click();
  await link(page, "Disetujui").click();
  await link(page, skirt).click();
  const panel = page.getByRole("region", { name: "Jawaban yang dipakai AI" });
  const next = "Stok ditambah setiap Selasa.";
  await answer(page).fill(next);
  await button(page, "Simpan draf").click();
  await expect(page.getByText(saved)).toBeVisible();
  await expect(panel).toContainText(
    "Stok Rok Plisket Kala ditambah setiap Senin.",
  );
  await link(page, "Kembali ke daftar pertanyaan").click();
  await link(page, "Disetujui").click();
  await expect(row(page, skirt)).toContainText(
    "Ada perubahan yang belum disetujui.",
  );
  await link(page, skirt).click();
  await expect(answer(page)).toHaveValue(next);
  const deactivate = button(page, "Nonaktifkan");
  await deactivate.click();
  await expect(page.getByText("Nonaktif", { exact: true })).toBeVisible();
  await expect(deactivate).toHaveCount(0);
  await expect(title(page)).toBeFocused();
  await button(page, "Setujui dan pakai").click();
  await expect(page).toHaveURL("/pertanyaan");
  await link(page, "Disetujui").click();
  await expect(row(page, skirt)).toContainText("Dipakai AI");
  await expect(row(page, skirt)).toContainText(next);
  await expect(row(page, skirt)).not.toContainText("Ada perubahan");
});

test("abaikan dan kembalikan dari daftar atau halaman jawaban menjaga draf", async ({
  page,
}) => {
  await login(page);
  await link(page, "Pertanyaan").click();
  const item = row(page, shop);
  await item.getByRole("button", { name: /Abaikan/ }).click();
  await expect(item).toHaveCount(0);
  await expect(title(page)).toBeFocused();
  await expect(page.getByText("Pertanyaan diabaikan.")).toBeVisible();
  await link(page, "Diabaikan").click();
  await item.getByRole("button", { name: /Kembalikan/ }).click();
  await expect(item).toHaveCount(0);
  await expect(title(page)).toBeFocused();
  await expect(page.getByText("Pertanyaan dikembalikan.")).toBeVisible();
  await link(page, "Baru").click();
  await expect(item).toBeVisible();
  await link(page, "Draf").click();
  await link(page, shirt).click();
  await button(page, "Abaikan").click();
  await expect(page).toHaveURL("/pertanyaan");
  await expect(page.getByText("Pertanyaan diabaikan.")).toBeVisible();
  await link(page, "Diabaikan").click();
  await link(page, shirt).click();
  await expect(page.getByText("Diabaikan", { exact: true })).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(button(page, "Setujui dan pakai")).toHaveCount(0);
  await button(page, "Kembalikan").click();
  await expect(answer(page)).toHaveValue("Stok baru datang setiap awal bulan.");
  await expect(title(page)).toBeFocused();
  await expect(page.getByText("Pertanyaan dikembalikan.")).toBeVisible();
  await link(page, "Kembali ke daftar pertanyaan").click();
  await link(page, "Draf").click();
  await expect(link(page, shirt)).toBeVisible();
});

test("Muat lagi menambah 50 menjadi 60 dan pertanyaan baru langsung tampil sebagai teks", async ({
  page,
}) => {
  await login(page, "ramai@lemarisenja.test");
  await link(page, "Pertanyaan").click();
  const rows = page
    .getByRole("listitem")
    .filter({ has: page.getByRole("button", { name: /Abaikan/ }) });
  await expect(rows).toHaveCount(50);
  await expect(rows.first()).toContainText("Kapan produk 60 tersedia lagi?");
  await link(page, "Muat lagi").click();
  await expect(rows).toHaveCount(60);
  await expect(rows.last()).toContainText("Kapan produk 1 tersedia lagi?");
  const html = "<img src=x onerror=alert(1)>";
  await mock(page, "question", html);
  await expect(rows).toHaveCount(61);
  await expect(rows.first().getByRole("link")).toHaveText(`“${html}”`);
  await expect(page.getByRole("main").getByRole("img")).toHaveCount(0);
  expect(await neverReloaded(page)).toBe(true);
});

test("tulisan bertahan setelah muat ulang dan sesi habis sampai draf disimpan", async ({
  page,
}) => {
  await openShop(page);
  const url = page.url();
  const fields = [
    "Di mana toko Lemari Senja?",
    "Saat ini hanya daring.",
  ] as const;
  const stored = () =>
    page.evaluate(() =>
      ["question", "answer"].map((field) =>
        sessionStorage.getItem(
          `sahut:tulisan:${location.pathname.split("/").at(-1)}:${field}`,
        ),
      ),
    );
  await question(page).fill(fields[0]);
  await answer(page).fill(fields[1]);
  expect(await stored()).toEqual(fields);
  await page.reload();
  await expect(question(page)).toHaveValue(fields[0]);
  await expect(answer(page)).toHaveValue(fields[1]);
  const release = await hold(page, "**/failed-questions/*/draft");
  const rejected = page.waitForResponse("**/failed-questions/*/draft");
  await button(page, "Simpan draf").click();
  await expect(button(page, "Menyimpan...")).toBeDisabled();
  await mock(page, "expire");
  await release();
  expect((await rejected).status()).toBe(401);
  await expect(page).toHaveURL(/\/login\?kembali=/);
  await login(page);
  await expect(page).toHaveURL(url);
  await expect(question(page)).toHaveValue(fields[0]);
  await expect(answer(page)).toHaveValue(fields[1]);
  await button(page, "Simpan draf").click();
  await expect(page.getByText(saved)).toBeVisible();
  expect(await stored()).toEqual([null, null]);
});

test("jawaban terlalu panjang tetap ada dan email disamarkan setelah disimpan", async ({
  page,
}) => {
  await openShop(page);
  const long = "a".repeat(1501);
  await answer(page).fill(long);
  const response = page.waitForResponse("**/failed-questions/*/draft");
  await button(page, "Simpan draf").click();
  expect((await response).status()).toBe(422);
  await expect(page.getByRole("alert")).toHaveText(
    "Jawabannya terlalu panjang untuk dibaca AI sekaligus. Ringkas dulu.",
  );
  await expect(answer(page)).toHaveValue(long);
  await question(page).fill("  Bisa tanya ke toko@lemarisenja.test?  ");
  await answer(page).fill("  Hubungi admin@lemarisenja.test.  ");
  await button(page, "Simpan draf").click();
  await expect(page.getByText(saved)).toBeVisible();
  await expect(question(page)).toHaveValue("Bisa tanya ke [email disamarkan]?");
  await expect(answer(page)).toHaveValue("Hubungi [email disamarkan].");

  // Yang disamarkan harus dilihat dulu sebelum dipakai AI.
  await answer(page).fill("Tulis ke admin@lemarisenja.test.");
  await button(page, "Setujui dan pakai").click();
  await expect(page.getByRole("alert")).toContainText("berbeda");
  await expect(answer(page)).toHaveValue("Tulis ke [email disamarkan].");
  await button(page, "Setujui dan pakai").click();
  await expect(page.getByText(approved)).toBeVisible();
});

test("tulisan admin sebelumnya dibuang saat admin lain masuk di tab yang sama", async ({
  page,
}) => {
  await openShop(page);
  const mine = "Tulisan Raka.";
  await answer(page).fill(mine);
  const stored = () => page.evaluate(() => JSON.stringify(sessionStorage));
  await mock(page, "expire");
  await expect(page).toHaveURL(/\/login\?kembali=/);
  expect(await stored()).toContain(mine);
  await login(page, "kosong@lemarisenja.test");
  expect(await stored()).not.toContain(mine);
});

test("selama menyetujui, klik kedua dan tombol lain tidak mengirim apa pun", async ({
  page,
}) => {
  await openShop(page);
  await answer(page).fill("Tersedia daring saja.\nBelum ada toko fisik.");
  const requests: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/failed-questions/") && req.method() !== "GET")
      requests.push(req.method());
  });
  const release = await hold(page, "**/failed-questions/*/approve");
  const pending = page.waitForRequest("**/failed-questions/*/approve");
  await button(page, "Setujui dan pakai").click();
  await pending;
  const busy = button(page, "Menyetujui...");
  await expect(busy).toBeDisabled();
  await busy.dispatchEvent("click");
  for (const other of ["Simpan draf", "Abaikan"]) {
    await expect(button(page, other)).toBeDisabled();
    await button(page, other).dispatchEvent("click");
  }
  await release();
  await expect(page).toHaveURL("/pertanyaan");
  await expect(page.getByText(approved)).toBeVisible();
  expect(requests).toEqual(["PUT", "POST"]);
});

test("daftar bisa dicoba lagi setelah 503 dan tiap tab menjelaskan keadaan kosong", async ({
  page,
}) => {
  await login(page, "kosong@lemarisenja.test");
  await page.route(
    /\/admin\/failed-questions\?/,
    (route) =>
      route.fulfill({
        status: 503,
        json: { error: { code: "internal_error", message: "Server sibuk." } },
      }),
    { times: 1 },
  );
  await link(page, "Pertanyaan").click();
  await expect(title(page)).toHaveText("Pertanyaan tidak bisa dimuat");
  await button(page, "Coba lagi").click();
  await expect(page.getByText("Tidak ada pertanyaan baru.")).toBeVisible();
  await link(page, "Draf").click();
  await expect(
    page.getByText(
      "Tidak ada draf. Jawaban yang disimpan sebelum disetujui muncul di sini.",
    ),
  ).toBeVisible();
  await link(page, "Disetujui").click();
  await expect(
    page.getByText("Belum ada jawaban yang disetujui."),
  ).toBeVisible();
  await link(page, "Diabaikan").click();
  await expect(
    page.getByText("Tidak ada pertanyaan yang diabaikan."),
  ).toBeVisible();
  await page.goto(`/pertanyaan/${crypto.randomUUID()}`);
  await expect(title(page)).toHaveText("Pertanyaan tidak ditemukan.");
  await expect(link(page, "Buka antrean")).toHaveAttribute("href", "/");
});

test("empat tab dan halaman jawaban bisa dibaca di layar sempit", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await login(page);
  await link(page, "Pertanyaan").click();
  await expect(link(page, shop)).toBeVisible();
  const word = "a".repeat(200);
  await mock(page, "question", word);
  for (const [tab, name] of [
    ["Draf", shirt],
    ["Disetujui", "Apakah bisa dibungkus kado?"],
    ["Diabaikan", "Kalian jual sepatu juga?"],
    ["Baru", word],
  ] as const) {
    await link(page, tab).click();
    await expect(link(page, name)).toBeVisible();
    await axe(page);
    await noSideScroll(page);
    if (tab === "Draf") continue;
    await link(page, name).click();
    await expect(title(page)).toHaveText("Tulis jawaban");
    if (tab === "Disetujui") {
      await expect(
        page.getByText("Percakapannya sudah dihapus."),
      ).toBeVisible();
      await expect(link(page, "Buka percakapannya")).toHaveCount(0);
    }
    await axe(page);
    await noSideScroll(page);
    await link(page, "Kembali ke daftar pertanyaan").click();
  }
});
