/// <reference types="node" />
import { defineConfig, devices } from '@playwright/test'

// The live check of the public pages after a release (P4 and P7 of
// doc/plans/playwright-in-ci-brainstorm-2026-12-09.html, PWCI.06-09).
// It opens the live sites only, so it has no server of its own. It reads and
// never writes, and it stops each telemetry request (live/telemetry-block.ts).
//   LIVE_SHA    the commit of the release (needs.build.outputs.sha)
//   LIVE_PHASE  before-prod: CERT and PROD pages; after-prod: PROD pages only
export default defineConfig({
  testDir: './live',
  // The first test waits until github.io serves the new release.
  timeout: 60000,
  // The live sites are on the internet: one retry, and the trace shows the cause.
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 4 : undefined,
  reporter: process.env.CI
    ? [['list'], ['junit', { outputFile: 'playwright-junit.xml' }], ['html', { open: 'never' }]]
    : [['list']],
  use: { trace: 'on-first-retry' },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'webkit', use: { ...devices['Desktop Safari'] } },
  ],
})
