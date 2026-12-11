import { defineConfig } from "@playwright/test";

const PORT = 8765;

export default defineConfig({
  testDir: "./e2e",
  testMatch: "*.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 8_000 },
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${String(PORT)}`, locale: "pt-BR", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { channel: "chromium", viewport: { width: 1440, height: 900 } } }],
  // The shipped form: the built interface and the real API on one origin (ADR-0016).
  webServer: {
    command: `npm --prefix web run build && uv run --locked python web/e2e/serve_demo.py --port ${String(PORT)}`,
    cwd: "..",
    url: `http://127.0.0.1:${String(PORT)}/api/v1/summary`,
    timeout: 240_000,
    reuseExistingServer: false,
  },
});
