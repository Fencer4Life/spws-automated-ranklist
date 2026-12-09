// The types of serve.mjs, for the browser test e2e/health-heatmap.spec.ts, which
// svelte-check reads (tsconfig.json includes e2e/).
import type { BrowserContext, Page } from '@playwright/test'

export declare const FRONTEND: string
export declare const ORIGIN: string
/** Build harness.html into a new temporary folder, and give its path. */
export declare function buildHarness(sidebar?: string): Promise<string>
/** Serve the test page and the published files on ORIGIN for one page or context. */
export declare function serveHarness(target: Page | BrowserContext, dist: string): Promise<void>
/** Give the data of the page before it loads. */
export declare function giveData(page: Page, data: unknown): Promise<void>
