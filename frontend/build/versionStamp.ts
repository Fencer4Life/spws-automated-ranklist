// The build stamp of a release (plan doc/plans/page-moves-to-newest-release-plan-2026-12-09.html,
// section 4.1; ADR-127). The Release workflow gives the commit SHA in SPWS_BUILD.
// This plugin puts the value into the bundle as __SPWS_BUILD__, and the app build
// writes it to version.json at the top of dist/. The version guard of each page
// (src/lib/versionGuard.ts) compares the two and moves the page to the newest
// release. A build with no SPWS_BUILD (LOCAL, the tests) gets 'dev', writes no
// version.json, and the version guard does nothing.
import type { Plugin } from 'vite'

export const DEV_BUILD = 'dev'

const SHA = /^[0-9a-f]{7,40}$/

export function buildStamp(env: Record<string, string | undefined> = process.env): string {
  const value = env.SPWS_BUILD?.trim() ?? ''
  if (value === '') return DEV_BUILD
  if (!SHA.test(value)) {
    throw new Error(`SPWS_BUILD must be a commit SHA (7 to 40 lowercase hex characters), not "${value}"`)
  }
  return value
}

export function versionStamp(options: {
  writeFile: boolean
  env?: Record<string, string | undefined>
}): Plugin {
  const build = buildStamp(options.env)
  return {
    name: 'spws-version-stamp',
    config: () => ({ define: { __SPWS_BUILD__: JSON.stringify(build) } }),
    generateBundle() {
      if (!options.writeFile || build === DEV_BUILD) return
      this.emitFile({ type: 'asset', fileName: 'version.json', source: JSON.stringify({ build }) + '\n' })
    },
  }
}
