import { existsSync } from "node:fs";
import { defineConfig, devices } from "@playwright/test";

// Browser tests start their own API on the *_test database and their own web server,
// so they never touch the development data. PYTHON overrides the interpreter (used in CI).
const venv = ["../backend/.venv/Scripts/python.exe", "../backend/.venv/bin/python"].find((p) => existsSync(p));
const python = process.env.PYTHON ?? `"${venv ?? "python"}"`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { actionTimeout: 15_000, baseURL: "http://127.0.0.1:4174", trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    { command: `${python} ../backend/scripts/serve_e2e.py 8011`, url: "http://127.0.0.1:8011/api/v1/health/ready", timeout: 180_000, reuseExistingServer: false },
    { command: "npx vite preview --port 4174", url: "http://127.0.0.1:4174", env: { FS_API_URL: "http://127.0.0.1:8011" }, timeout: 30_000, reuseExistingServer: false },
  ],
});
