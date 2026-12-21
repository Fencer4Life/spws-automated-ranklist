// EventCard.svelte — the single full-detail card the barrel drives.
// ADR-084 §8 field contract. Test IDs EC.1–EC.26.
//
// The contract is "optional rows render only when present", so the absences are
// asserted as deliberately as the presences: a card for an event with no fee
// must render NO fee line, not an empty one.

import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import type { CalendarEvent, EventStatus } from '../src/lib/types'
import EventCard from '../src/components/EventCard.svelte'
import { t } from '../src/lib/locale.svelte'

const TODAY = '2026-08-09'

let nextId = 1

function ev(partial: Partial<CalendarEvent> & { txt_code: string }): CalendarEvent {
  return {
    id_event: nextId++,
    txt_name: 'European Veterans Circuit',
    id_season: 1,
    txt_season_code: 'SPWS-2026-2027',
    id_organizer: null,
    txt_organizer_name: null,
    txt_location: null,
    txt_country: null,
    txt_venue_address: null,
    url_invitation: null,
    num_entry_fee: null,
    txt_entry_fee_currency: null,
    dt_start: '2026-09-19',
    dt_end: null,
    arr_weapons: [],
    url_event: null,
    enum_status: 'PLANNED' as EventStatus,
    num_tournaments: 1,
    bool_has_international: false,
    url_registration: null,
    dt_registration_deadline: null,
    url_event_2: null,
    url_event_3: null,
    url_event_4: null,
    url_event_5: null,
    ...partial,
  }
}

function card(partial: Partial<CalendarEvent> & { txt_code: string }, props = {}) {
  const { container } = render(EventCard, {
    props: { event: ev(partial), today: TODAY, ...props },
  })
  return container
}

describe('EventCard — identity', () => {
  // EC.1 — the full code, not the prefix the old list showed.
  it('EC.1: renders the short event code and the name', () => {
    // The header carries the code in FULL — weapon suffix and season both.
    const c = card({ txt_code: 'PEW1f-2026-2027', txt_name: 'Budapest Open' })
    expect(c.querySelector('.ccd')!.textContent).toBe('PEW1f-2026-2027')
    expect(c.querySelector('.ccd')!.getAttribute('title')).toBe('PEW1f-2026-2027')
    expect(c.querySelector('.cnm')!.textContent).toBe('Budapest Open')
  })

  // EC.2 — a single-day event shows one date, spelled out.
  it('EC.2: renders a single date in full', () => {
    const c = card({ txt_code: 'A', dt_start: '2026-09-19' })
    expect(c.querySelector('.cdt')!.textContent!.trim()).toBe('sob 19 września 2026')
  })

  // EC.3 — most competitions run a weekend, and "10–11 stycznia" answers a
  // question "10 stycznia" leaves open: whether to book two nights.
  it('EC.3: renders a same-month range', () => {
    const c = card({ txt_code: 'A', dt_start: '2027-01-10', dt_end: '2027-01-11' })
    expect(c.querySelector('.cdt')!.textContent!.trim()).toBe('niedz 10 – pon 11 stycznia 2027')
  })

  it('EC.4: renders a range that crosses a month', () => {
    const c = card({ txt_code: 'A', dt_start: '2027-01-30', dt_end: '2027-02-02' })
    expect(c.querySelector('.cdt')!.textContent!.trim()).toBe('sob 30 stycznia – wt 2 lutego 2027')
  })

  // EC.5 — dt_end equal to dt_start is a single day, not a range.
  it('EC.5: collapses an equal start and end to one date', () => {
    const c = card({ txt_code: 'A', dt_start: '2026-09-19', dt_end: '2026-09-19' })
    expect(c.querySelector('.cdt')!.textContent!.trim()).toBe('sob 19 września 2026')
  })

  // EC.6 — the type chip colours by bucket, mpw sharing ppw's palette.
  it('EC.6: classes the code chip by panel type', () => {
    expect(card({ txt_code: 'PEW1e-2026-2027' }).querySelector('.ccd')!.classList).toContain('pew')
    expect(card({ txt_code: 'MPW-2026-2027' }).querySelector('.ccd')!.classList).toContain('mpw')
    expect(card({ txt_code: 'MSW-2026' }).querySelector('.ccd')!.classList).toContain('int')
  })
})

describe('EventCard — location, flag and clipboard', () => {
  // EC.7 — if txt_location holds anything it appears. Classification picks the
  // line, never visibility.
  it('EC.7: shows a city with its flag', () => {
    const c = card({ txt_code: 'A', txt_location: 'Pabianice', txt_country: 'Polska' })
    expect(c.querySelector('.cct')!.textContent).toBe('Pabianice')
    expect(c.querySelector('.flag')!.getAttribute('aria-label')).toBe('Polska')
  })

  // EC.8 — the scraper wrote venue strings into the city column; those route to
  // the address line rather than being dropped.
  it('EC.8: routes a venue-shaped location to the address line', () => {
    const c = card({
      txt_code: 'A',
      txt_location: 'Sporthalle der Städtischen Berufsschule',
    })
    expect(c.querySelector('.cct')).toBeNull()
    expect(c.querySelector('.addrt')!.textContent).toContain('Sporthalle')
  })

  // EC.9 — "Venue - City" splits, with the city taking the flag line.
  it('EC.9: splits a "Venue - City" string across both lines', () => {
    const c = card({ txt_code: 'A', txt_location: 'Savoy Terrace - Buda' })
    expect(c.querySelector('.cct')!.textContent).toBe('Buda')
    expect(c.querySelector('.addrt')!.textContent).toBe('Savoy Terrace')
  })

  // EC.10 — no location at all means no line and no copy button.
  it('EC.10: omits both lines when there is no location', () => {
    const c = card({ txt_code: 'A' })
    expect(c.querySelector('.clo')).toBeNull()
    expect(c.querySelector('.addr')).toBeNull()
    expect(c.querySelector('.cpy')).toBeNull()
  })

  // EC.11 — an unrecognised country still shows the place, without a flag.
  it('EC.11: shows the city without a flag for an unmapped country', () => {
    const c = card({ txt_code: 'A', txt_location: 'Ruritania City', txt_country: 'Ruritania' })
    expect(c.querySelector('.cct')!.textContent).toBe('Ruritania City')
    expect(c.querySelector('.flag')).toBeNull()
  })

  // EC.12 — the clipboard carries venue, city AND country, because a pasted
  // string cannot see the flag the card shows.
  it('EC.12: copies the full composed address', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.assign(navigator, { clipboard: { writeText } })
    const c = card({
      txt_code: 'A',
      txt_location: 'Nevers',
      txt_country: 'France',
      txt_venue_address: 'Complexe Sportif des Vauzelles',
    })
    await fireEvent.click(c.querySelector('.cpy')!)
    expect(writeText).toHaveBeenCalledWith('Complexe Sportif des Vauzelles, Nevers, Francja')
  })

  // EC.13 — with no venue the button rides the city line instead, so the
  // affordance follows whatever location the card has.
  it('EC.13: attaches the copy button to the city line when there is no venue', () => {
    const c = card({ txt_code: 'A', txt_location: 'Pabianice', txt_country: 'Polska' })
    expect(c.querySelector('.clo .cpy')).not.toBeNull()
    expect(c.querySelector('.addr')).toBeNull()
  })

  // EC.14 — an icon-only button is unlabelled to a screen reader without this.
  it('EC.14: gives the icon-only copy button an accessible name', () => {
    const c = card({ txt_code: 'A', txt_location: 'Pabianice' })
    expect(c.querySelector('.cpy')!.getAttribute('aria-label')).toBe('Kopiuj adres')
  })
})

describe('EventCard — fees', () => {
  // EC.15 — the tiers are independent, not a set: an event may fill the base
  // fee and _3w while leaving _2w null.
  it('EC.15: renders one line per non-null fee field', () => {
    const c = card({
      txt_code: 'PEW1efs-2026-2027',
      num_entry_fee: 45,
      num_entry_fee_3w: 90,
      txt_entry_fee_currency: 'EUR',
    })
    const rows = [...c.querySelectorAll('.fct.fee')]
    expect(rows).toHaveLength(2)
    expect(rows[0]!.textContent).toContain('45 EUR')
    expect(rows[1]!.textContent).toContain('90 EUR')
  })

  // EC.16 — no fee data means no fee row, not an empty one.
  it('EC.16: renders no fee row when there is no fee', () => {
    expect(card({ txt_code: 'A' }).querySelectorAll('.fct.fee')).toHaveLength(0)
  })

  // EC.17 — a tier can only exist where the tier does. A sabre-only event has
  // no two-weapon price, so a populated field there is a data error.
  it('EC.17: suppresses a tier the event has too few weapons for', () => {
    const c = card({
      txt_code: 'PEW12s-2026-2027',
      num_entry_fee: 40,
      num_entry_fee_2w: 70,
      num_entry_fee_3w: 90,
    })
    const rows = [...c.querySelectorAll('.fct.fee')]
    expect(rows).toHaveLength(1)
    expect(rows[0]!.textContent).toContain('40')
  })

  it('EC.18: allows a two-weapon tier on a two-weapon event but not a three', () => {
    const c = card({
      txt_code: 'PEW3ef-2026-2027',
      num_entry_fee_2w: 70,
      num_entry_fee_3w: 90,
    })
    const rows = [...c.querySelectorAll('.fct.fee')]
    expect(rows).toHaveLength(1)
    expect(rows[0]!.textContent).toContain('70')
  })

  // EC.19 — currency is stored, not assumed, with PLN as the fallback.
  it('EC.19: falls back to PLN when no currency is stored', () => {
    const c = card({ txt_code: 'PPW1-2026-2027', num_entry_fee: 120 })
    expect(c.querySelector('.fct.fee')!.textContent).toContain('120 PLN')
  })
})

describe('EventCard — registration block', () => {
  // EC.20 — the deadline renders dd/mm/yyyy.
  it('EC.20: renders the deadline as dd/mm/yyyy', () => {
    const c = card({
      txt_code: 'A',
      dt_start: '2026-09-19',
      dt_registration_deadline: '2026-09-06',
    })
    expect(c.querySelector('.registration-deadline')!.textContent!.trim()).toBe('06/09/2026')
  })

  // EC.21 — ADR-030's urgency, unchanged.
  it('EC.21: flags a deadline under seven days away', () => {
    const c = card({
      txt_code: 'A',
      dt_start: '2026-08-20',
      dt_registration_deadline: '2026-08-12',
    })
    expect(c.querySelector('.fct.deadline')!.classList).toContain('reg-urgent')
  })

  // EC.22 — THE RULE CHANGE (ADR-084 §9): the entry list outlives the
  // registration cutoff while the event is still ahead.
  it('EC.22: shows the entry list after the deadline but hides registration', () => {
    const c = card({
      txt_code: 'A',
      dt_start: '2026-09-19',
      dt_registration_deadline: '2026-08-01',
      url_registration: 'https://reg.test',
      url_entry_list: 'https://list.test',
    })
    expect(c.querySelector('.registration-link')).toBeNull()
    expect(c.querySelector('.entry-list-link')).not.toBeNull()
  })

  it('EC.23: hides the entry list on a cancelled event', () => {
    const c = card({
      txt_code: 'A',
      dt_start: '2026-09-19',
      enum_status: 'CANCELLED',
      url_entry_list: 'https://list.test',
    })
    expect(c.querySelector('.entry-list-link')).toBeNull()
    expect(c.querySelector('.cancelled-note')).not.toBeNull()
  })

  // PASTEL.10 — FR-195: the administrator's card keeps the entry list pill
  // after the start day and on a cancelled event; a visitor's card does not.
  it('PASTEL.10: shows the entry list pill to an administrator for a completed event', () => {
    const done = { txt_code: 'A', dt_start: '2026-08-01', enum_status: 'COMPLETED' as EventStatus, url_entry_list: 'https://list.test' }
    expect(card(done, { isAdmin: true }).querySelector('.entry-list-link')).not.toBeNull()
    expect(card(done).querySelector('.entry-list-link')).toBeNull()
    const cancelled = { txt_code: 'B', dt_start: '2026-09-19', enum_status: 'CANCELLED' as EventStatus, url_entry_list: 'https://list.test' }
    expect(card(cancelled, { isAdmin: true }).querySelector('.entry-list-link')).not.toBeNull()
  })

  // EC.24 — ADR-079 §7: an SPWS-registration event opens the modal instead of
  // navigating; an external URL navigates normally.
  it('EC.24: opens the modal for SPWS registration instead of navigating', async () => {
    const onopenregistration = vi.fn()
    const { container } = render(EventCard, {
      props: {
        event: ev({
          txt_code: 'A',
          dt_start: '2026-09-19',
          url_registration: 'https://reg.test',
          bool_use_spws_registration: true,
        }),
        today: TODAY,
        onopenregistration,
      },
    })
    await fireEvent.click(container.querySelector('.registration-link')!)
    expect(onopenregistration).toHaveBeenCalledOnce()
  })
})

describe('EventCard — links and weapons', () => {
  // EC.25 — ADR-040: results are labelled by DAY, never by weapon, and a
  // single URL is just "Wyniki".
  it('EC.25: labels result links by day, and a lone URL plainly', () => {
    const single = card({
      txt_code: 'A',
      enum_status: 'COMPLETED',
      dt_end: '2026-01-11',
      url_event: 'https://r1.test',
    })
    expect([...single.querySelectorAll('.results-link')].map((a) => a.textContent!.trim())).toEqual([
      'Wyniki →',
    ])

    const many = card({
      txt_code: 'A',
      enum_status: 'COMPLETED',
      dt_end: '2026-01-11',
      url_event: 'https://r1.test',
      url_event_2: 'https://r2.test',
    })
    expect([...many.querySelectorAll('.results-link')].map((a) => a.textContent!.trim())).toEqual([
      'Dzień 1 →',
      'Dzień 2 →',
    ])
  })

  // EC.65 — ADR-108 §7: a domestic event stays IN_PROGRESS until its end date
  // has passed, with its results already published, so the link shows then too.
  // An event without results (PLANNED) shows none.
  it('EC.65: shows results links for an IN_PROGRESS event, not for a PLANNED one', () => {
    const running = card({
      txt_code: 'PPW1-2026-2027',
      enum_status: 'IN_PROGRESS',
      dt_end: '2026-09-27',
      url_event: 'https://r1.test',
    })
    expect([...running.querySelectorAll('.results-link')].map((a) => a.getAttribute('href'))).toEqual([
      'https://r1.test',
    ])

    const planned = card({
      txt_code: 'PPW2-2026-2027',
      enum_status: 'PLANNED',
      dt_end: '2026-10-25',
      url_event: 'https://r2.test',
    })
    expect(planned.querySelectorAll('.results-link')).toHaveLength(0)
  })

  // EC.26 — weapons close the card as small pills, read from the code suffix.
  it('EC.26: renders weapon pills from arr_weapons, not the code suffix', () => {
    // Was "from the code suffix". The suffix differentiates EVF events; it is
    // not the weapon source, and 28 of 97 events carry none — every PPW, MPW,
    // GP, IMEW, IMSW, MSW, DMEW and VFC — so their pills never rendered.
    const c = card({ txt_code: 'PEW3ef-2026-2027', arr_weapons: ['EPEE', 'FOIL'] })
    expect([...c.querySelectorAll('.wp')].map((p) => p.textContent)).toEqual(['Szpada', 'Floret'])
    // A suffix-less code with weapons on the row now DOES render pills.
    expect(
      card({ txt_code: 'PPW1-2026-2027', arr_weapons: ['EPEE'] }).querySelectorAll('.wp'),
    ).toHaveLength(1)
    // Nothing established stays blank — never a guess.
    expect(card({ txt_code: 'PPW1-2026-2027', arr_weapons: [] }).querySelectorAll('.wp')).toHaveLength(0)
  })

  // EC.27 — the two status chips: lifecycle state and owning registry.
  it('EC.27: renders the status chip; the registry is now a logo', () => {
    const c = card({ txt_code: 'PEW1e-2026-2027', enum_status: 'COMPLETED', dt_end: '2026-01-11' })
    const chips = [...c.querySelectorAll('.chp')].map((x) => x.textContent!.trim())
    expect(chips).toEqual(['Zakończone'])
    expect(c.querySelector('.orglogo')!.getAttribute('alt')).toBe('EVF')
  })

  it('EC.28: marks the next upcoming event on its chip', () => {
    const c = card({ txt_code: 'PPW1-2026-2027' }, { isNextUpcoming: true })
    expect(c.querySelector('.chp.next')!.textContent!.trim()).toBe('Najbliższe')
  })

  // EC.29 / EC.30 — the organiser's announcement. Carried over from the
  // timeline's two invitation-link tests during the ADR-084 triage: the card
  // rendered `url_invitation` from the start, but nothing asserted it, so the
  // coverage would have been lost silently when the timeline was deleted.
  it('EC.29: renders the invitation link when url_invitation is set', () => {
    const c = card({ txt_code: 'PPW1-2026-2027', url_invitation: 'https://host/komunikat.pdf' })
    const link = c.querySelector('.invitation-link') as HTMLAnchorElement
    expect(link).not.toBeNull()
    expect(link.getAttribute('href')).toBe('https://host/komunikat.pdf')
    expect(link.textContent!.trim()).toBe('Komunikat organizatora →')
  })

  it('EC.30: renders no invitation link when url_invitation is null', () => {
    const c = card({ txt_code: 'PPW1-2026-2027', url_invitation: null })
    expect(c.querySelector('.invitation-link')).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Redesign, locked 2026-08-29. The card's CONTENT and ordering are unchanged —
// all ten blocks stay — so what these pin is the surface and the two chips.
// ---------------------------------------------------------------------------

describe('EventCard — redesign', () => {
  it('EC.40: names the country in full, localised, beside the place', () => {
    // txt_country is free text in mixed languages ("GRUZJA", "Węgry"), so the
    // label comes from the ISO code via the country_XX keys, not from the raw
    // column. That is what makes it consistent.
    const c = card({ txt_code: 'PPW1-2026-2027', txt_location: 'Opole', txt_country: 'Polska' })
    expect(c.querySelector('.ctry')!.textContent).toBe(t('country_PL'))
  })

  it('EC.41: falls back to the raw country when the code is unrecognised', () => {
    const c = card({ txt_code: 'PPW1-2026-2027', txt_location: 'X', txt_country: 'Ruritania' })
    expect(c.querySelector('.ctry')!.textContent).toBe('Ruritania')
  })

  it('EC.42: the registry chip carries the organizer, on its own class', () => {
    // Status is filled and registry outlined so the two never blur together —
    // an SPWS event that is "planned" would otherwise render two adjacent
    // chips in the same green.
    // The registry chip became the organizer's own mark, so the separation the
    // original test protected is now carried by form (image vs chip) rather
    // than by fill-vs-outline. The status chip is the only chip left.
    const spws = card({ txt_code: 'PPW1-2026-2027' })
    expect(spws.querySelector('.chp.reg-SPWS')).toBeNull()
    expect(spws.querySelector('.orglogo')!.getAttribute('alt')).toBe('SPWS')

    const evf = card({ txt_code: 'PEW1efs-2026-2027' })
    expect(evf.querySelector('.orglogo')!.getAttribute('alt')).toBe('EVF')
    expect(evf.querySelectorAll('.chp')).toHaveLength(1)
  })

  it('EC.43: the top edge is typed, so the card reads as extruded from its tile', () => {
    expect(card({ txt_code: 'PPW1-2026-2027' }).querySelector('.card')!.classList.contains('ppw')).toBe(true)
    expect(card({ txt_code: 'PEW1efs-2026-2027' }).querySelector('.card')!.classList.contains('pew')).toBe(true)
  })

  it('EC.44: a cancelled event keeps the cancelled class for the struck title', () => {
    const c = card({
      txt_code: 'PEW0efs-2026-2027',
      enum_status: 'CANCELLED' as EventStatus,
    })
    expect(c.querySelector('.card')!.classList.contains('cancelled')).toBe(true)
    // The chip is the loud signal and must NOT be dimmed with the content;
    // that is a CSS rule, so what is asserted here is that it is present and
    // carries its own class rather than sharing the content's.
    expect(c.querySelector('.chp.status-cancelled')).not.toBeNull()
  })
})

describe('EventCard — the date leads', () => {
  // EC.45 — the date was the smallest text on the card at 11px muted, quieter
  // than the fee keys, despite ADR-084 §8 ordering the card by what a fencer
  // acts on and putting identity first. It is the first thing anyone checks.
  it('EC.45: renders the date range prominently in the header', () => {
    const c = card({
      txt_code: 'PPW1-2026-2027',
      dt_start: '2026-09-26',
      dt_end: '2026-09-27',
    })
    const dt = c.querySelector('.cdt')!
    expect(dt.textContent).toContain('26')
    expect(dt.textContent).toContain('27')
    // The date now owns a full-width row of its own instead of sharing the
    // header with the code — that is what buys room for the logo and pills.
    expect(c.querySelector('.chd .cdt')).toBeNull()
    expect(c.querySelector('.ccd')!.textContent).toBe('PPW1-2026-2027')
  })

  it('EC.59: the header shows the code in full — suffix AND season', () => {
    // Regression guard. Two passes trimmed this for row width: panelLabel()
    // (built for the 48px tile, strips [efs] and renames PEW to EVF) and then
    // the bare prefix. Both discarded real information — the suffix is the
    // authoritative weapon record, and the season is what tells PPW1 apart
    // across years on a calendar showing every season at once. Width is the
    // logo's problem to absorb, not the code's.
    for (const full of [
      'PPS1s-2026-2027',
      'MPSefs-2026-2027',
      'PEW11efs-2026-2027',
      'PEW10e-2026-2027',
      'MSW-2026-2027',
    ]) {
      const c = card({ txt_code: full })
      expect(c.querySelector('.ccd')!.textContent, full).toBe(full)
    }
  })

  it('EC.46: a single-day event shows one date, not a range', () => {
    const c = card({ txt_code: 'PPW1-2026-2027', dt_start: '2026-09-26', dt_end: '2026-09-26' })
    const text = c.querySelector('.cdt')!.textContent!
    expect(text).toContain('26')
    expect(text).not.toMatch(/[–-]\s*\d/)
  })
})

describe('EventCard — weekdays on the date', () => {
  const dateOf = (partial: Parameters<typeof card>[0]) =>
    card(partial).querySelector('.cdt')!.textContent!

  it('EC.47: a weekend event names both days beside their own numbers', () => {
    // 26-27 September 2026 is a Saturday and a Sunday.
    const text = dateOf({ txt_code: 'PPW1-2026-2027', dt_start: '2026-09-26', dt_end: '2026-09-27' })
    expect(text).toBe(`${t('cal_dow_short_6')} 26 – ${t('cal_dow_short_7')} 27 ${t('cal_month_9')} 2026`)
  })

  it('EC.48: a single-day event names one weekday', () => {
    // 14 May 2026 is a Thursday.
    const text = dateOf({ txt_code: 'DMEW-2025-2026', dt_start: '2026-05-14', dt_end: '2026-05-14' })
    expect(text).toBe(`${t('cal_dow_short_4')} 14 ${t('cal_month_5')} 2026`)
  })

  // The case a stacked, column-aligned layout could not express: five days
  // behind two numbers. Inline names the endpoints and stays correct.
  it('EC.49: a five-day championship names its endpoints, not a weekend', () => {
    // MSW Tbilisi, 9-13 October 2026: Friday to Tuesday.
    const text = dateOf({ txt_code: 'MSW-2026-2027', dt_start: '2026-10-09', dt_end: '2026-10-13' })
    expect(text).toBe(`${t('cal_dow_short_5')} 9 – ${t('cal_dow_short_2')} 13 ${t('cal_month_10')} 2026`)
  })

  it('EC.50: a range crossing a month keeps each weekday with its own month', () => {
    // 31 October - 1 November 2026, Saturday to Sunday.
    const text = dateOf({ txt_code: 'PEW2es-2026-2027', dt_start: '2026-10-31', dt_end: '2026-11-01' })
    expect(text).toBe(
      `${t('cal_dow_short_6')} 31 ${t('cal_month_10')} – ${t('cal_dow_short_7')} 1 ${t('cal_month_11')} 2026`,
    )
  })

  it('EC.51: Sunday maps to 7, not 0', () => {
    // getUTCDay() is 0-based on Sunday; the locale keys are Monday-first.
    expect(dateOf({ txt_code: 'X-2026-2027', dt_start: '2026-09-27', dt_end: '2026-09-27' }))
      .toContain(t('cal_dow_short_7'))
  })
})

// ---------------------------------------------------------------------------
// Weapons from the event table, and the new top row (EC.52–EC.58)
// ---------------------------------------------------------------------------
//
// The card used to derive weapons from the trailing [efs] of the event code.
// That suffix exists to differentiate EVF events, not to be the UI's weapon
// source, and 28 of 97 events carry no suffix at all — every PPW, MPW, GP,
// IMEW, IMSW, MSW, DMEW and VFC — so their pills never rendered. The weapons
// now come from tbl_event.arr_weapons.

describe('EventCard — weapons from arr_weapons', () => {
  // EC.52 — the bug this fixes, stated directly: a suffix-less code with real
  // weapons on the row must render pills.
  it('EC.52: renders pills for a suffix-less code', () => {
    const { container } = render(EventCard, {
      props: {
        event: ev({ txt_code: 'PPW1-2026-2027', arr_weapons: ['EPEE', 'FOIL', 'SABRE'] }),
        today: TODAY,
      },
    })
    const pills = [...container.querySelectorAll('.wp')].map((n) => n.textContent?.trim())
    expect(pills).toEqual([t('epee'), t('foil'), t('sabre')])
  })

  // EC.53 — and it is the FIELD that decides, not the code. An epee-only event
  // whose code says nothing must still show one pill.
  it('EC.53: the field decides, not the code suffix', () => {
    const { container } = render(EventCard, {
      props: { event: ev({ txt_code: 'MPW-2026-2027', arr_weapons: ['EPEE'] }), today: TODAY },
    })
    const pills = [...container.querySelectorAll('.wp')].map((n) => n.textContent?.trim())
    expect(pills).toEqual([t('epee')])
  })

  // EC.54 — no weapons established yet is blank, never a guess. arr_weapons is
  // nullable now that its misleading all-three default is gone.
  it('EC.54: no weapons renders no pills', () => {
    const { container } = render(EventCard, {
      props: { event: ev({ txt_code: 'PPW1-2026-2027', arr_weapons: [] }), today: TODAY },
    })
    expect(container.querySelectorAll('.wp')).toHaveLength(0)
  })

  // EC.55 — the pills moved into the header, out of the card's foot.
  it('EC.55: pills render inside the top row', () => {
    const { container } = render(EventCard, {
      props: { event: ev({ txt_code: 'PPS1s-2026-2027', arr_weapons: ['SABRE'] }), today: TODAY },
    })
    expect(container.querySelector('.chd .wp')).not.toBeNull()
  })
})

describe('EventCard — organizer logo and the header', () => {
  // EC.56 — the registry abbreviation chip is replaced by the organizer's mark.
  // The abbreviation survives as alt text, which is now its only appearance.
  it('EC.56: shows the organizer logo, not the abbreviation chip', () => {
    const { container } = render(EventCard, {
      props: { event: ev({ txt_code: 'PPW1-2026-2027' }), today: TODAY },
    })
    expect(container.querySelector('.chp.reg-SPWS')).toBeNull()
    const logo = container.querySelector('.orglogo') as HTMLImageElement | null
    expect(logo).not.toBeNull()
    expect(logo!.getAttribute('alt')).toBe('SPWS')
  })

  // EC.57 — all four registries resolve to their own asset. FIE covers the
  // MEW/MSW/PSW/IMEW/IMSW family and was the one missing from the first pass.
  it('EC.57: every registry has a logo', () => {
    for (const [code, registry] of [
      ['PPW1-2026-2027', 'SPWS'],
      ['PEW10e-2026-2027', 'EVF'],
      ['MSW-2026-2027', 'FIE'],
      ['PPS1s-2026-2027', 'PZSz'],
    ] as const) {
      const { container } = render(EventCard, {
        props: { event: ev({ txt_code: code }), today: TODAY },
      })
      const logo = container.querySelector('.orglogo') as HTMLImageElement | null
      expect(logo, code).not.toBeNull()
      expect(logo!.getAttribute('alt')).toBe(registry)
      expect(logo!.getAttribute('src')).toContain(registry)
    }
  })

  // EC.58 — the date owns its own row now, so the header holds logo, pills and
  // the SHORT code. The full code is 106px against a 336px content width and
  // would overflow the row beside a 123px wordmark and three pills.
  it('EC.58: the header carries the full code, the date has its own row', () => {
    const { container } = render(EventCard, {
      props: {
        event: ev({ txt_code: 'PPW1-2026-2027', arr_weapons: ['EPEE', 'FOIL', 'SABRE'] }),
        today: TODAY,
      },
    })
    expect(container.querySelector('.chd .ccd')!.textContent!.trim()).toBe('PPW1-2026-2027')
    expect(container.querySelector('.chd .cdt')).toBeNull()
    expect(container.querySelector('.cdt')).not.toBeNull()
  })
})

// ---------------------------------------------------------------------------
// The organizer is a fact on the row, not a guess from the code (EC.60–EC.64)
// ---------------------------------------------------------------------------
//
// The logo was chosen by `registryOf(panelType(txt_code))`, a prefix heuristic:
// PEW→EVF, IMEW|IMSW|MEW|MSW|PSW→FIE, MPW→SPWS, PPS|MPS→PZSz, else SPWS. It
// disagrees with tbl_event in two of the ten code families actually in use,
// because nothing ever reconciled the two:
//
//   DMEW  organizer EVF  guessed SPWS  (fell through to the default)
//   IMEW  organizer EVF  guessed FIE   (swept up with the world championships)
//
// DMEW is EVF's European TEAM championship and IMEW its individual European
// championship; only IMSW and MSW belong to FIE. vw_calendar now carries
// txt_organizer_code, so the card reads the organizer instead of inferring it.

describe('EventCard — organizer comes from the row', () => {
  it('EC.60: DMEW shows EVF, which the code heuristic got wrong', () => {
    const { container } = render(EventCard, {
      props: {
        event: ev({ txt_code: 'DMEW-2025-2026', txt_organizer_code: 'EVF' }),
        today: TODAY,
      },
    })
    const logo = container.querySelector('.orglogo') as HTMLImageElement
    expect(logo.getAttribute('alt')).toBe('EVF')
    expect(logo.getAttribute('src')).toContain('EVF')
  })

  it('EC.61: IMEW shows EVF, not FIE', () => {
    const { container } = render(EventCard, {
      props: {
        event: ev({ txt_code: 'IMEW-2024-2025', txt_organizer_code: 'EVF' }),
        today: TODAY,
      },
    })
    expect(container.querySelector('.orglogo')!.getAttribute('alt')).toBe('EVF')
  })

  it('EC.62: the row wins over the code whenever the two disagree', () => {
    // Deliberately contradictory: a PEW code the heuristic reads as EVF, on a
    // row the database says is PZSz. The row is the fact.
    const { container } = render(EventCard, {
      props: {
        event: ev({ txt_code: 'PEW9efs-2026-2027', txt_organizer_code: 'PZSz' }),
        today: TODAY,
      },
    })
    expect(container.querySelector('.orglogo')!.getAttribute('alt')).toBe('PZSz')
  })

  it('EC.63: falls back to the code when the row carries no organizer', () => {
    // Older rows and any caller not reading vw_calendar still have to render.
    const { container } = render(EventCard, {
      props: { event: ev({ txt_code: 'PEW9efs-2026-2027' }), today: TODAY },
    })
    expect(container.querySelector('.orglogo')!.getAttribute('alt')).toBe('EVF')
  })

  it('EC.64: an unrecognised organizer falls back rather than rendering nothing', () => {
    // A fifth organizer would have no mark. Better the code's best guess than
    // an empty slot where the registry should be.
    const { container } = render(EventCard, {
      props: {
        event: ev({ txt_code: 'PPW1-2026-2027', txt_organizer_code: 'WKF' }),
        today: TODAY,
      },
    })
    const logo = container.querySelector('.orglogo') as HTMLImageElement
    expect(logo).not.toBeNull()
    expect(logo.getAttribute('alt')).toBe('SPWS')
  })
})

// FR-176 — the revenue forecast pill, for a signed-in administrator only.
describe('EventCard — the revenue forecast pill (REVFC.28)', () => {
  const spws = { txt_code: 'PPW4-2026-2027', dt_start: '2026-09-19', bool_use_spws_registration: true,
    url_entry_list: 'https://list.test' }
  it('shows the pill after the entry-list pill for an administrator at an event with our registration', async () => {
    const onopenrevenue = vi.fn()
    const c = card(spws, { isAdmin: true, onopenrevenue })
    const pill = c.querySelector('.revenue-link') as HTMLAnchorElement
    expect(pill).not.toBeNull()
    expect(pill.textContent?.trim()).toBe('Prognoza przychodu →')
    expect(pill.getAttribute('href')).toBe('#')
    const kinds = [...c.querySelectorAll('.pills .pl')].map((p) => p.classList[1])
    expect(kinds.indexOf('revenue-link')).toBe(kinds.indexOf('entry-list-link') + 1)
    await fireEvent.click(pill)
    expect(onopenrevenue).toHaveBeenCalledTimes(1)
    expect(onopenrevenue.mock.calls[0][0].txt_code).toBe('PPW4-2026-2027')
  })
  it('a visitor\'s card has none', () => {
    expect(card(spws).querySelector('.revenue-link')).toBeNull()
    expect(card(spws, { isAdmin: false }).querySelector('.revenue-link')).toBeNull()
  })
  it('an event without our registration has none, even for an administrator', () => {
    expect(card({ ...spws, bool_use_spws_registration: false }, { isAdmin: true }).querySelector('.revenue-link')).toBeNull()
  })
})

// ECLET.01–02 — the button „Komunikat” opens the own letter, else the Letter page
// (FR-204; plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, P4 A).
describe('ECLET — the invitation letter button of an SPWS event', () => {
  const PAGE = 'https://example.org/register.html'
  const spwsEvent = { txt_code: 'PPW3-2031-2032', txt_organizer_code: 'SPWS' }

  it('ECLET.01: an SPWS event with an own letter opens the own letter', () => {
    const c = card({ ...spwsEvent, url_invitation: 'https://host/komunikat.pdf' }, { registerPage: PAGE })
    const link = c.querySelector('.invitation-link') as HTMLAnchorElement
    expect(link.getAttribute('href')).toBe('https://host/komunikat.pdf')
  })

  it('ECLET.02: an SPWS event with no own letter opens the Letter page; a different organizer has no button', () => {
    const c = card({ ...spwsEvent, url_invitation: null }, { registerPage: PAGE })
    const link = c.querySelector('.invitation-link') as HTMLAnchorElement
    expect(link).not.toBeNull()
    expect(link.getAttribute('href')).toBe(`${PAGE}?event=PPW3-2031-2032&view=letter`)
    expect(link.textContent!.trim()).toBe('Komunikat organizatora →')
    const evf = card({ txt_code: 'PEW3efs-2031-2032', txt_organizer_code: 'EVF', url_invitation: null }, { registerPage: PAGE })
    expect(evf.querySelector('.invitation-link')).toBeNull()
    const noPage = card({ ...spwsEvent, url_invitation: null })
    expect(noPage.querySelector('.invitation-link')).toBeNull()
    // an event that ended has no button
    const ended = card({ ...spwsEvent, url_invitation: null, dt_start: '2026-08-01', dt_end: '2026-08-02' }, { registerPage: PAGE })
    expect(ended.querySelector('.invitation-link')).toBeNull()
  })
})
