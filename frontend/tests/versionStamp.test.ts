// VERSTAMP.01 — the build stamp of a release (plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.1).
// The release gives the commit SHA in SPWS_BUILD. The plugin puts it into the
// bundle as __SPWS_BUILD__ and, in the app build, writes version.json. A build
// with no SPWS_BUILD (LOCAL, the tests) gets 'dev' and writes no version.json,
// so the version guard does nothing there.
import { describe, expect, it } from 'vitest'
import { buildStamp, versionStamp, DEV_BUILD } from '../build/versionStamp'

const SHA = '473bd1dd0c5e8f0a9b1d2c3e4f5a6b7c8d9e0f1a'

type Emitted = { type: string; fileName: string; source: string }

function runPlugin(env: Record<string, string | undefined>, writeFile: boolean) {
  const plugin = versionStamp({ writeFile, env })
  const config = (plugin.config as () => { define: Record<string, string> })()
  const emitted: Emitted[] = []
  const ctx = { emitFile: (f: Emitted) => { emitted.push(f); return 'id' } }
  ;(plugin.generateBundle as (this: typeof ctx) => void).call(ctx)
  return { define: config.define, emitted }
}

describe('VERSTAMP.01 the build stamp', () => {
  it('puts SPWS_BUILD into the bundle and writes version.json in the app build', () => {
    const { define, emitted } = runPlugin({ SPWS_BUILD: SHA }, true)
    expect(define.__SPWS_BUILD__).toBe(JSON.stringify(SHA))
    expect(emitted).toHaveLength(1)
    expect(emitted[0].type).toBe('asset')
    expect(emitted[0].fileName).toBe('version.json')
    expect(JSON.parse(emitted[0].source)).toEqual({ build: SHA })
  })

  it('puts SPWS_BUILD into the bundle and writes no file in the CE build', () => {
    const { define, emitted } = runPlugin({ SPWS_BUILD: SHA }, false)
    expect(define.__SPWS_BUILD__).toBe(JSON.stringify(SHA))
    expect(emitted).toHaveLength(0)
  })

  it('gives dev and writes no version.json when SPWS_BUILD is not set', () => {
    expect(buildStamp({})).toBe(DEV_BUILD)
    expect(buildStamp({ SPWS_BUILD: '  ' })).toBe(DEV_BUILD)
    const { define, emitted } = runPlugin({}, true)
    expect(define.__SPWS_BUILD__).toBe(JSON.stringify('dev'))
    expect(emitted).toHaveLength(0)
  })

  it('stops the build on a value that is not a commit SHA', () => {
    expect(() => buildStamp({ SPWS_BUILD: 'main' })).toThrow(/SPWS_BUILD/)
    expect(() => buildStamp({ SPWS_BUILD: '../x' })).toThrow(/SPWS_BUILD/)
  })

  it('is in both Vite configurations, and only the app build writes the file', async () => {
    const app = (await import('../vite.config.ts?raw')).default as string
    const ce = (await import('../vite.config.ce.ts?raw')).default as string
    expect(app).toMatch(/versionStamp\(\{\s*writeFile:\s*true\s*\}\)/)
    expect(ce).toMatch(/versionStamp\(\{\s*writeFile:\s*false\s*\}\)/)
  })
})
