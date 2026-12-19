import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/browser",
  workers: 1,
  timeout: 20000,
  use: {
    baseURL: "http://127.0.0.1:8765",
    viewport: { width: 1440, height: 1000 },
    headless: true,
    launchOptions: { executablePath: process.env.WEB_CHROME || "/usr/bin/google-chrome" },
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `"${process.env.WEB_PYTHON || "../.venv/bin/python"}" tests/browser/demo_server.py`,
    url: "http://127.0.0.1:8765/api/v1/health",
    reuseExistingServer: false,
    timeout: 15000,
  },
});
