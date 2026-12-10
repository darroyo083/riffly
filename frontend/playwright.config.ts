import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 240_000,
  expect: { timeout: 12_000 },
  workers: 1,
  retries: 0,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.RIFFLY_TEST_URL ?? 'http://127.0.0.1:8087',
    trace: 'retain-on-failure',
    launchOptions: { executablePath: process.env.RIFFLY_TEST_CHROMIUM },
  },
});
