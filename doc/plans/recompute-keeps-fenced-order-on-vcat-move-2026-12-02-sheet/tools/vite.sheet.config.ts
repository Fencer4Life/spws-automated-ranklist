// Builds the harness of the pixel sheet for one side: SHEET_SIDE=before uses the
// component as it was at the branch start (src/components/BirthYearReview.before.svelte,
// taken from git), SHEET_SIDE=after uses the finished component. Copied to
// frontend/ for the run, so the plugin resolves from frontend/node_modules.
import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import path from 'node:path'

const side = process.env.SHEET_SIDE === 'before' ? 'before' : 'after'

export default defineConfig({
  root: path.resolve(__dirname, 'sheet-harness'),
  base: './',
  plugins: [svelte()],
  resolve: {
    conditions: ['browser'],
    alias: {
      '@component': path.resolve(
        __dirname,
        side === 'before' ? 'src/components/BirthYearReview.before.svelte' : 'src/components/BirthYearReview.svelte',
      ),
    },
  },
  build: { outDir: path.resolve(__dirname, `dist-sheet-${side}`), emptyOutDir: true },
})
