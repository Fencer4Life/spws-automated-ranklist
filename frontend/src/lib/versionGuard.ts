// The version guard of each page (ADR-127; plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.2).
//
// Each release replaces all the published files on github.io. A page that still
// runs an older release asks for files that are gone (issue N3: the dashboard
// file of 9 Dec 2026). The guard keeps each page on one whole release: it reads
// version.json, and when the build of the server is not the build of the page, it
// moves the page. A move refreshes the bundle file and the page in the browser
// cache (github.io sends max-age=600, so a plain reload can run the old bundle
// again) and then reloads. The files of two releases never mix.
//
// - A hold (an open window, a registration form with typed data) delays the move
//   to the next check after the hold ends.
// - No second move to the same build within 2 minutes: a cache that still gives
//   the old bundle must not reload the page again and again.
// - Before the reload the guard writes the move record. After the reload the
//   admin page reads it one time and keeps the admin signed in (admin-auth).
// - The build stamp 'dev' (LOCAL, the tests) switches the guard off.

export const CHECK_EVERY_MS = 5 * 60 * 1000
export const MOVE_GAP_MS = 2 * 60 * 1000
export const MOVE_RECORD_LIFE_MS = 60 * 1000
/** The move record, read one time after the reload (admin-auth.restoreAfterMove). */
export const MOVE_RECORD_KEY = 'spws-version-move'
/** The last move, kept for the 2-minute limit. */
export const LAST_MOVE_KEY = 'spws-version-last-move'

const SHA = /^[0-9a-f]{7,40}$/

export type CheckResult = 'off' | 'unknown' | 'same' | 'held' | 'stopped' | 'moved'
export type MoveResult = 'off' | 'held' | 'stopped' | 'moved'

export interface MoveRecord {
  at: number
  build: string
  view: string | null
  adminStart: number | null
}

export interface MoveContext {
  view: string | null
  adminStart: number | null
}

export interface VersionGuardDeps {
  build: string
  bundleUrl: string
  versionUrl: string
  pageUrl: () => string
  fetch: typeof fetch
  reload: () => void
  now: () => number
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
}

export interface VersionGuard {
  check(): Promise<CheckResult>
  moveAfterFailure(): Promise<MoveResult>
  move(options?: { force?: boolean }): Promise<MoveResult>
  hold(): () => void
  isHeld(): boolean
  setMoveContext(context: () => MoveContext): void
  start(doc: Document, win: Window): () => void
}

function readJson<T>(storage: VersionGuardDeps['storage'], key: string): T | null {
  try {
    const raw = storage.getItem(key)
    return raw === null ? null : (JSON.parse(raw) as T)
  } catch {
    return null
  }
}

export function createVersionGuard(deps: VersionGuardDeps): VersionGuard {
  const off = deps.build === 'dev'
  let holds = 0
  let context: () => MoveContext = () => ({ view: null, adminStart: null })
  let pending: Promise<CheckResult> | null = null
  let stopTriggers: (() => void) | null = null

  async function serverBuild(): Promise<string | null> {
    try {
      const response = await deps.fetch(`${deps.versionUrl}?t=${deps.now()}`, { cache: 'no-store' })
      if (!response.ok) return null
      const body = (await response.json()) as { build?: unknown }
      return typeof body.build === 'string' && SHA.test(body.build) ? body.build : null
    } catch {
      return null
    }
  }

  async function doMove(target: string, force: boolean): Promise<MoveResult> {
    const now = deps.now()
    if (!force) {
      const last = readJson<{ build: string; at: number }>(deps.storage, LAST_MOVE_KEY)
      if (last && last.build === target && now - last.at < MOVE_GAP_MS) return 'stopped'
    }
    try {
      deps.storage.setItem(LAST_MOVE_KEY, JSON.stringify({ build: target, at: now }))
      const record: MoveRecord = { at: now, build: target, ...context() }
      deps.storage.setItem(MOVE_RECORD_KEY, JSON.stringify(record))
    } catch {
      // sessionStorage can be full or blocked: the move still goes on.
    }
    await Promise.allSettled([
      deps.fetch(deps.bundleUrl, { cache: 'reload' }),
      deps.fetch(deps.pageUrl(), { cache: 'reload' }),
    ])
    deps.reload()
    return 'moved'
  }

  async function runCheck(): Promise<CheckResult> {
    const server = await serverBuild()
    if (server === null) return 'unknown'
    if (server === deps.build) return 'same'
    if (holds > 0) return 'held'
    return doMove(server, false)
  }

  const guard: VersionGuard = {
    check() {
      if (off) return Promise.resolve('off')
      // One read at a time: two triggers at once share it.
      pending ??= runCheck().finally(() => { pending = null })
      return pending
    },

    async moveAfterFailure() {
      if (off) return 'off'
      if (holds > 0) return 'held'
      const server = await serverBuild()
      return doMove(server ?? deps.build, false)
    },

    async move(options = {}) {
      if (off) return 'off'
      const server = await serverBuild()
      return doMove(server ?? deps.build, options.force === true)
    },

    hold() {
      holds += 1
      let released = false
      return () => {
        if (released) return
        released = true
        holds -= 1
      }
    },

    isHeld() {
      return holds > 0
    },

    setMoveContext(next) {
      context = next
    },

    start(doc, win) {
      if (off) return () => {}
      if (stopTriggers) return stopTriggers
      const onVisible = () => { if (doc.visibilityState === 'visible') void guard.check() }
      doc.addEventListener('visibilitychange', onVisible)
      const timer = win.setInterval(() => {
        if (doc.visibilityState === 'visible') void guard.check()
      }, CHECK_EVERY_MS)
      void guard.check()
      stopTriggers = () => {
        doc.removeEventListener('visibilitychange', onVisible)
        win.clearInterval(timer)
        stopTriggers = null
      }
      return stopTriggers
    },
  }
  return guard
}

function pageStorage(): VersionGuardDeps['storage'] {
  try {
    return window.sessionStorage
  } catch {
    const memory = new Map<string, string>()
    return {
      getItem: (k) => memory.get(k) ?? null,
      setItem: (k, v) => { memory.set(k, v) },
      removeItem: (k) => { memory.delete(k) },
    }
  }
}

/** The one guard of this page. Its module is part of main.ce.js or of the github.io app. */
export const versionGuard: VersionGuard = createVersionGuard({
  build: typeof __SPWS_BUILD__ === 'string' ? __SPWS_BUILD__ : 'dev',
  bundleUrl: import.meta.url,
  // A runtime address, next to the bundle file: version.json is at the top of the
  // published site, and the bundle files are in assets/.
  versionUrl: new URL(/* @vite-ignore */ '../version.json', import.meta.url).href,
  pageUrl: () => window.location.href,
  fetch: (input, init) => fetch(input, init),
  reload: () => window.location.reload(),
  now: () => Date.now(),
  storage: typeof window === 'undefined' ? { getItem: () => null, setItem: () => {}, removeItem: () => {} } : pageStorage(),
})

/** Starts the checks of the page one time (main.ce.ts, main.ts). */
export function startVersionGuard(): void {
  if (typeof window === 'undefined') return
  versionGuard.start(document, window)
}

/** Holds the move while it runs; returns the release. */
export function holdUpgrade(): () => void {
  return versionGuard.hold()
}

/** A Svelte attachment for the element of a window: it holds the move while the window is open. */
export function holdMove(_node: Element): () => void {
  return versionGuard.hold()
}

/** Reads the move record one time and deletes it (the admin page after a reload). */
export function takeMoveRecord(storage: VersionGuardDeps['storage'] = pageStorage()): MoveRecord | null {
  const record = readJson<MoveRecord>(storage, MOVE_RECORD_KEY)
  try { storage.removeItem(MOVE_RECORD_KEY) } catch { /* nothing to delete */ }
  return record
}
