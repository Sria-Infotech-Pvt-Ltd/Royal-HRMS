import { defineConfig } from "@playwright/test";

// Browser (end-to-end) tests for the payroll screens. They run against a throwaway local copy of Aira: the e2e database, the
// Django server on :8012 and a Next dev server on :3100 (see docs/payroll/E2E_README.md). Fictional data only.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  workers: 1,                       // one shared database: tests run one after another
  fullyParallel: false,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "e2e/.results/results.json" }]],
  globalSetup: "./e2e/globalSetup.ts",
  outputDir: "e2e/.results/artifacts",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100",
    channel: "chrome",
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
    trace: "off",
  },
});
