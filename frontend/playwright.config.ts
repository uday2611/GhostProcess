import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 30_000,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.GHOSTPROCESS_SMOKE_BASE_URL || "http://127.0.0.1:8001",
    launchOptions: { executablePath: process.env.GHOSTPROCESS_SMOKE_CHROME || undefined },
  },
});
