// EVNAME.01–04, LCONT.01–10 — the content of the invitation letter as ready parts
// (FR-202, FR-203; plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html,
// rev 2, signed 21 Dec 2026). Each event in this file is invented.
import { describe, it, expect } from 'vitest'
import {
  eventFullName,
  mapLink,
  letterLinks,
  scheduleProposal,
  letterParts,
  letterPageLink,
  partsPageLink,
  organizerMessage,
  letterPost,
  postLinks,
  type LetterEvent,
} from '../src/lib/letterContent'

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

const part = (e: LetterEvent, id: string, locale: 'pl' | 'en' = 'pl') => {
  const links = letterLinks(e)
  return letterParts(e, links, locale).find((p) => p.id === id)
}

describe('EVNAME — the full name of an event', () => {
  it('EVNAME.01: a name that differs from the code stays', () => {
    expect(eventFullName('PPW1-2031-2032', 'I Puchar Polski Weteranów w Szermierce', 'pl'))
      .toBe('I Puchar Polski Weteranów w Szermierce')
  })

  it('EVNAME.02: a name equal to the code, or no name, gives „3 Puchar Polski Weteranów”', () => {
    expect(eventFullName('PPW3-2031-2032', 'PPW3-2031-2032', 'pl')).toBe('3 Puchar Polski Weteranów')
    expect(eventFullName('PPW3-2031-2032', '', 'pl')).toBe('3 Puchar Polski Weteranów')
    expect(eventFullName('PPW3-2031-2032', null, 'pl')).toBe('3 Puchar Polski Weteranów')
    expect(eventFullName('PPW3-2031-2032', ' ppw3-2031-2032 ', 'pl')).toBe('3 Puchar Polski Weteranów')
  })

  it('EVNAME.03: an MPW code gives „Mistrzostwa Polski Weteranów”', () => {
    expect(eventFullName('MPW-2031-2032', 'MPW-2031-2032', 'pl')).toBe('Mistrzostwa Polski Weteranów')
    expect(eventFullName('MPW-2031-2032', 'MPW-2031-2032', 'en')).toBe('Polish Veterans Championships')
    expect(eventFullName('PPW3-2031-2032', 'PPW3-2031-2032', 'en')).toBe('Polish Veterans Cup 3')
  })

  it('EVNAME.04: a code that the function does not know gives the code', () => {
    expect(eventFullName('XYZ9-2031-2032', 'XYZ9-2031-2032', 'pl')).toBe('XYZ9-2031-2032')
  })
})

describe('LCONT — the parts of the letter', () => {
  it('LCONT.01: the list has the nine parts of the Parts page, in its sequence', () => {
    const e = ev()
    const links = letterLinks(e)
    expect(letterParts(e, links, 'pl').map((p) => p.id)).toEqual([
      'qr-reg', 'qr-lst', 'qr-map', 'when-where', 'fee', 'entries', 'payment', 'schedule', 'rules',
    ])
  })

  it('LCONT.02: the map link has the address and the city, and no key', () => {
    const link = mapLink('Miastowo', 'ul. Testowa 15')
    expect(link).toBe('https://www.google.com/maps/search/?api=1&query=ul.%20Testowa%2015%2C%20Miastowo')
    expect(mapLink('Miastowo', null)).toBe('https://www.google.com/maps/search/?api=1&query=Miastowo')
    expect(mapLink('Miastowo', 'Hala, ul. Testowa 15, Miastowo')).not.toMatch(/Miastowo.*Miastowo/)
    expect(mapLink(null, null)).toBe('')
  })

  it('LCONT.03: the part „Termin i miejsce” has the two days with their weekdays and the place', () => {
    const p = part(ev(), 'when-where')!
    expect(p.text).toContain('31 stycznia – 1 lutego 2032')
    expect(p.text).toContain('sobota–niedziela')
    expect(p.text).toContain('Miastowo, ul. Testowa 15')
    expect(p.html).toContain('<a href="https://www.google.com/maps/search/')
    const oneMonth = part(ev({ dt_start: '2032-01-24', dt_end: '2032-01-25' }), 'when-where')!
    expect(oneMonth.text).toContain('24–25 stycznia 2032')
  })

  it('LCONT.04: three weapons give three fee lines as a table; one weapon gives one line', () => {
    const three = part(ev(), 'fee')!
    expect(three.text).toBe('Opłata startowa\n1 broń: 250 zł\n2 bronie: 350 zł\n3 bronie: 400 zł')
    expect(three.html.match(/<tr>/g)).toHaveLength(3)
    const one = part(ev({ arr_weapons: ['SABRE'] }), 'fee')!
    expect(one.text).toBe('Opłata startowa\n1 broń: 250 zł')
    const euro = part(ev({ txt_entry_fee_currency: 'EUR', num_entry_fee: 50, num_entry_fee_2w: null, num_entry_fee_3w: null }), 'fee')!
    expect(euro.text).toBe('Opłata startowa\n1 broń: 50 EUR')
    expect(part(ev({ num_entry_fee: null }), 'fee')).toBeUndefined()
  })

  it('LCONT.05: an event with no entry list link has no entry list part', () => {
    const e = ev({ url_entry_list: null })
    const links = letterLinks(e)
    const ids = letterParts(e, links, 'pl').map((p) => p.id)
    expect(ids).not.toContain('qr-lst')
    expect(part(e, 'entries')!.text).not.toContain('Lista zgłoszonych')
  })

  // Plan rev 4, T1 to T3 = A (the user, 21 Dec 2026): "lets separate foil and sabre.
  // make sabre start at 9 AM foil start at 12".
  it('LCONT.06: the schedule proposal: epee on day 1, sabre at 9:00 and foil at 12:00 on day 2; each other event has no time', () => {
    expect(scheduleProposal(ev())).toEqual([
      { date: '2032-01-31', weapons: ['EPEE'] },
      { date: '2032-02-01', weapons: ['SABRE'], time: '9:00' },
      { date: '2032-02-01', weapons: ['FOIL'], time: '12:00' },
    ])
    expect(scheduleProposal(ev({ dt_end: '2032-01-31' }))).toEqual([
      { date: '2032-01-31', weapons: ['EPEE', 'FOIL', 'SABRE'] },
    ])
    expect(scheduleProposal(ev({ arr_weapons: ['SABRE'], dt_end: null }))).toEqual([
      { date: '2032-01-31', weapons: ['SABRE'] },
    ])
    expect(scheduleProposal(ev({ arr_weapons: ['FOIL', 'SABRE'] }))).toEqual([
      { date: '2032-01-31', weapons: ['FOIL'] },
      { date: '2032-02-01', weapons: ['SABRE'] },
    ])
    // An event with no weapons has all weapons.
    expect(scheduleProposal(ev({ arr_weapons: [] }))[0].weapons).toEqual(['EPEE'])
  })

  it('LCONT.13: the schedule part has one row for each weapon, with 9:00 for sabre, 12:00 for foil and „[godz.]” for epee', () => {
    const p = part(ev(), 'schedule')!
    expect(p.text.split('\n').slice(1)).toEqual([
      'sobota 31.01: szpada, [godz.]',
      'niedziela 1.02: szabla, 9:00',
      'niedziela 1.02: floret, 12:00',
    ])
    expect(p.text).not.toContain('floret, szabla')
    expect(p.html).toContain('<td>9:00</td><td><strong>szabla</strong></td>')
    expect(p.html).toContain('<td>12:00</td><td><strong>floret</strong></td>')
    expect(p.html).toContain('<td>[godz.]</td><td><strong>szpada</strong></td>')
    const en = part(ev(), 'schedule', 'en')!
    expect(en.text).toContain('sabre, 9:00')
    expect(en.text).toContain('foil, 12:00')
    // one day: one row with no time
    expect(part(ev({ dt_end: '2032-01-31' }), 'schedule')!.text).not.toMatch(/9:00|12:00/)
  })

  // The user, 21 Dec 2026: "use LONG urls in the Word file and Parts page. In case
  // weteraniszermieki.pl is down, we would count on github high availability
  // reputation". And for the post: "always use short urls on PROD, assume the switch is on".
  it('LCONT.07: the links of the letter are the stored links in each environment; the links of the post are short on PROD', () => {
    const e = ev()
    const long = letterLinks(e)
    expect(long.registration).toBe(e.url_registration)
    expect(long.entryList).toBe(e.url_entry_list)
    expect(JSON.stringify(long)).not.toContain('weteraniszermierki.pl')
    const post = postLinks(e, 'PROD')
    expect(post.registration).toBe('https://weteraniszermierki.pl/reg/?evt=87')
    expect(post.entryList).toBe('https://weteraniszermierki.pl/lst/?evt=87')
    expect(post.map).toBe(long.map)
    // a short link holds the PROD event ID: CERT keeps the stored links
    expect(postLinks(e, 'CERT')).toEqual(long)
    // no entry list link gives no short entry list link
    expect(postLinks(ev({ url_entry_list: null }), 'PROD').entryList).toBe('')
  })

  it('LCONT.08: an event without our registration keeps the link of the organizer, also on PROD', () => {
    const e = ev({ bool_use_spws_registration: false, url_registration: 'https://organizer.example/zapisy', url_entry_list: null })
    const links = postLinks(e, 'PROD')
    expect(links.registration).toBe('https://organizer.example/zapisy')
    expect(links.entryList).toBe('')
  })

  it('LCONT.09: the entries part has the last day and the line about the QR code; the payment part needs data', () => {
    const p = part(ev(), 'entries')!
    expect(p.text).toContain('do 25 stycznia 2032')
    expect(p.text).toContain('Aktualny termin: zawsze pod kodem QR')
    expect(part(ev(), 'payment')!.text).toContain('Klub Testowy')
    expect(part(ev(), 'payment')!.text).toContain('Tytuł przelewu: imię, nazwisko, broń, kategoria wiekowa')
    expect(part(ev({ txt_payee: null, txt_iban: null }), 'payment')).toBeUndefined()
    expect(part(ev({ dt_registration_deadline: null }), 'entries')!.text).not.toContain('do ')
  })

  it('LCONT.10: each text part escapes its values, and has an English form', () => {
    const p = part(ev({ txt_location: 'A<b>&"' }), 'when-where')!
    expect(p.html).toContain('A&lt;b&gt;&amp;&quot;')
    expect(part(ev(), 'fee', 'en')!.text).toBe('Entry fee\n1 weapon: 250 PLN\n2 weapons: 350 PLN\n3 weapons: 400 PLN')
    expect(part(ev(), 'rules')!.text).toContain('45 minut')
    expect(part(ev(), 'rules')!.text).toContain('2031/2032')
  })

  it('LCONT.11: the page links and the message for the organizer', () => {
    expect(letterPageLink(PAGE, 'PPW3-2031-2032')).toBe(`${PAGE}?event=PPW3-2031-2032&view=letter`)
    // LCONT.11–12 (rev 3, E4 B): the link of the Parts page holds the letter key.
    const KEY = '11111111-2222-4333-8444-555555555555'
    expect(partsPageLink(PAGE, 'PPW3-2031-2032', KEY)).toBe(`${PAGE}?event=PPW3-2031-2032&view=parts&k=${KEY}`)
    const msg = organizerMessage(ev(), partsPageLink(PAGE, 'PPW3-2031-2032', KEY), 'pl')
    expect(msg).toContain(`view=parts&k=${KEY}`)
    expect(msg).toContain('3 Puchar Polski Weteranów')
    expect(msg).toContain(`${PAGE}?event=PPW3-2031-2032&view=parts`)
    expect(msg).not.toContain('PPW3-2031-2032 ')
  })
})

// LPOST.01–04 — the ready post for Facebook (FR-206; plan rev 4, F1 to F3 = A).
describe('LPOST — the ready post for Facebook', () => {
  const post = (e: LetterEvent, locale: 'pl' | 'en' = 'pl', env: 'CERT' | 'PROD' = 'CERT') =>
    letterPost(e, postLinks(e, env), locale)

  it('LPOST.01: the post has the name, the weapons, the dates, the place, the fee, the last day and the two links, in this sequence', () => {
    expect(post(ev()).split('\n')).toEqual([
      '⚔️ 3 Puchar Polski Weteranów',
      'szpada · floret · szabla',
      '',
      '📅 31 stycznia – 1 lutego 2032 (sobota–niedziela)',
      '📍 Miastowo, ul. Testowa 15',
      '💶 1 broń: 250 zł · 2 bronie: 350 zł · 3 bronie: 400 zł',
      '',
      // each link stands on its own line (the user, 21 Dec 2026)
      '✍️ Zgłoszenia do 25 stycznia:',
      `${PAGE}?event=PPW3-2031-2032`,
      '📋 Lista zgłoszonych:',
      `${PAGE}?event=PPW3-2031-2032&view=list`,
      '',
      'Aktualny termin zgłoszeń: zawsze pod linkiem.',
    ])
  })

  it('LPOST.02: the post is plain text with no account number, no rules and no schedule', () => {
    const text = post(ev())
    expect(text).not.toMatch(/<[a-z/]/i)
    expect(text).not.toContain('PL00 0000')
    expect(text).not.toContain('Klub Testowy')
    expect(text).not.toContain('45 minut')
    expect(text).not.toContain('[godz.]')
    expect(text).not.toContain('9:00')
    // the post gives the full name, not the code as a line of its own
    expect(text.split('\n')).not.toContain('PPW3-2031-2032')
  })

  it('LPOST.03: a fact with no data has no line', () => {
    const text = post(ev({ num_entry_fee: null, url_entry_list: null, txt_location: null, txt_venue_address: null, dt_registration_deadline: null }))
    expect(text).not.toContain('💶')
    expect(text).not.toContain('📋')
    expect(text).not.toContain('📍')
    expect(text).toContain(`✍️ Zgłoszenia:\n${PAGE}?event=PPW3-2031-2032`)
    expect(text).not.toMatch(/\n\n\n/)
    const none = post(ev({ url_registration: null, url_entry_list: null, bool_use_spws_registration: false }))
    expect(none).not.toContain('✍️')
    expect(none).not.toContain('Aktualny termin')
    expect(none.endsWith('\n')).toBe(false)
  })

  it('LPOST.04: PROD gives the short links, CERT the stored links; the post has an English form', () => {
    const short = post(ev(), 'pl', 'PROD')
    expect(short.split('\n')).toContain('https://weteraniszermierki.pl/reg/?evt=87')
    expect(short.split('\n')).toContain('https://weteraniszermierki.pl/lst/?evt=87')
    expect(post(ev(), 'pl', 'CERT')).toContain(`${PAGE}?event=PPW3-2031-2032`)
    const en = post(ev(), 'en')
    expect(en).toContain('épée · foil · sabre')
    expect(en).toContain('Entries until 25 January')
    expect(en).toContain('Entry list:')
  })
})
