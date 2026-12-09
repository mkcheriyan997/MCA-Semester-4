import { defineConfig, devices } from '@playwright/test'

// Browser smoke tests run against the live local stack (scripts/start.sh first).
export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  workers: 1, // shared live stack; TOTP replay protection makes logins order-sensitive
  timeout: 30_000,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.ETHICLENS_FRONTEND_URL ?? 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
