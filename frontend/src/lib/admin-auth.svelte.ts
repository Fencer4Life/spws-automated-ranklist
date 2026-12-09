import { getClient } from './api'
import { MOVE_RECORD_LIFE_MS, type MoveRecord } from './versionGuard'

export type AuthStep = 'idle' | 'sign_in' | 'mfa_enroll' | 'mfa_challenge' | 'authenticated'

let step = $state<AuthStep>('idle')
let error = $state('')
let qrCode = $state('')
let secret = $state('')
let enrollFactorId = $state('')
let challengeFactorId = $state('')
let challengeId = $state('')

export function getAuthState() {
  return {
    get step() { return step },
    get error() { return error },
    get qrCode() { return qrCode },
    get secret() { return secret },
  }
}

export function startAuth() {
  step = 'sign_in'
  error = ''
}

export function reset() {
  step = 'idle'
  error = ''
  qrCode = ''
  secret = ''
  enrollFactorId = ''
  challengeFactorId = ''
  challengeId = ''
}

export async function signIn(email: string, password: string) {
  error = ''
  try {
    const { data, error: authError } = await getClient().auth.signInWithPassword({ email, password })
    if (authError) {
      error = authError.message
      return
    }
    if (!data.user) {
      error = 'Sign-in failed'
      return
    }

    // Skip MFA entirely on localhost (local dev convenience)
    const isLocalhost = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'
    if (isLocalhost) {
      step = 'authenticated'
      return
    }

    // Check MFA enrollment
    const { data: factors, error: factorError } = await getClient().auth.mfa.listFactors()
    if (factorError) {
      error = factorError.message
      return
    }

    const totpFactors = factors?.totp ?? []
    if (totpFactors.length === 0) {
      // First time: need to enroll MFA
      const { data: enroll, error: enrollError } = await getClient().auth.mfa.enroll({
        factorType: 'totp',
      })
      if (enrollError) {
        error = enrollError.message
        return
      }
      enrollFactorId = enroll.id
      qrCode = enroll.totp.qr_code
      secret = enroll.totp.secret
      step = 'mfa_enroll'
    } else {
      // Returning user: challenge
      challengeFactorId = totpFactors[0].id
      const { data: challenge, error: challengeError } = await getClient().auth.mfa.challenge({
        factorId: challengeFactorId,
      })
      if (challengeError) {
        error = challengeError.message
        return
      }
      challengeId = challenge.id
      step = 'mfa_challenge'
    }
  } catch (e: unknown) {
    error = e instanceof Error ? e.message : String(e)
  }
}

export async function confirmEnroll(code: string) {
  error = ''
  try {
    const { data: challenge, error: challengeError } = await getClient().auth.mfa.challenge({
      factorId: enrollFactorId,
    })
    if (challengeError) {
      error = challengeError.message
      return
    }
    const { error: verifyError } = await getClient().auth.mfa.verify({
      factorId: enrollFactorId,
      challengeId: challenge.id,
      code,
    })
    if (verifyError) {
      error = verifyError.message
      return
    }
    step = 'authenticated'
  } catch (e: unknown) {
    error = e instanceof Error ? e.message : String(e)
  }
}

export async function verifyChallenge(code: string) {
  error = ''
  try {
    const { error: verifyError } = await getClient().auth.mfa.verify({
      factorId: challengeFactorId,
      challengeId,
      code,
    })
    if (verifyError) {
      error = verifyError.message
      return
    }
    step = 'authenticated'
  } catch (e: unknown) {
    error = e instanceof Error ? e.message : String(e)
  }
}

export async function signOut() {
  await getClient().auth.signOut()
  reset()
}

/** The admin session ends 59 minutes after the sign-in (App.svelte runs the timer). */
export const ADMIN_TIMEOUT_MS = 59 * 60 * 1000

/**
 * After a move of the version guard (ADR-127, section 4.4 of
 * doc/plans/page-moves-to-newest-release-plan-2026-12-09.html), the page keeps
 * the sign-in. The Supabase session is still in localStorage with the second
 * factor done; only the page forgot it. Only a fresh move record of this tab
 * allows it, so a manual reload opens the sign-in as before. The 59-minute limit
 * counts from the first sign-in, so a move never makes the session longer.
 */
export async function restoreAfterMove(
  record: MoveRecord | null,
  now: number = Date.now(),
): Promise<{ view: string | null; adminStart: number } | null> {
  if (!record || record.adminStart === null) return null
  const age = now - record.at
  if (age < 0 || age > MOVE_RECORD_LIFE_MS) return null
  try {
    const { data: sessionData } = await getClient().auth.getSession()
    if (!sessionData.session) return null
    const { data: level, error: levelError } = await getClient().auth.mfa.getAuthenticatorAssuranceLevel()
    if (levelError || level?.currentLevel !== 'aal2') return null
  } catch {
    return null
  }
  if (now - record.adminStart >= ADMIN_TIMEOUT_MS) {
    await signOut()
    return null
  }
  step = 'authenticated'
  return { view: record.view, adminStart: record.adminStart }
}
