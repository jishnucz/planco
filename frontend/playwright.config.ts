import { defineConfig } from "@playwright/test";

// E2E_PORT: run against a test server on another port, so a running app (and its data) is never touched
const PORT = process.env.E2E_PORT ?? "8000";

// Runs against the backend serving the built frontend (npm run build first).
// reuseExistingServer lets you start the backend yourself; otherwise it is launched here.
export default defineConfig({
  testDir: "e2e",
  timeout: 180_000,
  workers: 1, // the suites share the seeded demo account
  expect: { timeout: 20_000 },
  use: {
    baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1440, height: 900 }, acceptDownloads: true,
    // the first-time guide is tested on its own (tour.spec.ts); elsewhere it is already seen
    storageState: { cookies: [], origins: [{ origin: `http://127.0.0.1:${PORT}`, localStorage: [{ name: "kbp.tour", value: "done" }] }] },
  },
  webServer: {
    command: process.platform === "win32"
      ? "..\\backend\\.venv\\Scripts\\python -m uvicorn app.main:build --factory --port " + PORT + " --app-dir ../backend"
      : "../backend/.venv/bin/python -m uvicorn app.main:build --factory --port " + PORT + " --app-dir ../backend",
    url: `http://127.0.0.1:${PORT}/api/health`,
    // a server started here gets its own empty data folder and no AI: tests never touch the owner's plans
    env: { KBP_DATA_DIR: "../testing/rundata_e2e", KBP_DESIGN_CACHE: "../testing/design_cache", KBP_AI_PROVIDER: "offline", KBP_AI_FALLBACK: "", KBP_SEED_DEMO: "1" },
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
