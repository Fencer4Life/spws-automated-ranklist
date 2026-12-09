/// <reference types="node" />
import { defineConfig, devices } from '@playwright/test'

// The browser tests run in CI (job test-browser of ci.yml, one job for each
// browser) and in the full preflight. Plan doc/plans/playwright-in-ci-brainstorm-2026-12-09.html,
// decisions P1-P3 (PWCI.01-04).
export default defineConfig({
  testDir: './e2e',
  timeout: 30000,
  // One retry in CI. The trace of the retry shows the cause of a failure.
  retries: process.env.CI ? 1 : 0,
  // A runner has 4 processors. Playwright uses half of them unless told (plan, 4b).
  workers: process.env.CI ? 4 : undefined,
  reporter: process.env.CI
    ? [['list'], ['junit', { outputFile: 'playwright-junit.xml' }], ['html', { open: 'never' }]]
    : [['list']],
  use: {
    baseURL: 'http://localhost:4174',
    trace: 'on-first-retry',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    // WebKit is the engine of Safari, the browser of each iPhone (P3).
    { name: 'webkit', use: { ...devices['Desktop Safari'] } },
  ],
  webServer: {
    command: 'npm run build:ce && npx vite preview --config vite.config.ce.ts --port 4174',
    port: 4174,
    // CI never tests a server that was there before the job: the job builds its own.
    reuseExistingServer: !process.env.CI,
    // The command builds the bundle first: about 30 s on a runner.
    timeout: 180000,
  },
})
