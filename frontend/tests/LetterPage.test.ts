// LPAGE.01–07 — the Letter page, „Strona komunikatu” (FR-202; plan
// doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 2, signed
// 21 Dec 2026). Each event in this file is invented.
import { describe, it, expect, beforeEach } from 'vitest'
import { render, waitFor } from '@testing-library/svelte'
import LetterPage from '../src/components/LetterPage.svelte'
import type { LetterEvent } from '../src/lib/letterContent'
import { setLocale } from '../src/lib/locale.svelte'

const PAGE = 'https://example.org/register.html'

function ev(partial: Partial<LetterEvent> = {}): LetterEvent {
  return {
    id_event: 87,
    txt_code: 'PPW3-2031-2032',
    txt_name: 'PPW3-2031-2032',
    txt_location: 'Miastowo',
    txt_venue_address: 'ul. Testowa 15',
    dt_start: '2032-01-31',
    dt_end: '2032-02-01',
    arr_weapons: ['EPEE', 'FOIL', 'SABRE'],
    num_entry_fee: 250,
    num_entry_fee_2w: 350,
    num_entry_fee_3w: 400,
    txt_entry_fee_currency: 'PLN',
    dt_registration_deadline: '2032-01-25',
    url_registration: `${PAGE}?event=PPW3-2031-2032`,
    url_entry_list: `${PAGE}?event=PPW3-2031-2032&view=list`,
    url_invitation: null,
    bool_use_spws_registration: true,
    txt_payee: 'Klub Testowy',
    txt_iban: 'PL00 0000 0000 0000 0000 0000 0000',
    txt_organizer_email: null,
    ...partial,
  }
}

function page(partial: Partial<LetterEvent> = {}, today = '2032-01-10') {
  return render(LetterPage, { props: { event: ev(partial), registerPage: PAGE, today } })
}

describe('LPAGE — the Letter page', () => {
  beforeEach(() => setLocale('pl'))

  it('LPAGE.01: the head has the full name, the code and the weapons', () => {
    const { container } = page()
    expect(container.querySelector('[data-field="letter-name"]')!.textContent).toBe('3 Puchar Polski Weteranów')
    expect(container.querySelector('[data-field="letter-code"]')!.textContent).toBe('PPW3-2031-2032')
    expect([...container.querySelectorAll('[data-field="letter-weapon"]')].map((w) => w.textContent))
      .toEqual(['szpada', 'floret', 'szabla'])
  })

  it('LPAGE.02: the four facts: the dates, the place with the map link, the fee, the last day', () => {
    const { container } = page()
    expect(container.querySelector('[data-field="letter-dates"]')!.textContent).toContain('31 stycznia – 1 lutego 2032')
    expect(container.querySelector('[data-field="letter-place"]')!.textContent).toContain('Miastowo, ul. Testowa 15')
    const map = container.querySelector('[data-tm="letter-map"]') as HTMLAnchorElement
    expect(map.href).toContain('https://www.google.com/maps/search/?api=1&query=')
    expect(container.querySelector('[data-field="letter-fee"]')!.textContent).toContain('250 zł · 350 zł · 400 zł')
    const register = container.querySelector('[data-tm="letter-register"]') as HTMLAnchorElement
    expect(register.textContent).toContain('Zgłoś się do 25 stycznia')
    expect(register.href).toBe(`${PAGE}?event=PPW3-2031-2032`)
  })

  it('LPAGE.03: the button of the own letter stands first, only when the event has an own letter', () => {
    const none = page()
    expect(none.container.querySelector('[data-tm="letter-own"]')).toBeNull()
    none.unmount()
    const { container } = page({ url_invitation: 'https://host.example/komunikat.pdf' })
    const own = container.querySelector('[data-tm="letter-own"]') as HTMLAnchorElement
    expect(own.href).toBe('https://host.example/komunikat.pdf')
    // the language switch is not an action of the page
    const actions = [...container.querySelectorAll('a[data-tm], button[data-tm]')]
      .map((a) => a.getAttribute('data-tm') ?? '')
      .filter((tm) => !tm.startsWith('lang'))
    expect(actions[0]).toBe('letter-own')
  })

  it('LPAGE.04: a link of the own letter that is the Letter page itself gives no button', () => {
    const { container } = page({ url_invitation: `${PAGE}?event=PPW3-2031-2032&view=letter` })
    expect(container.querySelector('[data-tm="letter-own"]')).toBeNull()
  })

  it('LPAGE.05: after the last day for entries the red button is closed', () => {
    const { container } = page({}, '2032-01-26')
    expect(container.querySelector('[data-tm="letter-register"]')).toBeNull()
    expect(container.querySelector('[data-field="letter-closed"]')!.textContent).toContain('Zgłoszenia zamknięte')
  })

  it('LPAGE.06: the page has no schedule, and „Napisz do organizatora” needs an e-mail', () => {
    const { container } = page()
    expect(container.textContent).not.toContain('[godz.]')
    expect(container.querySelector('[data-part="schedule"]')).toBeNull()
    expect(container.querySelector('[data-tm="letter-contact"]')).toBeNull()
    const withMail = page({ txt_organizer_email: 'organizator@example.org' })
    const contact = withMail.container.querySelector('[data-tm="letter-contact"]') as HTMLAnchorElement
    expect(contact.href).toBe('mailto:organizator@example.org')
  })

  it('LPAGE.07: the entry list button and the closed blocks', () => {
    const { container } = page()
    const list = container.querySelector('[data-tm="letter-entry-list"]') as HTMLAnchorElement
    expect(list.href).toBe(`${PAGE}?event=PPW3-2031-2032&view=list`)
    expect(container.querySelectorAll('[data-tm="letter-block"]').length).toBeGreaterThanOrEqual(2)
    expect(container.querySelector('[data-tm="letter-calendar"]')).not.toBeNull()
  })

  // Rev 3, E2 A: the Parts page is for the organizer only.
  it('LPAGE.09: the Letter page has no link to the Parts page', () => {
    const { container } = page()
    expect(container.querySelector('[data-tm="letter-parts-link"]')).toBeNull()
    expect(container.innerHTML).not.toContain('view=parts')
    expect(container.textContent).not.toContain('Dla organizatora')
  })

  // The user, 21 Dec 2026 (sheet question W2 = A): the organizer did not write this
  // page, so its head does not say „Komunikat organizatora”.
  it('LPAGE.11: the head of the Letter page says „Informacje o zawodach”, in Polish and in English', async () => {
    setLocale('pl')
    const { container } = page()
    const head = container.querySelector('.le-kicker')!
    expect(head.textContent).toBe('Informacje o zawodach')
    expect(container.textContent).not.toContain('Komunikat organizatora')
    setLocale('en')
    await waitFor(() => expect(head.textContent).toBe('Event information'))
    setLocale('pl')
  })
})
