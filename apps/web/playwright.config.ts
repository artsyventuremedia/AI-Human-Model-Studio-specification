import { defineConfig } from "@playwright/test";

/** Browser E2E against a real API (SQLite) + the static export. Uses installed Edge; no browser download. */
export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*.e2e.ts$/,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: "./e2e/test-results",
  reporter: [["list"], ["json", { outputFile: "e2e/results.json" }]],
  globalSetup: "./e2e/global-setup.ts",
  globalTeardown: "./e2e/global-teardown.ts",
  use: {
    baseURL: "http://localhost:3090",
    channel: process.env.E2E_CHANNEL || "msedge",
    headless: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
