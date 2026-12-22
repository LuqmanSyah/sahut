import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests/browser",
  fullyParallel: true,
  workers: 4,
  timeout: 20_000,
  reporter: "line",
  use: { channel: "chrome", baseURL: "http://localhost:5173" },
  webServer: [
    {
      command: "bun run preview",
      url: "http://localhost:5173",
      reuseExistingServer: false,
    },
    {
      command: "bun tests/mock-api.ts",
      url: "http://localhost:8100/healthz",
      reuseExistingServer: false,
    },
  ],
});
