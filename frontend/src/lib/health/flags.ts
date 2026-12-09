// The column "Look at" of a form tab: four fixed rules, the function `flag` of
// the accepted mock (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5).
// It is a pointer, not a decision. ADR-126. Plain code with no DOM. Tests: HDASH.11, HFORM.04.

import { ht } from './text'

export interface ElementStats {
  /** The uses of the UI element in the period. */
  uses: number
  /** The clicks on the element that did nothing. */
  dead: number
  /** The uses for each 100 views. */
  per100: number
  /** The uses for each 100 views on a phone. */
  ph100: number
  /** The uses for each 100 views on a desktop. */
  de100: number
  /** The signals of confusion (rage, dead, invalid) for each 100 views. */
  conf100: number
}

export type Flag = 'conf' | 'never' | 'gap' | 'core'

/** The text of a flag in the language of the application. */
export function flagText(f: Flag): string {
  if (f === 'conf') return ht('flag_conf')
  if (f === 'never') return ht('flag_never')
  if (f === 'gap') return ht('flag_gap')
  return ht('flag_core')
}

/** The first rule that is true, in this sequence; null when no rule is true. */
export function flag(st: ElementStats): Flag | null {
  if (st.conf100 >= 3) return 'conf'
  if (st.uses < 0.5 && st.dead < 0.5) return 'never'
  if (st.de100 >= 2 && st.ph100 < st.de100 / 2) return 'gap'
  if (st.per100 >= 30) return 'core'
  return null
}
