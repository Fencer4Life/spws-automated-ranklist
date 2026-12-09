// VERGUARD.11–12 — after a move, the admin page keeps the sign-in (ADR-127; plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.4).
// The Supabase session stays in localStorage over a reload, with the second
// factor done. Only a move record of the last 60 seconds, written by the version
// guard of this tab, lets the page recognize it again: a manual reload opens the
// sign-in as today. The 59-minute limit counts from the first sign-in.
import { describe, it, expect, vi, beforeEach } from 'vitest'

const auth = {
  getSession: vi.fn(),
  signOut: vi.fn(async () => ({ error: null })),
  mfa: { getAuthenticatorAssuranceLevel: vi.fn() },
}
vi.mock('../src/lib/api', () => ({ getClient: () => ({ auth }) }))

import { restoreAfterMove, getAuthState, reset, ADMIN_TIMEOUT_MS } from '../src/lib/admin-auth.svelte'
import { MOVE_RECORD_LIFE_MS, type MoveRecord } from '../src/lib/versionGuard'

const NOW = 1_800_000_000_000
const SESSION = { access_token: 'invented-token', user: { id: 'invented-admin' } }

function record(over: Partial<MoveRecord> = {}): MoveRecord {
  return { at: NOW - 5_000, build: '84286ed3aaaabbbbccccddddeeeeffff00001111', view: 'admin_health', adminStart: NOW - 20 * 60_000, ...over }
}

function sessionOf(level: 'aal1' | 'aal2' | null) {
  auth.getSession.mockResolvedValue({ data: { session: level ? SESSION : null }, error: null })
  auth.mfa.getAuthenticatorAssuranceLevel.mockResolvedValue(
    level ? { data: { currentLevel: level, nextLevel: 'aal2' }, error: null } : { data: null, error: new Error('no session') },
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  reset()
})

describe('VERGUARD.11 a fresh move record and a session of level aal2', () => {
  it('sets the admin state with no sign-in window, and gives the view and the start of the session', async () => {
    sessionOf('aal2')
    const restored = await restoreAfterMove(record(), NOW)
    expect(restored).toEqual({ view: 'admin_health', adminStart: NOW - 20 * 60_000 })
    expect(getAuthState().step).toBe('authenticated')
    expect(auth.signOut).not.toHaveBeenCalled()
  })

  it('the limit of the session stays 59 minutes', () => {
    expect(ADMIN_TIMEOUT_MS).toBe(59 * 60 * 1000)
  })
})

describe('VERGUARD.12 the sign-in opens as today in each other case', () => {
  it.each([
    ['no move record', null],
    ['a record older than 60 seconds', record({ at: NOW - MOVE_RECORD_LIFE_MS - 1 })],
    ['a record from the future', record({ at: NOW + 1_000 })],
    ['a record of a page with no admin', record({ adminStart: null })],
  ])('%s: no restore, and no read of the session', async (_case, rec) => {
    sessionOf('aal2')
    expect(await restoreAfterMove(rec, NOW)).toBeNull()
    expect(getAuthState().step).toBe('idle')
    expect(auth.getSession).not.toHaveBeenCalled()
  })

  it.each([
    ['no session', null],
    ['a session of level aal1', 'aal1'],
  ] as const)('%s: no restore', async (_case, level) => {
    sessionOf(level)
    expect(await restoreAfterMove(record(), NOW)).toBeNull()
    expect(getAuthState().step).toBe('idle')
  })

  it('a session that started more than 59 minutes ago: sign out, no restore', async () => {
    sessionOf('aal2')
    expect(await restoreAfterMove(record({ adminStart: NOW - ADMIN_TIMEOUT_MS }), NOW)).toBeNull()
    expect(auth.signOut).toHaveBeenCalledTimes(1)
    expect(getAuthState().step).toBe('idle')
  })

  it('the page reads a move record one time only', async () => {
    const { takeMoveRecord, MOVE_RECORD_KEY } = await import('../src/lib/versionGuard')
    const store = new Map<string, string>([[MOVE_RECORD_KEY, JSON.stringify(record())]])
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => { store.set(k, v) },
      removeItem: (k: string) => { store.delete(k) },
    }
    expect(takeMoveRecord(storage)).toEqual(record())
    expect(takeMoveRecord(storage)).toBeNull()
  })

  it('App.svelte takes the move record before the sign-in, continues the timer, and gives the guard its context', async () => {
    const app = (await import('../src/App.svelte?raw')).default as string
    expect(app).toMatch(/const moveRecord = takeMoveRecord\(\)/)
    expect(app).toMatch(/restoreAfterMove\(moveRecord\)/)
    expect(app).toMatch(/startAdminTimer\(restoredStart/)
    expect(app).toMatch(/versionGuard\.setMoveContext\(/)
    expect(app).not.toMatch(/const ADMIN_TIMEOUT_MS = /)
  })
})
