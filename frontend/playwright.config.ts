import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
const executablePath =
  process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ||
  (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
export default defineConfig({
  testDir: "./tests",
  timeout: 60000,
  expect: { timeout: 15000 },
  use: {
    baseURL: "http://127.0.0.1:5173",
    launchOptions: { executablePath, args: ["--no-sandbox"] },
  },
  webServer: [
    {
      // UI assertions must not depend on external provider uptime. The worker
      // pipeline has separate backend tests and the real-data Phase 4 smoke.
      command: "BACKGROUND_WORKERS_ENABLED=false ../scripts/start_backend.sh",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: true,
      timeout: 120000,
    },
    {
      command: "npm run dev",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: true,
      timeout: 120000,
    },
  ],
});
