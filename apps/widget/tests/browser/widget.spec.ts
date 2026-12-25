import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const api = "http://localhost:8100";
const tokenKey = `sahut:${api}:token`;
const launcher = (page: Page) => page.locator(".launcher");
const field = (page: Page) => page.getByRole("textbox", { name: "Pesan" });
const submit = (page: Page) =>
  page.getByRole("button", { name: "Kirim", exact: true });
const polite = (page: Page) => page.locator('[aria-live="polite"]');
const alert = (page: Page) => page.getByRole("alert");
const token = (page: Page) =>
  page.evaluate((key) => localStorage.getItem(key), tokenKey);

async function open(page: Page) {
  await page.goto("/polos");
  await launcher(page).click();
  await expect(field(page)).toBeEditable();
}
async function send(page: Page, text: string) {
  await expect(submit(page)).toBeEnabled();
  await field(page).fill(text);
  await field(page).press("Enter");
}
async function axe(page: Page) {
  // Kontras terbaca salah selama panel masih setengah transparan.
  await page
    .locator("dialog")
    .evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)));
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    result.violations.map((v) => [v.id, v.nodes.map((n) => n.failureSummary)]),
  ).toEqual([]);
}
test("tertutup tanpa permintaan, memuat, kosong, contoh dan sumber", async ({
  page,
}) => {
  const urls: string[] = [];
  page.on("request", (req) => {
    if (req.url().startsWith(api)) urls.push(req.url());
  });
  page.on("websocket", (ws) => urls.push(ws.url()));
  let release = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/widget/config", async (route) => {
    await gate;
    await route.continue();
  });
  await page.goto("/polos");
  await expect(launcher(page)).toHaveAccessibleName("Tanya toko");
  await axe(page);
  expect(urls).toEqual([]);
  await page.keyboard.press("Tab");
  await expect(launcher(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator(".skeleton")).toBeVisible();
  await expect(field(page)).toBeFocused();
  await expect(field(page)).not.toBeEditable();
  await axe(page);
  release();
  await expect(page.locator(".example")).toHaveCount(3);
  await expect(page.locator(".history")).toContainText("Halo! Saya asisten AI");
  await expect(page.locator(".notice")).toContainText("toko fiktif");
  await expect(polite(page)).toContainText("Jangan memasukkan data pribadi");
  await axe(page);
  await page.keyboard.press("Shift+Tab");
  await expect(page.locator(".example").last()).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Enter");
  await expect(field(page)).toBeFocused();
  await expect(page.locator(".ai small")).toHaveText(
    "Sumber: Katalog; Kemeja Linen Sore",
  );
  await expect(polite(page)).toContainText(
    "Asisten AI: Harga Kemeja Linen Sore Rp189.000. Sumber: Katalog; Kemeja Linen Sore",
  );
  await expect(page.locator(".notice")).toBeVisible();
  await expect(page.locator("time")).toHaveCount(2);
  await axe(page);
  await page.keyboard.press("Escape");
  await expect(launcher(page)).toBeFocused();
  await page.reload();
  await launcher(page).click();
  await expect(page.locator(".ai")).toHaveCount(1);
  await expect(polite(page)).toHaveText("");
  const secret = await token(page);
  expect(secret).toBeTruthy();
  expect(urls.some((url) => secret && url.includes(secret))).toBe(false);
  expect(
    urls.some((url) => url.startsWith("ws://localhost:8100/ws/widget")),
  ).toBe(true);
});

test("keyboard, IME, pesan kosong, batas titik kode dan AI memproses", async ({
  page,
}) => {
  let posts = 0;
  page.on("request", (req) => {
    if (req.method() === "POST") posts++;
  });
  await open(page);
  await field(page).press("Enter");
  await expect(alert(page)).toHaveText("Tulis pertanyaan dulu.");
  await field(page).fill("𐐀".repeat(400));
  await expect(page.locator(".counter")).toHaveText("400/500");
  await field(page).fill("𐐀".repeat(520));
  await expect(alert(page)).toHaveText(
    "Pesan terlalu panjang: 520 dari maksimal 500 karakter.",
  );
  await expect(field(page)).toHaveAttribute("aria-invalid", "true");
  await expect(submit(page)).toBeDisabled();
  await field(page).press("Enter");
  await axe(page);
  await field(page).fill("lama");
  await field(page).dispatchEvent("keydown", {
    key: "Enter",
    isComposing: true,
  });
  await field(page).press("Shift+Enter");
  await field(page).pressSequentially("harga");
  expect(posts).toBe(0);
  await page.keyboard.press("Tab");
  await expect(submit(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(submit(page)).toBeFocused();
  await expect(page.locator(".customer p")).toHaveText("lama\nharga");
  await expect(submit(page)).toBeDisabled();
  await expect(polite(page)).toContainText("AI sedang mengetik");
  await field(page).fill("selanjutnya");
  await field(page).press("Enter");
  await expect(field(page)).toHaveValue("selanjutnya");
  await axe(page);
  expect(posts).toBe(1);
  await expect(page.locator(".ai")).toHaveCount(1);
  await expect(submit(page)).toBeEnabled();
});

test("gangguan AI, menunggu admin, dilayani admin, selesai, kembali ke AI", async ({
  page,
}) => {
  await open(page);
  await send(page, "gangguan");
  await expect(page.locator(".system")).toContainText(
    "Asisten AI sedang tidak tersedia. Percakapan ini saya teruskan ke admin.",
  );
  await expect(page.locator(".header")).toContainText("Menunggu admin");
  await expect(page.locator(".header")).toContainText("Senin–Sabtu");
  await expect(page.locator(".header")).toContainText("Di luar jam kerja");
  await axe(page);
  await send(page, "balas");
  await expect(page.locator(".typing")).toHaveCount(0);
  await expect(page.locator(".admin strong")).toHaveText("Admin");
  await expect(page.locator(".header")).toContainText("Dilayani admin");
  await axe(page);
  await send(page, "selesai");
  await expect(page.locator(".header")).toContainText(
    "Percakapan selesai. Kirim pesan untuk bertanya lagi ke Asisten AI.",
  );
  await axe(page);
  await send(page, "harga");
  await expect(page.locator(".ai")).toHaveCount(1);
  await expect(page.locator(".header")).toContainText("Dilayani Asisten AI");
  await expect(page.locator("li.customer")).toHaveCount(4);
});

test("panel tertutup setelah muat ulang menerima tanda belum dibaca", async ({
  page,
  request,
}) => {
  await open(page);
  await send(page, "admin");
  await expect(page.locator(".system")).toContainText("teruskan ke admin");
  const key = await token(page);
  const ready = page.waitForResponse((r) => r.url().includes("after_seq=2"));
  await page.reload();
  await ready;
  for (const body of ["Bisa ditukar", "Silakan pilih ukuran"]) {
    const r = await request.post(`${api}/__test/messages`, {
      data: { token: key, sender: "admin", body },
    });
    expect(r.ok()).toBe(true);
  }
  await expect(launcher(page)).toHaveAccessibleName(
    "Tanya toko, 2 pesan belum dibaca",
  );
  await expect(page.locator(".badge")).toHaveText("2");
  await launcher(page).click();
  await expect(page.locator(".admin")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(launcher(page)).toHaveAccessibleName("Tanya toko");
});

test("gagal terkirim tetap bisa dikirim ulang setelah pesan baru", async ({
  page,
}) => {
  const requests: (string | null)[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST") requests.push(req.postData());
  });
  await open(page);
  await send(page, "gagal");
  await expect(page.locator(".failed")).toContainText("Gagal terkirim");
  await axe(page);
  await send(page, "harga");
  await expect(page.locator(".ai")).toHaveCount(1);
  await page.getByRole("button", { name: "Kirim ulang" }).click();
  await expect(field(page)).toBeFocused();
  await expect(page.locator(".ai")).toHaveCount(2);
  expect(requests[2]).toEqual(requests[0]);
  await expect(page.locator(".failed")).toHaveCount(0);
});
// Event untuk pesan sendiri ikut hilang, seperti saat sinyal putus setelah mengirim.
async function dropOwnEvents(page: Page) {
  await page.routeWebSocket("**/ws/widget", (ws) => {
    const server = ws.connectToServer();
    server.onMessage((event) => {
      if (!String(event).includes('"sender":"customer"')) ws.send(event);
    });
  });
}
for (const existing of [true, false]) {
  test(`respons hilang, kirim ulang satu kali, ada token ${existing}`, async ({
    page,
  }) => {
    await dropOwnEvents(page);
    await open(page);
    if (existing) {
      await send(page, "harga");
      await expect(page.locator(".ai")).toHaveCount(1);
    }
    await send(page, "hilang");
    await page.getByRole("button", { name: "Kirim ulang" }).click();
    await expect(page.locator(".ai")).toHaveCount(existing ? 2 : 1);
    await expect(
      page.locator(".customer p").filter({ hasText: "hilang" }),
    ).toHaveCount(1);
    await page.reload();
    await launcher(page).click();
    await expect(
      page.locator(".customer p").filter({ hasText: "hilang" }),
    ).toHaveCount(1);
  });
}
test("respons hilang, tetapi pesannya datang lewat WebSocket", async ({
  page,
}) => {
  await open(page);
  await send(page, "harga");
  await expect(page.locator(".ai")).toHaveCount(1);
  await send(page, "hilang");
  await expect(page.locator(".ai")).toHaveCount(2);
  await expect(page.locator(".failed")).toHaveCount(0);
  await expect(page.locator(".customer p")).toHaveText(["harga", "hilang"]);
});
test("respons hilang saat koneksi putus, tanda gagal hilang setelah tersambung", async ({
  page,
}) => {
  await dropOwnEvents(page);
  await open(page);
  await send(page, "harga");
  await expect(page.locator(".ai")).toHaveCount(1);
  await send(page, "hilang putus");
  await expect(alert(page)).toHaveText("Gagal terkirim");
  await expect(page.locator(".ai")).toHaveCount(2, { timeout: 11000 });
  await expect(page.locator(".failed")).toHaveCount(0);
  await expect(alert(page)).toHaveText("");
  await expect(page.locator(".customer p")).toHaveText([
    "harga",
    "hilang putus",
  ]);
});

test("429 mengembalikan tulisan, mengumumkan awal dan akhir saja", async ({
  page,
}) => {
  await open(page);
  await send(page, "batas");
  await expect(field(page)).toHaveValue("batas");
  await expect(alert(page)).toContainText("5 detik");
  await expect(page.locator(".example").first()).toBeDisabled();
  await expect(submit(page)).toBeDisabled();
  await axe(page);
  await expect(page.locator(".footer .error")).toContainText(/[1-4] detik/);
  await expect(alert(page)).toContainText("5 detik");
  await expect(submit(page)).toBeEnabled({ timeout: 6500 });
  await expect(polite(page)).toContainText("Pesan bisa dikirim lagi.");
});

test("409, lalu 422 dari server, menjaga tulisan", async ({ page }) => {
  await open(page);
  await send(page, "proses");
  await expect(alert(page)).toContainText("AI masih memproses");
  await expect(field(page)).toHaveValue("proses");
  await page.route("**/widget/conversations", (route) =>
    route.fulfill({
      status: 422,
      json: {
        error: {
          code: "message_too_long",
          message: "Pesan maksimal 10 karakter.",
        },
      },
    }),
  );
  await send(page, "pertanyaan baru");
  await expect(field(page)).toHaveValue("pertanyaan baru");
  await expect(alert(page)).toHaveText("Pesan maksimal 10 karakter.");
});
test("token tidak tersedia dan 401 saat mengirim", async ({ page }) => {
  await page.addInitScript(
    (key) => localStorage.setItem(key, "palsu"),
    tokenKey,
  );
  await open(page);
  await expect(alert(page)).toContainText("Percakapan lama tidak tersedia.");
  expect(await token(page)).toBeNull();
  await axe(page);
  await send(page, "harga");
  await expect(page.locator(".ai")).toHaveCount(1);
  await page.route("**/widget/conversation/messages", (route) =>
    route.fulfill({
      status: 401,
      json: {
        error: { code: "unauthorized", message: "Percakapan tidak tersedia." },
      },
    }),
  );
  await send(page, "masih ada?");
  await expect(field(page)).toHaveValue("masih ada?");
  await expect(page.locator("li")).toHaveCount(0);
  expect(await token(page)).toBeNull();
});
test("server mati lalu coba lagi", async ({ page }) => {
  await page.route("**/widget/config", (route) => route.abort(), { times: 1 });
  await page.goto("/polos");
  await launcher(page).click();
  await expect(alert(page)).toHaveText("Chat sedang tidak bisa dimuat.");
  await expect(field(page)).not.toBeEditable();
  await axe(page);
  await page.getByRole("button", { name: "Coba lagi" }).click();
  await expect(field(page)).toBeFocused();
  await expect(field(page)).toBeEditable();
});
test("koneksi putus, sinkronisasi sesudah sambung ulang", async ({ page }) => {
  await open(page);
  await send(page, "putus");
  await expect(page.locator(".connection")).toHaveText(
    "Menyambungkan ulang...",
  );
  await expect(field(page)).toBeEditable();
  await axe(page);
  await expect(page.locator(".ai")).toHaveCount(1, { timeout: 11000 });
  await expect(page.locator(".connection")).toHaveCount(0);
  await expect(page.locator(".customer")).toHaveCount(1);
});
test("AI berhenti mengetik tanpa jawaban", async ({ page }) => {
  await open(page);
  await send(page, "diam");
  await expect(alert(page)).toContainText(
    "Balasan belum diterima. Coba kirim pesan lagi.",
  );
  await expect(submit(page)).toBeEnabled();
});
test("email disamarkan, HTML dan Markdown tetap teks", async ({ page }) => {
  await open(page);
  await send(page, "html senja@example.invalid");
  await expect(page.locator(".customer p")).toHaveText(
    "html [email disamarkan]",
  );
  await expect(page.locator(".ai p")).toHaveText(
    "<img src=x onerror=alert(1)> **tebal**",
  );
  await expect(page.locator("li img,li a")).toHaveCount(0);
});

test.describe("layar kecil", () => {
  test.use({ deviceScaleFactor: 2, reducedMotion: "reduce" });
  for (const viewport of [
    { width: 320, height: 568 },
    { width: 640, height: 360 },
  ]) {
    test(`modal ${viewport.width} × ${viewport.height}, fokus dan CSS toko`, async ({
      page,
    }) => {
      await page.setViewportSize(viewport);
      await page.goto("/polos");
      await page.addStyleTag({
        content:
          "* {font-size:40px!important;color:red!important} button{display:none!important}",
      });
      await page.addScriptTag({ url: "/widget.js" });
      await expect(page.locator("[data-sahut-widget]")).toHaveCount(1);
      await launcher(page).click();
      await expect(field(page)).toBeEditable();
      await expect(field(page)).toBeFocused();
      await expect(field(page)).toHaveCSS("font-size", "16px");
      await expect(field(page)).toHaveCSS("color", "rgb(38, 35, 63)");
      await expect(page.locator("dialog:modal")).toHaveCSS(
        "animation-name",
        "none",
      );
      await send(page, "lama");
      await expect(page.locator(".typing span")).toHaveCSS(
        "animation-name",
        "none",
      );
      await field(page).fill("x".repeat(520));
      await expect(field(page)).toBeInViewport({ ratio: 1 });
      for (const selector of ["dialog", ".history", ".footer"]) {
        expect(
          await page
            .locator(selector)
            .evaluate((el) => el.scrollWidth <= el.clientWidth),
        ).toBe(true);
      }
      await page.setViewportSize({ width: 900, height: 800 });
      await expect(page.locator("dialog:modal")).toHaveCount(0);
      await expect(field(page)).toHaveValue("x".repeat(520));
      await expect(field(page)).toBeFocused();
      await page.setViewportSize(viewport);
      await expect(page.locator("dialog:modal")).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(launcher(page)).toBeFocused();
    });
  }
});

test("muat ulang tanpa balasan memeriksa REST setelah 30 detik", async ({
  page,
}) => {
  await page.clock.install();
  await open(page);
  await send(page, "diam");
  await expect(alert(page)).toContainText("Balasan belum diterima.");
  const connected = page.waitForResponse((r) =>
    r.url().includes("after_seq=1"),
  );
  await page.reload();
  await connected;
  await launcher(page).click();
  await expect(page.locator(".typing")).toBeVisible();
  const sync = page.waitForResponse((r) => r.url().includes("after_seq=1"));
  await page.clock.fastForward(31000);
  await sync;
  await expect(alert(page)).toContainText("Balasan belum diterima.");
  await expect(submit(page)).toBeEnabled();
});
