import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests/browser",
  fullyParallel: true,
  workers: 4,
  timeout: 20_000,
  reporter: "line",
  use: {
    channel: "chrome",
    baseURL: "http://localhost:5176",
    timezoneId: "Asia/Jakarta",
  },
  webServer: {
    command: "bun run mock",
    url: "http://localhost:5176/healthz",
    reuseExistingServer: false,
  },
});
