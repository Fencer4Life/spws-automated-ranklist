// The tabs of the Health dashboard: System, Database, and one tab for each entry
// of the Form registry (rule R1, ADR-126). A new form of the registry gets its
// tab with no change here. Plain code with no DOM. Test: HDASH.18.

import { FORMS } from '../telemetry/registry.ts'
import { htOr } from './text'

export interface HealthTab {
  id: string
  /** The label, in two lines (mock rev 4). */
  label: [string, string]
  kind: 'health' | 'form' | 'informational'
}

export function healthTabs(): HealthTab[] {
  // A window (a form with an opener, rule R9) is in the group of its opener form:
  // the strip draws a separator only between two groups, and the window stands
  // directly after the opener form in the Form registry (decision D4 of 9 Dec 2026).
  const kindOf = (id: string) => FORMS.find((f) => f.id === id)?.kind
  return [
    { id: 'system', label: ['System', 'health'], kind: 'health' },
    { id: 'database', label: ['Database', 'limits'], kind: 'health' },
    ...FORMS.map((f): HealthTab => ({ id: f.id, label: f.label, kind: (f.opener && kindOf(f.opener.form)) || f.kind })),
  ]
}

/** Release 4 showed the two health tabs. Release 5 adds one tab for each form of the Form registry. */
export const RELEASED_TABS: HealthTab[] = healthTabs()

/**
 * The two lines of a tab in the language of the application. A tab with no text
 * key shows the label of the Form registry, so a new form needs no text here.
 */
export function tabLabel(tab: HealthTab): [string, string] {
  return [htOr(`tab_${tab.id}_1`, tab.label[0]), htOr(`tab_${tab.id}_2`, tab.label[1])]
}

/** The name of a form in a legend and in a tile: Ranklist, Entry list, Points table. */
export function formName(id: string): string {
  const f = FORMS.find((x) => x.id === id)
  const registry = !f ? id : f.label[1] === 'form' ? f.label[0] : `${f.label[0]} ${f.label[1]}`
  return htOr(`form_${id}`, registry)
}

// The colours of the accepted mock, one for each form. Colour follows the form,
// never its rank, so a filter does not repaint a line.
const COLORS: Record<string, string> = {
  ranklist: '#257de0',
  calendar: '#f47230',
  registration: '#00b894',
  entrylist: '#f2a600',
  ftl: '#ee7fac',
  revenue: '#008a17',
  calculator: '#6a4ce2',
  table: '#ec4647',
  rules: '#5b6470',
  // The drilldown modal (9 Dec 2026): it passes its own palette checks and makes no
  // pair of the nine colours worse (issue M4 of the drilldown plan).
  drilldown: '#b5179e',
  // The two pages of the invitation letter (21 Dec 2026, FR-202, FR-203): each passes its
  // own palette checks, and the worst pair of the list does not change.
  letter: '#0f8fa3',
  'letter-parts': '#8c6d1f',
}

/** A form with no colour here (a new entry of the registry) gets the neutral colour. */
export function formColor(id: string): string {
  return COLORS[id] ?? '#3a4250'
}

/** Each form of the registry: its id, its name and its colour. */
export function formList(): { id: string; name: string; color: string }[] {
  return FORMS.map((f) => ({ id: f.id, name: formName(f.id), color: formColor(f.id) }))
}
