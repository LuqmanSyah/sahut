import {
  type Browser,
  type BrowserContext,
  expect,
  type Locator,
  type Page,
} from "@playwright/test";

export async function login(browser: Browser) {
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

export const neverReloaded = (page: Page) =>
  page.evaluate(() => "stillHere" in window);

/** Pelanggan di browser lain, dengan widget yang terbuka. */
export async function visit(context: BrowserContext) {
  const page = await context.newPage();
  await page.goto("/toko/");
  await page.locator(".launcher").click();
  await expect(page.getByRole("textbox", { name: "Pesan" })).toBeEditable();
  return page;
}

export async function ask(shop: Page, text: string) {
  const send = shop.getByRole("button", { name: "Kirim", exact: true });
  await expect(send).toBeEnabled();
  await shop.getByRole("textbox", { name: "Pesan" }).fill(text);
  await send.click();
}

export const history = (shop: Page) => shop.locator(".history");

/** Unggah lewat dialog yang sedang terbuka, lalu tunggu dialognya tertutup. */
export async function upload(
  page: Page,
  file: Parameters<Locator["setInputFiles"]>[0],
  submit = "Unggah dokumen",
) {
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("File", { exact: true }).setInputFiles(file);
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: submit }).click();
  await expect(dialog).toBeHidden();
}
