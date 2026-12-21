// LPARTS.01–08 — the Parts page of the invitation letter, „Elementy do komunikatu”
// (FR-203; plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 2,
// signed 21 Dec 2026). Each event in this file is invented.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, fireEvent, waitFor } from '@testing-library/svelte'
import LetterParts from '../src/components/LetterParts.svelte'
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

function page(partial: Partial<LetterEvent> = {}, env: 'PROD' | 'CERT' = 'PROD') {
  return render(LetterParts, { props: { event: ev(partial), env, registerPage: PAGE } })
}

class FakeItem {
  constructor(public items: Record<string, Blob | Promise<Blob>>) {}
}

describe('LPARTS — the Parts page', () => {
  let written: FakeItem[] = []
  beforeEach(() => {
    setLocale('pl')
    written = []
    vi.stubGlobal('ClipboardItem', FakeItem)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { write: vi.fn(async (items: FakeItem[]) => { written.push(...items) }), writeText: vi.fn(async () => {}) },
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('LPARTS.01: the head has the full name, the code, the city and the dates; the Word button is first', () => {
    const { container } = page()
    expect(container.querySelector('[data-field="parts-name"]')!.textContent).toBe('3 Puchar Polski Weteranów')
    const sub = container.querySelector('[data-field="parts-sub"]')!.textContent!
    expect(sub).toContain('PPW3-2031-2032')
    expect(sub).toContain('Miastowo')
    expect(sub).toContain('31 stycznia – 1 lutego 2032')
    // the language switch is not an action of the page
    const buttons = [...container.querySelectorAll('button')].filter((x) => !(x.getAttribute('data-tm') ?? '').startsWith('lang'))
    expect(buttons[0].getAttribute('data-tm')).toBe('parts-word')
    expect(buttons[0].textContent).toContain('Pobierz gotowy komunikat (Word)')
  })

  it('LPARTS.02: each QR part has „Kopiuj obraz” and „Pobierz PNG”; each text part has „Kopiuj”', async () => {
    const { container } = page()
    await waitFor(() => expect(container.querySelectorAll('[data-part^="qr-"] svg')).toHaveLength(3))
    for (const id of ['qr-reg', 'qr-lst', 'qr-map']) {
      const card = container.querySelector(`[data-part="${id}"]`)!
      expect(card.querySelector('[data-tm="parts-qr-copy"]')).not.toBeNull()
      expect(card.querySelector('[data-tm="parts-qr-png"]')).not.toBeNull()
    }
    for (const id of ['when-where', 'fee', 'entries', 'payment', 'schedule', 'rules']) {
      expect(container.querySelector(`[data-part="${id}"] [data-tm="parts-copy"]`), id).not.toBeNull()
    }
  })

  it('LPARTS.03: „Kopiuj” puts formatted text and plain text on the clipboard, and says „Skopiowano”', async () => {
    const { container } = page()
    const button = container.querySelector('[data-part="fee"] [data-tm="parts-copy"]') as HTMLButtonElement
    await fireEvent.click(button)
    await waitFor(() => expect(button.textContent).toContain('Skopiowano'))
    expect(written).toHaveLength(1)
    expect(Object.keys(written[0].items).sort()).toEqual(['text/html', 'text/plain'])
    expect(await (await written[0].items['text/plain']).text()).toContain('2 bronie: 350 zł')
    expect(await (await written[0].items['text/html']).text()).toContain('<table')
  })

  it('LPARTS.04: „Kopiuj obraz” puts a PNG picture of the QR code on the clipboard', async () => {
    const { container } = page()
    await waitFor(() => expect(container.querySelector('[data-part="qr-reg"] svg')).not.toBeNull())
    await fireEvent.click(container.querySelector('[data-part="qr-reg"] [data-tm="parts-qr-copy"]')!)
    await waitFor(() => expect(written).toHaveLength(1))
    expect(Object.keys(written[0].items)).toEqual(['image/png'])
    expect((await written[0].items['image/png']).type).toBe('image/png')
  })

  it('LPARTS.05: „Kopiuj cały tekst” copies each text part', async () => {
    const { container } = page()
    await fireEvent.click(container.querySelector('[data-tm="parts-copy-all"]')!)
    await waitFor(() => expect(written).toHaveLength(1))
    const text = await (await written[0].items['text/plain']).text()
    for (const piece of ['3 Puchar Polski Weteranów', 'Termin i miejsce', 'Opłata startowa', 'Zgłoszenia', 'Płatność', 'Program', 'Zasady']) {
      expect(text, piece).toContain(piece)
    }
  })

  it('LPARTS.06: the parts show the stored links on PROD and on CERT, and no line about short links', async () => {
    for (const env of ['PROD', 'CERT'] as const) {
      const r = page({}, env)
      expect(r.container.querySelector('[data-part="qr-reg"]')!.textContent).toContain('example.org/register.html?event=PPW3-2031-2032')
      expect(r.container.querySelector('[data-part="qr-lst"]')!.textContent).toContain('view=list')
      expect(r.container.querySelector('[data-part="qr-reg"]')!.textContent).not.toContain('weteraniszermierki.pl')
      expect(r.container.querySelector('[data-field="parts-cert-line"]')).toBeNull()
      expect(r.container.textContent).not.toContain('tylko PROD')
      r.unmount()
    }
  })

  it('LPARTS.07: a part with no data does not show', () => {
    const { container } = page({ url_entry_list: null, txt_payee: null, txt_iban: null })
    expect(container.querySelector('[data-part="qr-lst"]')).toBeNull()
    expect(container.querySelector('[data-part="payment"]')).toBeNull()
    expect(container.querySelector('[data-part="fee"]')).not.toBeNull()
  })

  it('LPARTS.08: the page says that the date can change and that an own letter goes to SPWS as before', () => {
    const { container } = page()
    expect(container.querySelector('[data-field="parts-tip"]')!.textContent)
      .toContain('Kod QR zawsze prowadzi do aktualnego terminu')
    expect(container.querySelector('[data-field="parts-own"]')!.textContent).toContain('Masz własny komunikat?')
    expect(container.querySelector('[data-tm="parts-pdf"]')).not.toBeNull()
  })

  // LPOST.05, LPOST.07–08 — plan rev 4, F1 = A and F6 = A. The user named the button
  // on 21 Dec 2026: „Kopiuj FB post”.
  it('LPOST.05: „Kopiuj FB post” puts the post on the clipboard as plain text and says „Skopiowano”', async () => {
    const { container } = page()
    const button = container.querySelector('[data-tm="parts-copy-post"]') as HTMLButtonElement
    expect(button.textContent).toContain('Kopiuj FB post')
    await fireEvent.click(button)
    const writeText = vi.mocked(navigator.clipboard.writeText)
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1))
    const text = String(writeText.mock.calls[0][0])
    expect(text).toContain('⚔️ 3 Puchar Polski Weteranów')
    expect(text).toContain('✍️ Zgłoszenia do 25 stycznia:\nhttps://weteraniszermierki.pl/reg/?evt=87')
    expect(text).not.toContain('<')
    expect(written).toHaveLength(0)
    await waitFor(() => expect(button.textContent).toContain('Skopiowano'))
    expect(container.querySelector('[data-field="parts-post-hint"]')!.textContent).toContain('Kopiuj obraz QR')
    setLocale('en')
    await waitFor(() => expect(button.textContent).toContain('Copy FB post'), { timeout: 4000 })
  })

  function fakeCanvas() {
    const drawn: string[] = []
    const ctx = {
      fillRect: vi.fn(), fillText: vi.fn((s: string) => { drawn.push(s) }),
      measureText: (s: string) => ({ width: s.length * 10 }),
      fillStyle: '', font: '', textAlign: '', textBaseline: '',
    }
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(ctx as never)
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (cb: BlobCallback) {
      cb(new Blob(['png'], { type: 'image/png' }))
    })
    return drawn
  }

  it('LPOST.07: „Kopiuj obraz QR” puts one PNG picture with the event name and the two QR codes on the clipboard', async () => {
    const drawn = fakeCanvas()
    const { container } = page()
    const button = container.querySelector('[data-tm="parts-post-qr-copy"]') as HTMLButtonElement
    expect(button.textContent).toContain('Kopiuj obraz QR')
    await fireEvent.click(button)
    await waitFor(() => expect(written).toHaveLength(1))
    expect(Object.keys(written[0].items)).toEqual(['image/png'])
    // the picture is a promise inside the item (LPARTS.18): wait for it
    expect((await written[0].items['image/png']).type).toBe('image/png')
    expect(drawn).toEqual(['3 Puchar Polski Weteranów', 'Zgłoszenia', 'Lista zgłoszonych'])
    vi.restoreAllMocks()
  })

  it('LPOST.08: „Pobierz PNG” gives the same picture as a file; an event with no entry list link gets one QR code', async () => {
    const drawn = fakeCanvas()
    const saved: string[] = []
    const createObjectURL = vi.fn(() => 'blob:post')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() }))
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved.push(this.download)
    })
    const { container } = page({ url_entry_list: null, bool_use_spws_registration: false })
    await fireEvent.click(container.querySelector('[data-tm="parts-post-qr-png"]')!)
    await waitFor(() => expect(saved).toEqual(['PPW3-2031-2032-post.png']))
    expect(createObjectURL).toHaveBeenCalledTimes(1)
    expect(drawn).toEqual(['3 Puchar Polski Weteranów', 'Zgłoszenia'])
    click.mockRestore()
    vi.restoreAllMocks()
  })

  // The user, 21 Dec 2026, on the sheet (V1, V7): "lets add small inline UI copy
  // button for the URLs, so the user does not need to select the long strings".
  it('LPARTS.17: each link has a small copy button next to it, which copies the full link', async () => {
    const { container } = page()
    const writeText = vi.mocked(navigator.clipboard.writeText)
    const expected: Record<string, string> = {
      'qr-reg': `${PAGE}?event=PPW3-2031-2032`,
      'qr-lst': `${PAGE}?event=PPW3-2031-2032&view=list`,
    }
    for (const [id, link] of Object.entries(expected)) {
      const button = container.querySelector(`[data-part="${id}"] .lp-summary [data-tm="parts-link-copy"]`) as HTMLButtonElement
      expect(button, id).not.toBeNull()
      expect(button.getAttribute('aria-label')).toBe('Kopiuj link')
      expect(button.querySelector('svg')).not.toBeNull()
      await fireEvent.click(button)
      await waitFor(() => expect(writeText).toHaveBeenLastCalledWith(link))
      await waitFor(() => expect(button.getAttribute('aria-label')).toBe('Skopiowano'))
    }
    // the map link is long: its button copies the Google Maps link
    const map = container.querySelector('[data-part="qr-map"] [data-tm="parts-link-copy"]') as HTMLButtonElement
    await fireEvent.click(map)
    await waitFor(() => expect(String(writeText.mock.lastCall![0])).toContain('google.com/maps'))
    // a text part has no link button, and the picture buttons stay
    expect(container.querySelector('[data-part="fee"] [data-tm="parts-link-copy"]')).toBeNull()
    expect(container.querySelector('[data-part="qr-reg"] [data-tm="parts-qr-copy"]')).not.toBeNull()
    expect(written).toHaveLength(0)
  })

  // The user, 21 Dec 2026: "always use short urls on PROD, assume the switch is on".
  it('LPOST.09: on PROD the post uses the short links and the parts use the stored links; CERT keeps the stored links', async () => {
    const writeText = vi.mocked(navigator.clipboard.writeText)
    const prod = page({}, 'PROD')
    await fireEvent.click(prod.container.querySelector('[data-tm="parts-copy-post"]')!)
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1))
    const lines = String(writeText.mock.calls[0][0]).split('\n')
    expect(lines).toContain('https://weteraniszermierki.pl/reg/?evt=87')
    expect(lines).toContain('https://weteraniszermierki.pl/lst/?evt=87')
    // the parts of the page keep the stored links
    expect(prod.container.querySelector('[data-part="qr-reg"]')!.textContent).toContain('example.org/register.html')
    prod.unmount()
    // an event with the registration of the organizer keeps the link of the organizer
    const own = page({ bool_use_spws_registration: false, url_registration: 'https://organizer.example/zapisy' }, 'PROD')
    await fireEvent.click(own.container.querySelector('[data-tm="parts-copy-post"]')!)
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(2))
    expect(String(writeText.mock.calls[1][0]).split('\n')).toContain('https://organizer.example/zapisy')
    own.unmount()
    const cert = page({}, 'CERT')
    await fireEvent.click(cert.container.querySelector('[data-tm="parts-copy-post"]')!)
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(3))
    expect(String(writeText.mock.calls[2][0])).toContain(`${PAGE}?event=PPW3-2031-2032`)
    expect(String(writeText.mock.calls[2][0])).not.toContain('weteraniszermierki.pl')
  })

  // Merge review of PR 37, finding C2: Safari and iOS refuse a clipboard write that
  // comes after a wait. The write must start in the tap itself, and the picture
  // goes into it as a promise.
  it('LPARTS.18: „Kopiuj obraz” and „Kopiuj obraz QR” start the clipboard write in the tap itself, with the picture as a promise', async () => {
    const drawn = fakeCanvas()
    const { container } = page()
    await waitFor(() => expect(container.querySelector('[data-part="qr-reg"] svg')).not.toBeNull())
    const write = vi.mocked(navigator.clipboard.write)
    // a native click, and no wait before the check
    ;(container.querySelector('[data-part="qr-reg"] [data-tm="parts-qr-copy"]') as HTMLButtonElement).click()
    expect(write).toHaveBeenCalledTimes(1)
    const first = (write.mock.calls[0][0] as unknown as FakeItem[])[0]
    expect(first.items['image/png']).toBeInstanceOf(Promise)
    expect((await first.items['image/png']).type).toBe('image/png')
    ;(container.querySelector('[data-tm="parts-post-qr-copy"]') as HTMLButtonElement).click()
    expect(write).toHaveBeenCalledTimes(2)
    const second = (write.mock.calls[1][0] as unknown as FakeItem[])[0]
    expect(second.items['image/png']).toBeInstanceOf(Promise)
    expect((await second.items['image/png']).type).toBe('image/png')
    expect(drawn.length).toBeGreaterThan(0)
    await waitFor(() => expect(container.querySelector('[data-tm="parts-post-qr-copy"]')!.textContent).toContain('Skopiowano'))
    // a browser that refuses the write gets the error line, not a silent failure
    write.mockRejectedValueOnce(new Error('NotAllowedError'))
    ;(container.querySelector('[data-part="qr-lst"] [data-tm="parts-qr-copy"]') as HTMLButtonElement).click()
    await waitFor(() => expect(container.querySelector('[data-field="parts-error"]')!.textContent).toContain('NotAllowedError'))
    vi.restoreAllMocks()
  })
})
