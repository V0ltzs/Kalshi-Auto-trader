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
      command: "mkdir -p ../work && ../scripts/start_backend.sh",
      env: {
        DATABASE_URL: "sqlite:///./work/browser.db",
        CONTROL_TOKEN: "browser-phase4-control-token-at-least-32",
        WORKER_AUTOSTART: "false",
        RESEARCH_DIRECTORY: "./work/browser-research",
      },
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: false,
      timeout: 120000,
    },
    {
      command: "npm run dev",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 120000,
    },
  ],
});
