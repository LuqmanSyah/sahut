import { defineConfig } from "@playwright/test";

// API asli, database asli, LLM dan embedding tiruan. Satu worker, karena
// semua test memakai toko dan admin yang sama.
export default defineConfig({
  testDir: "tests/e2e",
  workers: 1,
  timeout: 30_000,
  reporter: "line",
  use: {
    channel: "chrome",
    baseURL: "http://localhost:8200",
    timezoneId: "Asia/Jakarta",
  },
  webServer: {
    command: "uv run python tests/e2e_server.py",
    cwd: "../../backend",
    url: "http://localhost:8200/healthz",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
