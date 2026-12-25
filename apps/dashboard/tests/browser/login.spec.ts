import { expect, test } from "@playwright/test";
import {
  axe,
  hold,
  login,
  mock,
  noSideScroll,
  openConversation,
  reply,
} from "./helpers";

test("masuk menunggu pemeriksaan, menjaga email dan menampilkan batas percobaan", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await page.goto("/login");
  const email = page.getByLabel("Email");
  await expect(email).toBeVisible();
  await axe(page);
  await noSideScroll(page);
  const path = "**/api/v1/admin/login";
  const release = await hold(page, path);
  await email.fill("raka@lemarisenja.test");
  await page.getByLabel("Kata sandi").fill("salah");
  const submit = page.getByRole("button", { name: "Masuk" });
  await submit.click();
  await expect(
    page.getByRole("button", { name: "Memeriksa...", exact: true }),
  ).toBeDisabled();
  await release();
  const alert = page.getByRole("alert");
  await expect(alert).toHaveText("Email atau kata sandi salah.");
  await expect(email).toHaveValue("raka@lemarisenja.test");
  await axe(page);
  await noSideScroll(page);
  const message = "Terlalu banyak percobaan masuk. Coba lagi dalam 15 menit.";
  await page.route(path, (route) =>
    route.fulfill({
      status: 429,
      json: { error: { code: "rate_limited", message } },
    }),
  );
  await submit.click();
  await expect(alert).toHaveText(message);
  await page.unroute(path);
  await login(page);
});

test("masuk kembali ke dokumen dan sesi aktif melewati login", async ({
  page,
}) => {
  await page.goto("/dokumen");
  await expect(page).toHaveURL("/login?kembali=%2Fdokumen");
  await login(page);
  await expect(page).toHaveURL("/dokumen");
  await expect(
    page.getByRole("heading", { name: "Dokumen", exact: true }),
  ).toBeVisible();
  await page.goto("/login");
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("heading", { name: "Antrean" })).toBeVisible();
});

for (const target of [
  "https://jahat.test/",
  "//jahat.test",
  "/..//jahat.test",
]) {
  test(`masuk mengabaikan tujuan luar ${target}`, async ({ page }) => {
    await page.goto(`/login?kembali=${target}`);
    await login(page);
    await expect(page).toHaveURL("/");
  });
}

test("masuk ulang setelah sesi habis memulihkan percakapan dan draf", async ({
  page,
}) => {
  await login(page);
  await openConversation(page, "jahitan sobek");
  const url = page.url();
  const draft = "Boleh kirim foto jahitannya?";
  await reply(page).fill(draft);
  const rejected = page.waitForResponse("**/handoffs/*/messages");
  await mock(page, "expire");
  await page.keyboard.press("Control+Enter");
  expect((await rejected).status()).toBe(401);
  await expect(page).toHaveURL(/\/login\?kembali=/);
  await login(page);
  await expect(page).toHaveURL(url);
  await expect(reply(page)).toHaveValue(draft);
});

test("keluar menghapus draf dan menutup akses antrean", async ({ page }) => {
  await login(page);
  await openConversation(page, "bicara langsung");
  await page.getByRole("button", { name: "Tandai selesai" }).click();
  const notice = page.getByText("Percakapan ditandai selesai.");
  await expect(notice).toBeVisible();
  const id = await openConversation(page, "jahitan sobek");
  const stored = () =>
    page.evaluate((key) => sessionStorage.getItem(key), `sahut:tulisan:${id}`);
  await reply(page).fill("Kami cek dulu.");
  expect(await stored()).toBe("Kami cek dulu.");
  await page.getByRole("button", { name: "Keluar" }).click();
  await expect(page).toHaveURL("/login");
  expect(await stored()).toBeNull();
  await login(page, "kosong@lemarisenja.test");
  await expect(notice).toHaveCount(0);
  await page.getByRole("button", { name: "Keluar" }).click();
  await expect(page).toHaveURL("/login");
  await page.goto("/");
  await expect(page).toHaveURL("/login");
  await expect(page.getByLabel("Email")).toBeVisible();
});
