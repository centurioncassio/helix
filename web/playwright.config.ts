import { defineConfig } from "@playwright/test";

const API_PORT = 8765;
const WEB_PORT = 4173;

export default defineConfig({
  testDir: "./e2e",
  testMatch: "*.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 8_000 },
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${String(WEB_PORT)}`, locale: "pt-BR", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { channel: "chromium", viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      // The real API, started from the repository's own Python environment (uv).
      command: `uv run --locked python web/e2e/serve_demo.py --port ${String(API_PORT)}`,
      cwd: "..",
      url: `http://127.0.0.1:${String(API_PORT)}/api/v1/summary`,
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: `npm run build && npx vite preview --host 127.0.0.1 --port ${String(WEB_PORT)} --strictPort`,
      url: `http://127.0.0.1:${String(WEB_PORT)}`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: { HELIX_API_URL: `http://127.0.0.1:${String(API_PORT)}` },
    },
  ],
});
