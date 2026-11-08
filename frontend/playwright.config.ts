import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:3200",
    viewport: { width: 360, height: 780 },
    trace: "retain-on-failure",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH }
      : {},
  },
  webServer: [
    {
      command: "uv run --directory ../backend alembic upgrade head && uv run --directory ../backend uvicorn app.main:app --host 127.0.0.1 --port 8200",
      url: "http://127.0.0.1:8200/health",
      env: { DATABASE_URL: "sqlite:///data/local/e2e.sqlite3", CORS_ORIGINS: '["http://127.0.0.1:3200"]' },
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --port 3200",
      url: "http://127.0.0.1:3200",
      env: { NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:8200", NEXT_TELEMETRY_DISABLED: "1" },
      reuseExistingServer: false,
      timeout: 120000,
    },
  ],
});
