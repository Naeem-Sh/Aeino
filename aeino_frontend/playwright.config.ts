import { defineConfig, devices } from '@playwright/test'

// Aeino aeino_frontend E2E config. Backend (aeino_backend) must be running
// separately with ENVIRONMENT=dev and SMS_PROVIDER=mock (see tests/helpers/auth.ts)
// before these tests are run — Playwright only manages the frontend dev server.
export default defineConfig({
  testDir: 'tests',
  timeout: 30_000,
  fullyParallel: false,
  retries: process.env.CI ? 2 : 0,
  workers: 1,
  reporter: [
    ['list'],
    ['html', { open: 'never', outputFolder: 'playwright-report' }],
  ],

  use: {
    baseURL: 'http://localhost:5176',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    locale: 'fa-IR',
  },

  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],

  webServer: {
    command: 'npm run dev',
    url: 'http://localhost:5176',
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
})
