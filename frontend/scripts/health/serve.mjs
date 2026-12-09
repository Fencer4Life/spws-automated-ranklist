// The test page of the Health dashboard for a real browser: one build of
// harness.html with the real components, and one route that serves it with the
// published files. The picture script (pictures.mjs) and the Playwright test
// (e2e/health-heatmap.spec.ts) use it. No database: the page gets its data from
// window.__HEALTH__. ADR-126, releases 4 and 5.
//
// The route serves, in this sequence: the build of the test page, the build of
// the custom elements (dist-ce: main.ce.js for the frame of the heat map), and
// frontend/public (the logo, and the two plain pages).
import { build } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import { existsSync, mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, extname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = dirname(fileURLToPath(import.meta.url))
export const FRONTEND = resolve(HERE, '..', '..')
export const ORIGIN = 'http://health.test'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.svg': 'image/svg+xml', '.webp': 'image/webp' }

/** Build harness.html into a new temporary folder. `sidebar`: the menu component of the page (an earlier commit, for a picture "before"). */
export async function buildHarness(sidebar = join(FRONTEND, 'src', 'components', 'Sidebar.svelte')) {
  const dist = mkdtempSync(join(tmpdir(), 'health-harness-'))
  await build({
    configFile: false,
    root: HERE,
    base: './',
    logLevel: 'warn',
    plugins: [svelte({ configFile: join(FRONTEND, 'svelte.config.js') })],
    resolve: { alias: { '@sidebar': sidebar }, conditions: ['browser'] },
    build: { outDir: dist, emptyOutDir: true, rollupOptions: { input: join(HERE, 'harness.html') } },
  })
  return dist
}

/** Serve the test page and the published files on ORIGIN for one Playwright page or context. */
export async function serveHarness(target, dist) {
  await target.route(ORIGIN + '/**', (route) => {
    const path = decodeURIComponent(new URL(route.request().url()).pathname)
    const file = [join(dist, path), join(FRONTEND, 'dist-ce', path), join(FRONTEND, 'public', path)].find((f) => existsSync(f) && !f.endsWith('/'))
    if (!file) return route.fulfill({ status: 404, body: '' })
    return route.fulfill({ contentType: TYPES[extname(file)] ?? 'application/octet-stream', body: readFileSync(file) })
  })
}

/** Give the data of the page before it loads. */
export async function giveData(page, data) {
  await page.addInitScript((give) => {
    window.__HEALTH__ = give
  }, data)
}
