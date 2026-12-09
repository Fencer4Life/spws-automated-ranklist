// VERGUARD.01–08 — the version guard of each page (ADR-127; plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.2).
// The guard reads version.json, compares it with the build stamp of the page,
// and moves the page to the newest release: it refreshes the bundle file and the
// page in the browser cache, then reloads. A hold delays the move; a second move
// to the same build within 2 minutes stops; the stamp 'dev' switches it off.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  createVersionGuard,
  CHECK_EVERY_MS,
  MOVE_GAP_MS,
  MOVE_RECORD_KEY,
  type VersionGuardDeps,
} from '../src/lib/versionGuard'

const OWN = '473bd1dd0c5e8f0a9b1d2c3e4f5a6b7c8d9e0f1a'
const NEW = '84286ed3aaaabbbbccccddddeeeeffff00001111'
const BUNDLE = 'https://fencer4life.github.io/spws-automated-ranklist/assets/main.ce.js'
const VERSION = 'https://fencer4life.github.io/spws-automated-ranklist/version.json'
const PAGE = 'https://weteraniszermierki.pl/ranking/?admin=1'

type Call = { url: string; init?: RequestInit }

function setup(over: Partial<VersionGuardDeps> & { server?: string | null | 'bad' | 'error' } = {}) {
  const calls: Call[] = []
  let clock = 1_000_000
  const server = over.server === undefined ? NEW : over.server
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init })
    if (url.startsWith(VERSION)) {
      if (server === 'error') throw new TypeError('Failed to fetch')
      if (server === null) return new Response('Not Found', { status: 404 })
      if (server === 'bad') return new Response('{"build": 42}', { status: 200 })
      return new Response(JSON.stringify({ build: server }), { status: 200 })
    }
    return new Response('', { status: 200 })
  })
  const reload = vi.fn()
  const storage = new Map<string, string>()
  const deps: VersionGuardDeps = {
    build: OWN,
    bundleUrl: BUNDLE,
    versionUrl: VERSION,
    pageUrl: () => PAGE,
    fetch: fetchFn as unknown as typeof fetch,
    reload,
    now: () => clock,
    storage: {
      getItem: (k) => storage.get(k) ?? null,
      setItem: (k, v) => { storage.set(k, v) },
      removeItem: (k) => { storage.delete(k) },
    },
    ...over,
  }
  const guard = createVersionGuard(deps)
  return {
    guard, calls, reload, storage, fetchFn,
    advance: (ms: number) => { clock += ms },
    versionReads: () => calls.filter((c) => c.url.startsWith(VERSION)),
    refreshes: () => calls.filter((c) => !c.url.startsWith(VERSION)),
  }
}

describe('VERGUARD.01 the same build', () => {
  it('does not refresh and does not reload', async () => {
    const s = setup({ server: OWN })
    expect(await s.guard.check()).toBe('same')
    expect(s.refreshes()).toHaveLength(0)
    expect(s.reload).not.toHaveBeenCalled()
  })
})

describe('VERGUARD.02 a different build and no hold', () => {
  it('refreshes the bundle file and the page with cache reload, then reloads', async () => {
    const s = setup()
    expect(await s.guard.check()).toBe('moved')
    const refreshed = s.refreshes()
    expect(refreshed.map((c) => c.url).sort()).toEqual([BUNDLE, PAGE].sort())
    for (const c of refreshed) expect(c.init?.cache).toBe('reload')
    expect(s.reload).toHaveBeenCalledTimes(1)
  })

  it('writes the move record with the build, the time, the view and the admin start', async () => {
    const s = setup()
    s.guard.setMoveContext(() => ({ view: 'admin_health', adminStart: 999_000 }))
    await s.guard.check()
    const record = JSON.parse(s.storage.get(MOVE_RECORD_KEY) ?? 'null')
    expect(record).toEqual({ at: 1_000_000, build: NEW, view: 'admin_health', adminStart: 999_000 })
  })

  it('reloads even when the cache refresh fails', async () => {
    const s = setup()
    s.fetchFn.mockImplementation(async (url: string) => {
      if (url.startsWith(VERSION)) return new Response(JSON.stringify({ build: NEW }), { status: 200 })
      throw new TypeError('Failed to fetch')
    })
    expect(await s.guard.check()).toBe('moved')
    expect(s.reload).toHaveBeenCalledTimes(1)
  })
})

describe('VERGUARD.03 a hold', () => {
  it('delays the move until the hold ends and the next check runs', async () => {
    const s = setup()
    const release = s.guard.hold()
    expect(await s.guard.check()).toBe('held')
    expect(s.reload).not.toHaveBeenCalled()
    release()
    expect(await s.guard.check()).toBe('moved')
    expect(s.reload).toHaveBeenCalledTimes(1)
  })

  it('counts two holds, and a release twice ends only its own hold', async () => {
    const s = setup()
    const a = s.guard.hold()
    const b = s.guard.hold()
    a()
    a()
    expect(await s.guard.check()).toBe('held')
    b()
    expect(await s.guard.check()).toBe('moved')
  })
})

describe('VERGUARD.04 the read of version.json', () => {
  it('passes every cache: no-store and a time value in the address', async () => {
    const s = setup({ server: OWN })
    await s.guard.check()
    const [read] = s.versionReads()
    expect(read.init?.cache).toBe('no-store')
    expect(read.url).toBe(`${VERSION}?t=1000000`)
  })
})

describe('VERGUARD.05 a failed read', () => {
  it.each([['a network error', 'error'], ['HTTP 404', null], ['a bad version.json', 'bad']] as const)(
    'does nothing on %s', async (_case, server) => {
      const s = setup({ server })
      expect(await s.guard.check()).toBe('unknown')
      expect(s.reload).not.toHaveBeenCalled()
    })
})

describe('VERGUARD.06 the build stamp dev', () => {
  it('reads nothing and moves nothing', async () => {
    const s = setup({ build: 'dev' })
    expect(await s.guard.check()).toBe('off')
    expect(await s.guard.moveAfterFailure()).toBe('off')
    expect(s.calls).toHaveLength(0)
    expect(s.reload).not.toHaveBeenCalled()
  })
})

describe('VERGUARD.07 no second move to the same build within 2 minutes', () => {
  it('stops the second move, and moves again after 2 minutes', async () => {
    const s = setup()
    expect(await s.guard.check()).toBe('moved')
    // The reload brought the old bundle again (a stale cache), so the page still has OWN.
    s.advance(30_000)
    expect(await s.guard.check()).toBe('stopped')
    expect(s.reload).toHaveBeenCalledTimes(1)
    s.advance(MOVE_GAP_MS)
    expect(await s.guard.check()).toBe('moved')
    expect(s.reload).toHaveBeenCalledTimes(2)
  })

  it('a move after a failed import obeys the same limit, and the button moves with no limit', async () => {
    const s = setup()
    expect(await s.guard.moveAfterFailure()).toBe('moved')
    s.advance(10_000)
    expect(await s.guard.moveAfterFailure()).toBe('stopped')
    expect(await s.guard.move({ force: true })).toBe('moved')
    expect(s.reload).toHaveBeenCalledTimes(2)
  })

  it('a move after a failed import with an unknown server build still moves', async () => {
    const s = setup({ server: 'error' })
    expect(await s.guard.moveAfterFailure()).toBe('moved')
    expect(s.reload).toHaveBeenCalledTimes(1)
  })
})

describe('VERGUARD.08 the checks', () => {
  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => {
    vi.useRealTimers()
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
  })

  function setVisibility(state: 'visible' | 'hidden') {
    Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
  }

  it('checks at the start, when the tab is visible again, and every 5 minutes in a visible tab', async () => {
    const s = setup({ server: OWN })
    const stop = s.guard.start(document, window)
    await vi.advanceTimersByTimeAsync(0)
    expect(s.versionReads()).toHaveLength(1)

    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(CHECK_EVERY_MS)
    expect(s.versionReads()).toHaveLength(1)

    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(s.versionReads()).toHaveLength(2)

    await vi.advanceTimersByTimeAsync(CHECK_EVERY_MS)
    expect(s.versionReads()).toHaveLength(3)
    stop()
  })

  it('starts one time for each page, also when two elements start it', async () => {
    const s = setup({ server: OWN })
    s.guard.start(document, window)
    s.guard.start(document, window)
    await vi.advanceTimersByTimeAsync(0)
    expect(s.versionReads()).toHaveLength(1)
    setVisibility('hidden')
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(s.versionReads()).toHaveLength(2)
  })

  it('does not start with the stamp dev', async () => {
    const s = setup({ build: 'dev' })
    s.guard.start(document, window)
    await vi.advanceTimersByTimeAsync(CHECK_EVERY_MS * 2)
    expect(s.calls).toHaveLength(0)
  })

  it('main.ce.ts and main.ts start the guard', async () => {
    const ce = (await import('../src/main.ce.ts?raw')).default as string
    const app = (await import('../src/main.ts?raw')).default as string
    for (const src of [ce, app]) expect(src).toMatch(/startVersionGuard\(\)/)
  })
})
