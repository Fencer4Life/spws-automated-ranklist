// TM.41–TM.42 — initClient connects the Telemetry module: the database client
// gets the fetch wrapper, and a stored sign-in session means an admin (rule R7).
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 3.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const created: unknown[][] = []
vi.mock('@supabase/supabase-js', () => ({
  createClient: vi.fn((...args: unknown[]) => {
    created.push(args)
    return {}
  }),
}))

import { initClient } from '../src/lib/api'
import { telemetry, resetTelemetry } from '../src/lib/telemetry/attach'

const URL_LOCAL = 'https://abcdefgh.supabase.co'
let posts: string[] = []

function useForm(): void {
  const root = document.createElement('section')
  const button = document.createElement('button')
  button.dataset.tm = 'filter-weapon'
  root.appendChild(button)
  document.body.appendChild(root)
  const stop = telemetry('ranklist')(root)
  button.click()
  stop?.()
}

beforeEach(() => {
  created.length = 0
  posts = []
  vi.stubGlobal('fetch', vi.fn((url: string) => {
    posts.push(String(url))
    return Promise.resolve(new Response('', { status: 200 }))
  }))
})
afterEach(() => {
  resetTelemetry()
  localStorage.clear()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('initClient and the Telemetry module', () => {
  it('TM.41 the database client gets the fetch wrapper, and a visitor sends counts to the same project', () => {
    initClient(URL_LOCAL, 'anon-key')
    const options = created[0][2] as { global?: { fetch?: unknown } }
    expect(typeof options.global?.fetch).toBe('function')
    useForm()
    expect(posts.map((u) => u.split('?')[0])).toEqual([`${URL_LOCAL}/rest/v1/rpc/fn_telemetry_ping`])
  })

  it('TM.42 a stored sign-in session of the project means an admin: nothing is sent', () => {
    localStorage.setItem('sb-abcdefgh-auth-token', '{"access_token":"x"}')
    initClient(URL_LOCAL, 'anon-key')
    useForm()
    expect(posts).toEqual([])
  })
})
