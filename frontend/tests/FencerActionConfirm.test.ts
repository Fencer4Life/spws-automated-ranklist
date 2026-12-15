// FADMUI.24–26 — the window that confirms a merge or a delete of a fencer (S3,
// C3; the sheet of ADR-129 release 2, approved on 15 Dec 2026). Invented names.
import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import FencerActionConfirm from '../src/components/FencerActionConfirm.svelte'

describe('FencerActionConfirm', () => {
  it('FADMUI.24 a merge names the entry that goes, the fencer that stays, the results and the new alias', async () => {
    const onconfirm = vi.fn()
    const { container } = render(FencerActionConfirm, {
      props: {
        open: true, action: 'MERGE', onconfirm, onclose: vi.fn(),
        rows: [['Znika', 'GRABOWIECKI Slawomir · #381'], ['Zostaje', 'GRABOWIECKI Sławomir · #212'],
               ['Przechodzi', '1 wyn.'], ['Nowy alias', 'GRABOWIECKI Slawomir']],
      },
    })
    expect(container.querySelector('[data-field="fencer-action-confirm"]')!.getAttribute('data-action')).toBe('MERGE')
    expect(container.querySelectorAll('[data-field="confirm-row"]').length).toBe(4)
    await fireEvent.click(container.querySelector('[data-field="confirm-btn"]')!)
    expect(onconfirm).toHaveBeenCalledTimes(1)
  })

  it('FADMUI.25 a delete has the red button and says that the decision is kept', () => {
    const { container } = render(FencerActionConfirm, {
      props: { open: true, action: 'DELETE', rows: [['Zawodnik', 'MROCZKOWSKA Irena · #382']], onconfirm: vi.fn(), onclose: vi.fn() },
    })
    expect(container.querySelector('[data-field="confirm-btn"]')!.classList.contains('danger')).toBe(true)
    expect(container.querySelector('[data-field="confirm-note"]')!.textContent).toContain('Decyzja zostaje zapisana')
  })

  it('FADMUI.26 the buttons lock while the write runs, and Cancel closes', async () => {
    const onclose = vi.fn()
    const { container } = render(FencerActionConfirm, {
      props: { open: true, action: 'DELETE', rows: [], busy: true, onconfirm: vi.fn(), onclose },
    })
    expect((container.querySelector('[data-field="confirm-btn"]') as HTMLButtonElement).disabled).toBe(true)
    await fireEvent.click(container.querySelector('[data-field="cancel-btn"]')!)
    expect(onclose).toHaveBeenCalled()
  })
})
