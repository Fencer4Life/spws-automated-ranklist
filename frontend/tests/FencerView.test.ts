// FADMUI.40–48 — the view "Fencers" as one component (ADR-129 release 2; the
// sheet approved on 15 Dec 2026: S1, S3, S4, S5, Q1 A, D13 A). Invented names.
import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import { tick } from 'svelte'
import FencerView from '../src/components/FencerView.svelte'
import type { FencerListItem, FencerWithAliases } from '../src/lib/types'

const F = (id: number, sur: string, first: string, by: number | null, estimated: boolean): FencerListItem => ({
  id_fencer: id, txt_surname: sur, txt_first_name: first, int_birth_year: by, txt_club: null,
  enum_gender: 'M', bool_birth_year_estimated: estimated, txt_nationality: 'POL',
})
const FENCERS = [F(212, 'GRABOWIECKI', 'Sławomir', 1973, false), F(381, 'GRABOWIECKI', 'Slawomir', 1972, true)]
const ALIAS = (unrev: number) => ({ id_fencer: 199, txt_first_name: 'Zenon', txt_surname: 'ŁUKOMSKI', json_name_aliases: ['LUKOMSKI Zenek'],
  json_revoked_aliases: [], alias_count: 1, ts_last_alias_added: null, int_unreviewed_alias_count: unrev }) as FencerWithAliases

function api() {
  return {
    fetchFencersMadeByIngest: vi.fn().mockResolvedValue([{ id_fencer: 381, txt_event_code: 'PEW3efs-2026-2027', dt_made: '2026-11-28' }]),
    fetchFencerRegistrations: vi.fn().mockResolvedValue([]),
    updateFencerName: vi.fn().mockResolvedValue(undefined),
    adminMergeFencers: vi.fn().mockResolvedValue(undefined),
    deleteIngestFencer: vi.fn().mockResolvedValue(1),
    fetchDeletedFencers: vi.fn().mockResolvedValue([{ id_fencer_deleted: 7, id_fencer: 390, txt_surname: 'NOWACZYŃSKI', txt_first_name: 'Piotr', txt_event_code: 'PEW2efs-2026-2027', dt_deleted: '2026-12-03' }]),
    allowDeletedFencer: vi.fn().mockResolvedValue(undefined),
    fetchFencerSendStates: vi.fn().mockResolvedValue([{ id_fencer: 381, txt_action: 'SAVE', txt_state: 'REFUSED', txt_reason: 'ID_OTHER_PERSON: x', ts_updated: '2026-12-15T13:00:00Z', jsonb_payload: {} }]),
    recordFencerSave: vi.fn().mockResolvedValue(undefined),
    restartFencerSend: vi.fn().mockResolvedValue(undefined),
    sendFencerToProd: vi.fn().mockResolvedValue({ ok: true }),
    transferFencerAlias: vi.fn().mockResolvedValue(undefined),
  }
}

function setup(over: Record<string, unknown> = {}) {
  const a = api()
  const props = {
    candidates: [], fencers: FENCERS, proposals: [], aliasFencers: [ALIAS(1)], isAdmin: true, isCert: true,
    seasonEndYear: 2027, sendDelayMs: 0, api: a,
    onupdatebirthyear: vi.fn().mockResolvedValue(undefined), onupdategender: vi.fn().mockResolvedValue(undefined),
    onfetchhistory: vi.fn().mockResolvedValue([]), reloadFencers: vi.fn().mockResolvedValue(undefined),
    reloadAliases: vi.fn().mockResolvedValue(undefined), onaliaskeep: vi.fn(), onaliascreate: vi.fn(), onaliasdiscard: vi.fn(),
    ...over,
  }
  return { a, props, ...render(FencerView, { props }) }
}

const settle = async () => { for (let i = 0; i < 6; i++) { await new Promise((r) => setTimeout(r, 0)); await tick() } }
const tabs = (c: HTMLElement) => [...c.querySelectorAll('.tab-btn')]

async function openRow(c: HTMLElement, first: string) {
  const row = [...c.querySelectorAll('[data-field="fencer-row"]')].find((r) => r.querySelector('.card-header .fencer-name')?.textContent?.includes(first))!
  await fireEvent.click(row.querySelector('.card-header')!)
  await settle()
}

describe('the view "Fencers"', () => {
  it('FADMUI.40 three tabs in the order of the sheet, with counts; the view opens on the first tab with work (S1)', async () => {
    const { container } = setup()
    await settle()
    expect(tabs(container).map((b) => b.getAttribute('data-tab'))).toEqual(['birth_year_review', 'aliases', 'identities'])
    expect(tabs(container)[0].querySelector('[data-field="tab-count"]')!.textContent).toBe('1')
    expect(tabs(container)[1].querySelector('[data-field="tab-count"]')!.textContent).toBe('1')
    expect(tabs(container)[2].querySelector('[data-field="tab-count"]')).toBeNull()
    expect(tabs(container)[0].classList.contains('active')).toBe(true)
    expect(tabs(container)[2].textContent).toContain('Dopasowania')
  })

  it('FADMUI.41 with no birth year to confirm and an alias to review, it opens on "Aliasy"', async () => {
    const { container } = setup({ fencers: [F(212, 'GRABOWIECKI', 'Sławomir', 1973, false)] })
    await settle()
    expect(tabs(container)[1].classList.contains('active')).toBe(true)
  })

  it('FADMUI.42 a save on CERT records one send and starts "fencer to PROD" once (D13 A)', async () => {
    const { container, a } = setup()
    await settle()
    await openRow(container, 'Slawomir')
    await fireEvent.input(container.querySelector('[data-field="first-name-input"]')!, { target: { value: 'Sławomir' } })
    await fireEvent.click(container.querySelector('[data-field="save-btn"]')!)
    await settle()
    expect(a.updateFencerName).toHaveBeenCalledWith(381, 'GRABOWIECKI', 'Sławomir')
    expect(a.recordFencerSave).toHaveBeenCalledTimes(1)
    expect(a.recordFencerSave).toHaveBeenCalledWith(381)
    expect(a.sendFencerToProd).toHaveBeenCalledTimes(1)
  })

  it('FADMUI.43 the PROD page sends nothing and reads no send state', async () => {
    const { container, a } = setup({ isCert: false })
    await settle()
    await openRow(container, 'Slawomir')
    await fireEvent.click(container.querySelector('[data-field="save-btn"]')!)
    await settle()
    expect(a.sendFencerToProd).not.toHaveBeenCalled()
    expect(a.fetchFencerSendStates).not.toHaveBeenCalled()
  })

  it('FADMUI.44 merge: the search, the confirm window, the write and the send (S3)', async () => {
    const { container, a, props } = setup()
    await settle()
    await openRow(container, 'Slawomir')
    await fireEvent.click(container.querySelector('[data-field="merge-btn"]')!)
    await settle()
    const option = container.querySelector('[data-field="fencer-search-modal"] [data-field="fencer-option"] input') as HTMLInputElement
    await fireEvent.change(option)
    await fireEvent.click(container.querySelector('[data-field="fencer-search-modal"] [data-field="confirm-btn"]')!)
    await settle()
    expect(container.querySelector('[data-field="fencer-action-confirm"]')!.getAttribute('data-action')).toBe('MERGE')
    await fireEvent.click(container.querySelector('[data-field="fencer-action-confirm"] [data-field="confirm-btn"]')!)
    await settle()
    expect(a.adminMergeFencers).toHaveBeenCalledWith(212, 381)
    expect(a.sendFencerToProd).toHaveBeenCalledWith(212)
    expect(props.reloadFencers).toHaveBeenCalled()
  })

  it('FADMUI.45 delete: the confirm window, the write and the send (S3)', async () => {
    const { container, a } = setup()
    await settle()
    await openRow(container, 'Slawomir')
    await fireEvent.click(container.querySelector('[data-field="delete-btn"]')!)
    await settle()
    expect(container.querySelector('[data-field="fencer-action-confirm"]')!.getAttribute('data-action')).toBe('DELETE')
    await fireEvent.click(container.querySelector('[data-field="fencer-action-confirm"] [data-field="confirm-btn"]')!)
    await settle()
    expect(a.deleteIngestFencer).toHaveBeenCalledWith(381)
    expect(a.sendFencerToProd).toHaveBeenCalledWith(381)
  })

  it('FADMUI.46 taking a delete back goes to PROD too (Q1 A)', async () => {
    const { container, a } = setup()
    await settle()
    await fireEvent.click(container.querySelector('[data-field="allow-deleted"]')!)
    await settle()
    expect(a.allowDeletedFencer).toHaveBeenCalledWith(7)
    expect(a.sendFencerToProd).toHaveBeenCalledWith(390)
  })

  it('FADMUI.47 "Send to PROD again" starts the recorded send again; the page writes no action and no payload (S4)', async () => {
    const { container, a } = setup()
    await settle()
    await openRow(container, 'Slawomir')
    await fireEvent.click(container.querySelector('[data-field="prod-again"]')!)
    await settle()
    expect(a.restartFencerSend).toHaveBeenCalledWith(381)
    expect(a.recordFencerSave).not.toHaveBeenCalled()
    expect(a.sendFencerToProd).toHaveBeenCalledWith(381)
  })

  it('FADMUI.48 "Transfer" of an alias opens the fencer search, not a browser prompt (S5)', async () => {
    const prompt = vi.spyOn(window, 'prompt')
    const { container, a, props } = setup()
    await settle()
    await fireEvent.click(tabs(container)[1])
    await settle()
    // The tab opens the first row with an alias that nobody reviewed by itself.
    await fireEvent.click(container.querySelector('[data-field="btn-transfer"]')!)
    await settle()
    const option = container.querySelector('[data-field="fencer-search-modal"] [data-field="fencer-option"] input') as HTMLInputElement
    await fireEvent.change(option)
    await fireEvent.click(container.querySelector('[data-field="fencer-search-modal"] [data-field="confirm-btn"]')!)
    await settle()
    expect(prompt).not.toHaveBeenCalled()
    expect(a.transferFencerAlias).toHaveBeenCalledWith(199, 212, 'LUKOMSKI Zenek')
    expect(props.reloadAliases).toHaveBeenCalled()
  })
})
