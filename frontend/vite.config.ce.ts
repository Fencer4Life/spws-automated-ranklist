import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import { versionStamp } from './build/versionStamp.ts'

export default defineConfig({
  plugins: [
    // The build stamp (ADR-127): __SPWS_BUILD__ in the bundle. The app build writes version.json.
    versionStamp({ writeFile: false }),
    svelte({
      compilerOptions: {
        customElement: true,
      },
    }),
  ],
  resolve: {
    conditions: ['browser'],
  },
  build: {
    outDir: 'dist-ce',
    // A size budget, not a silencer. The public part of this build is ONE file
    // by contract (the stable name below, and shadow-root styles need the whole
    // graph compiled together), so Vite's generic 500 kB advice to split cannot
    // apply. The one exception is the Health dashboard (ADR-126, guard G6):
    // App.svelte loads it with a dynamic import, so only a signed-in admin
    // downloads its file.
    // Measured 2026-10-24: main.ce.js 1,226 kB (363 kB gzip). The warning
    // returns as soon as the bundle grows past the budget.
    chunkSizeWarningLimit: 1300,
    // Vite 5's default browsers, as in vite.config.ts: Vite 8's default
    // (Safari 16.4, Chrome 111) would drop phones the WordPress pages served.
    target: ['es2020', 'edge88', 'firefox78', 'chrome87', 'safari14'],
    rollupOptions: {
      // PROD deployment step 1 — a STABLE entry file name.
      //
      // The WordPress page at /znajdz-zawody/ hard-codes this URL in its body.
      // With Vite's default `main.ce-<hash>.js` every release would rename the
      // bundle and silently break the live page until someone hand-edited it.
      // A stable name means WordPress is touched once, and later releases reach
      // the site by replacing the file at the same address.
      //
      // The trade-off is deliberate: no content hash means no cache-busting, so
      // the bundle is cached by file name. GitHub Pages serves it with a short
      // max-age and the page is not latency-critical.
      output: {
        entryFileNames: 'assets/[name].js',
        // main.ce.js is a chunk for the bundler (the two HTML files are the
        // entries), so this line gives it its stable name. The file of a
        // dynamic import gets a content hash. It imports names from main.ce.js,
        // and those names change with each build: a cached file of an old build
        // must never run against a new main.ce.js. With the hash, a new
        // main.ce.js asks for a new file name.
        chunkFileNames: (chunk) => (chunk.isDynamicEntry ? 'assets/[name]-[hash].js' : 'assets/[name].js'),
      },
      // register.html MUST stay in this CE build (not the main one, ADR-079
      // amend correction): Svelte only bundles a nested (non-customElement)
      // child component's <style> into a shadow root when the WHOLE compile
      // graph runs with customElement:true. Under the main build's plain
      // config, RegistrationForm/EntryList's styles are injected into the
      // document head instead — invisible inside <spws-registration>'s shadow
      // DOM, rendering completely unstyled ("bare html"). Verified empirically
      // (A/B build test) before reverting the earlier main-build attempt.
      // FR-200: src/short-link.ts is the script of the WordPress Short pages
      // (/reg/, /lst/, /xml/, /rev/). It gets the stable name assets/short-link.js
      // from entryFileNames, and it imports nothing, so it shares no chunk with
      // main.ce.js and stays small for a phone (SLINK.11).
      input: ['index.ce.html', 'register.html', 'src/short-link.ts'],
    },
  },
})
