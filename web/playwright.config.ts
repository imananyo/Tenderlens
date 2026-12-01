import { defineConfig } from "@playwright/test";
import os from "node:os";
import path from "node:path";

// Isolated test instance: API on :8420 (fresh temp database, rules-only AI), web on :3420.
const dataDir = path.join(os.tmpdir(), `tenderlens-e2e-${Date.now()}`);
const py = process.env.TENDERLENS_PY || path.join(process.env.LOCALAPPDATA || "", "Tenderlens", "venv", "Scripts", "python.exe");

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:3420", channel: "chrome", trace: "retain-on-failure", viewport: { width: 1366, height: 900 } },
  webServer: [
    {
      command: `"${py}" -m uvicorn app.main:app --host 127.0.0.1 --port 8420`,
      cwd: "../backend",
      url: "http://127.0.0.1:8420/api/health",
      timeout: 240_000,
      reuseExistingServer: false,
      env: { DATA_DIR: dataDir, SEED_DEMO_DATA: "true", DEMO_COUNT: "600", LLM_PROVIDER: "none", SCHEDULER_ENABLED: "false", ADMIN_EMAIL: "admin@tenderlens.local", ADMIN_PASSWORD: "Admin@12345" },
    },
    {
      command: "npx next dev -p 3420",
      url: "http://127.0.0.1:3420",
      timeout: 240_000,
      reuseExistingServer: false,
      env: { BACKEND_URL: "http://127.0.0.1:8420", NEXT_DIST_DIR: ".next-e2e" },
    },
  ],
});
