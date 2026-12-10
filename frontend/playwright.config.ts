import { defineConfig } from '@playwright/test';

const baseURL = process.env.E2E_BASE_URL ?? 'https://localhost';
export default defineConfig({
  testDir: './e2e', workers: 1, timeout: 120_000,
  expect: { timeout: 15_000 },
  use: { baseURL, browserName: 'chromium', trace: 'retain-on-failure',
    actionTimeout: 25_000,
    launchOptions: { args: ['--disable-gpu'] },
    ignoreHTTPSErrors: process.env.E2E_LOCAL_UNTRUSTED === '1' && new URL(baseURL).hostname === 'localhost' },
});
