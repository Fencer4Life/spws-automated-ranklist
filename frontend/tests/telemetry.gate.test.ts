// @vitest-environment node
// TMGATE.01–TMGATE.08 — the gate of the eight rules R1–R8 of ADR-126 (signed
// 2026-12-08), plan telemetry-implementation-plan rev 4, section 6, release 3.
// Each rule has two tests: the real code holds the rule, and a changed copy
// (a mutation) breaks it. A rule that no mutation can break is no gate.
import { describe, it, expect } from 'vitest'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import * as registry from '../src/lib/telemetry/registry'
import { TELEMETRY_NAMES } from '../src/lib/telemetry/names.generated'
import { scanProject, scanSource } from '../scripts/telemetry/scan'
import type { FileScan } from '../scripts/telemetry/scan'
import {
  checkControls, checkExamples, checkFixed, checkGone, checkLists, checkNames, checkRegistry, checkRoots, checkWindows, currentNames,
} from '../scripts/telemetry/gate'
import type { Registry } from '../scripts/telemetry/gate'
import { render } from '../scripts/telemetry/names'

const ROOT = join(__dirname, '..')
const SRC = join(ROOT, 'src')
const project = scanProject(SRC)
const reg = registry as Registry
const readPage = (name: string) => (existsSync(join(ROOT, 'public', name)) ? readFileSync(join(ROOT, 'public', name), 'utf8') : null)
const readElement = (file: string) => readFileSync(join(SRC, file), 'utf8')

/** A copy of the project with one more component, or one component changed. */
function withFile(file: string, source: string): Map<string, FileScan> {
  return new Map(project).set(file, scanSource(source, file))
}
const clone = (): Registry => JSON.parse(JSON.stringify(reg))

describe('the gate of the telemetry rules', () => {
  it('TMGATE.01 R1: each custom element and each form is in the Form registry', () => {
    expect(checkRegistry(project, reg)).toEqual([])
  })
  it('TMGATE.01m a new custom element with no entry fails', () => {
    const p = withFile('ce/HallElement.svelte', "<svelte:options customElement={{ tag: 'spws-hall' }} /><p>x</p>")
    expect(checkRegistry(p, reg).join()).toContain('<spws-hall> has no form')
  })

  it('TMGATE.02 R2: the root of each form has the attachment and an error boundary, and each plain page its script', () => {
    expect(checkRoots(project, reg, readPage)).toEqual([])
  })
  it('TMGATE.02m a root with no attachment fails, and a page with no script fails', () => {
    const p = withFile('components/FtlExport.svelte', '<div><button data-tm="close">x</button></div>')
    const problems = checkRoots(p, reg, () => '<html></html>').join()
    expect(problems).toContain('FtlExport.svelte: the root of the form ftl has no {@attach')
    expect(problems).toContain('no <svelte:boundary>')
    expect(problems).toContain('kalkulator-punktow.html: the page has no telemetry page script')
  })

  it('TMGATE.03 R3: each control of a public component has a name or a skip reason', () => {
    expect(checkControls(project, reg)).toEqual([])
  })
  it('TMGATE.03m a control with no name fails, and a skip with no reason fails', () => {
    const p = withFile('components/OdsButton.svelte', '<button onclick={go}>a</button><button data-tm-skip onclick={go}>b</button>')
    const problems = checkControls(p, reg).join()
    expect(problems).toContain('OdsButton.svelte:1: the <button> has no data-tm')
    expect(problems).toContain('data-tm-skip needs a reason')
  })

  it('TMGATE.04 R4: each name has lower-case letters, digits and hyphens, at most 40 characters', () => {
    expect(checkNames(project, reg)).toEqual([])
  })
  it('TMGATE.04m a name that says how the control looks in capitals fails', () => {
    const p = withFile('components/RevenueReport.svelte', '<button data-tm="Blue_Button">a</button>')
    expect(checkNames(p, reg).join()).toContain('"Blue_Button" is not a valid telemetry name')
  })

  it('TMGATE.05 R5: a name is fixed text, a fixed kind, or a fixed tm of each caller', () => {
    expect(checkFixed(project)).toEqual([])
  })
  it('TMGATE.05m a name from data fails, in the element and in the caller', () => {
    const p = withFile('components/RanklistTable.svelte', '<tr data-tm={`row-${row.id_fencer}`} onclick={open}></tr><OdsButton tm={row.name} />')
    const problems = checkFixed(p).join()
    expect(problems).toContain('RanklistTable.svelte:1: data-tm is an expression')
    expect(problems).toContain('the tm of <OdsButton> is not fixed text')
  })

  it('TMGATE.06 R6: the generated list is current, and no name is gone with no record', () => {
    expect(readFileSync(join(SRC, 'lib', 'telemetry', 'names.generated.ts'), 'utf8')).toBe(render(SRC))
    const listed = Object.fromEntries(Object.entries(TELEMETRY_NAMES).map(([id, names]) => [id, Object.keys(names)]))
    expect(checkGone(listed, currentNames(project, reg), reg)).toEqual([])
  })
  it('TMGATE.06m a name that is gone fails; a rename or a retired record passes', () => {
    const before = { ftl: ['close', 'download-xml'] }
    const now = { ftl: ['close', 'download-all'] }
    expect(checkGone(before, now, reg).join()).toContain('"download-xml" is gone from the code')
    const renamed = clone()
    renamed.FORMS.find((f) => f.id === 'ftl')!.renames = { 'download-xml': 'download-all' }
    expect(checkGone(before, now, renamed)).toEqual([])
    const retired = clone()
    retired.FORMS.find((f) => f.id === 'ftl')!.retired = ['download-xml']
    expect(checkGone(before, now, retired)).toEqual([])
  })

  it('TMGATE.07 R7: each component is in one list, and an admin component has no telemetry', () => {
    expect(checkLists(project, reg)).toEqual([])
  })
  it('TMGATE.07m a component in no list fails, and an admin component with a name fails', () => {
    const p = withFile('components/HallDisplay.svelte', '<p>x</p>')
    expect(checkLists(p, reg).join()).toContain('HallDisplay.svelte: the component must be in one list')
    const q = withFile('components/EventManager.svelte', '<button data-tm="save">s</button>')
    expect(checkLists(q, reg).join()).toContain('EventManager.svelte: an admin component has no data-tm')
  })

  it('TMGATE.08 R8: each form has example data for the heat map', () => {
    expect(checkExamples(project, reg, readPage, readElement)).toEqual([])
  })
  it('TMGATE.08m a form with no example data fails', () => {
    const r = clone()
    r.FORMS.find((f) => f.id === 'ftl')!.example = ''
    expect(checkExamples(project, r, readPage, readElement).join()).toContain('the form ftl has no example data')
    expect(checkExamples(project, reg, readPage, () => '<p>no attribute</p>').join()).toContain('no element of it has the attribute demo')
  })

  // Plan doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html (signed 9 Dec 2026): a window
  // has an opener, a control of the form that opens it; the dashboard opens the window with it.
  it('TMGATE.01o the drilldown modal is the form drilldown, and its opener is a real control of the ranklist', () => {
    const drilldown = reg.FORMS.find((f) => f.id === 'drilldown')
    expect(drilldown).toMatchObject({ root: 'components/DrilldownModal.svelte', places: ['ranklist'], opener: { form: 'ranklist', name: 'row-open-drilldown' } })
    expect(reg.FORMS.findIndex((f) => f.id === 'drilldown')).toBe(reg.FORMS.findIndex((f) => f.id === 'ranklist') + 1)
    expect(reg.FORMS.find((f) => f.id === 'ranklist')!.components).not.toContain('components/DrilldownModal.svelte')
    expect(reg.FORMS.find((f) => f.id === 'ranklist')!.retired).toEqual(['drilldown-close', 'drilldown-export-ods', 'drilldown-tournament-link'])
    expect(Object.keys(TELEMETRY_NAMES.drilldown).sort()).toEqual([
      'chart-row', 'close', 'export-ods', 'lang-toggle', 'read-end', 'read-half', 'result-row', 'tournament-link', 'view-switch',
    ])
  })
  it('TMGATE.01om an opener that names no control of its form fails, and an opener form that does not exist fails', () => {
    const r = clone()
    r.FORMS.find((f) => f.id === 'drilldown')!.opener = { form: 'ranklist', name: 'no-such-control' }
    expect(checkRegistry(project, r).join()).toContain('the opener no-such-control of the form drilldown is not a control of the form ranklist')
    const s = clone()
    s.FORMS.find((f) => f.id === 'drilldown')!.opener = { form: 'hall', name: 'row-open-drilldown' }
    expect(checkRegistry(project, s).join()).toContain('the opener form hall of the form drilldown is not in FORMS')
  })

  it('TMGATE.09 R9: each window of a public component is the root of a form, a frame around a form, or for the admin only', () => {
    expect(checkWindows(project, reg)).toEqual([])
  })
  it('TMGATE.09m a new window with no form fails; a frame record of a form that the file does not hold fails', () => {
    const r = clone()
    r.PUBLIC_COMPONENTS.push('components/HallModal.svelte')
    const p = withFile('components/HallModal.svelte', '<div role="dialog" aria-modal="true"><button data-tm="close">x</button></div>')
    expect(checkWindows(p, r).join()).toContain('HallModal.svelte:1: the window is not the root of a form (rule R9)')
    // The same window for the admin only passes.
    const q = withFile('components/HallModal.svelte', '<div role="alertdialog" data-tm-skip="admin"><button data-tm-skip="admin">x</button></div>')
    expect(checkWindows(q, r)).toEqual([])
    // A frame record that names a form whose root the file does not hold fails.
    const s = clone()
    s.WINDOW_FORMS['components/RegistrationModal.svelte'] = 'ftl'
    expect(checkWindows(project, s).join()).toContain('RegistrationModal.svelte: the window frame names the form ftl, but the file does not hold FtlExport')
  })
})
