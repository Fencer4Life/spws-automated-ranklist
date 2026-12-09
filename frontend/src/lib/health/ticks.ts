// The axis ticks and the number texts of the Health dashboard. They are the
// functions `ticks`, `tickText`, `fmt` and `f1` of the accepted mock
// (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5). ADR-126.
// Plain code with no DOM. Tests: HDASH.01–02.

import { fmt, f1, dec } from './text'

export { fmt, f1 }

/**
 * The step and the top of a y axis for the largest value `m`: approximately four
 * steps. A step is 1, 2, 5 or 10 times a power of ten; 2.5 only from 10, where
 * the tick has no decimal.
 */
export function ticks(m: number): { step: number; max: number } {
  if (m <= 0) m = 1
  const raw = m / 4
  const p = Math.pow(10, Math.floor(Math.log10(raw)))
  const q = raw / p
  const options = p >= 10 ? [1, 2, 2.5, 5, 10] : [1, 2, 5, 10]
  let step = 10 * p
  for (const o of options) {
    if (q <= o) {
      step = o * p
      break
    }
  }
  return { step, max: step * Math.ceil(m / step - 1e-9) }
}

/** The text of one tick: one decimal below a step of 1, two decimals below a step of 0.1. */
export function tickText(v: number, step: number): string {
  if (step >= 1) return fmt(v)
  return step >= 0.1 ? f1(v) : dec(v, 2)
}
