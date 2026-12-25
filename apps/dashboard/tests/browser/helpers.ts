import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, type Route } from "@playwright/test";

export async function login(page: Page, email = "raka@lemarisenja.test") {
  if (page.url() === "about:blank") await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Kata sandi").fill("kata-sandi-fiktif");
  // Saat WebSocket tersambung, dashboard menyelaraskan data sekali lagi.
  // Tunggu agar sinkronisasi awal tidak ikut mengambil event yang sedang diuji.
  const synced = page
    .waitForEvent("websocket")
    .then(() => page.waitForResponse("**/admin/me"));
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByRole("navigation", { name: "Utama" })).toBeVisible();
  await synced;
  await page.evaluate(() => {
    Object.assign(window, { stillHere: true });
  });
}

export const neverReloaded = (page: Page) =>
  page.evaluate(() => "stillHere" in window);

export async function mock(page: Page, action: string, body?: string) {
  const path = `/mock/${action}`;
  const response = action.startsWith("replies?")
    ? await page.request.get(path)
    : await page.request.post(path, { data: body });
  expect(response.ok(), action).toBe(true);
  return response;
}

export async function hold(page: Page, url: string | RegExp) {
  let capture: (route: Route) => void;
  const pending = new Promise<Route>((resolve) => {
    capture = resolve;
  });
  await page.route(url, (route) => capture(route), { times: 1 });
  return async () => (await pending).continue();
}

export const reply = (page: Page) => page.getByLabel("Balasan untuk pelanggan");

export async function openConversation(page: Page, name: string) {
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("log")).toBeVisible();
  return new URL(page.url()).pathname.split("/").at(-1);
}

export async function axe(page: Page) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.allSettled(document.getAnimations().map((a) => a.finished));
  });
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    result.violations.map((v) => [v.id, v.nodes.map((n) => n.failureSummary)]),
  ).toEqual([]);
}

export async function noSideScroll(page: Page) {
  const overflow = await page.evaluate(() =>
    [
      document.documentElement,
      ...document.querySelectorAll('[role="dialog"], [role="alertdialog"]'),
    ].map((el) => el.scrollWidth - el.clientWidth),
  );
  expect(Math.max(...overflow)).toBeLessThanOrEqual(0);
}
