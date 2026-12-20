// FR-199 (CLUB.24–28, plan club-in-registration-form-plan-2026-12-20 rev 3):
// the club box of the registration form. The fencer types, and a list of clubs
// of the club table opens below the box. The box accepts only a club of the
// list (rule R9): a text with no pick becomes empty.

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'

vi.mock('../src/lib/api', () => ({ fetchClubSuggestions: vi.fn() }))
import { fetchClubSuggestions } from '../src/lib/api'
import { setLocale, t } from '../src/lib/locale.svelte'
import ClubSuggest from '../src/components/ClubSuggest.svelte'
import type { FencingClub } from '../src/lib/types'

const mockFetch = vi.mocked(fetchClubSuggestions)

// Invented clubs.
const ROWS: FencingClub[] = [
  { id: 11, shortName: 'KS Zmyślony', longName: 'Klub Sportowy Zmyślony', shortNameLatin: null, longNameLatin: null, town: 'Łódź', country: 'POL' },
  { id: 12, shortName: 'KSz Wymyślony', longName: null, shortNameLatin: null, longNameLatin: null, town: 'Kraków', country: 'POL' },
  { id: 13, shortName: 'Клуб Вигаданий', longName: null, shortNameLatin: 'Klub Vyhadanyi', longNameLatin: null, town: null, country: 'UKR' },
]

function setup(props: Partial<{ clubId: number | null; clubName: string; country: string }> = {}) {
  const r = render(ClubSuggest, { props: { clubId: null, clubName: '', country: 'POL', ...props } })
  const input = r.container.querySelector('input[name="club"]') as HTMLInputElement
  return { ...r, input }
}

async function type(input: HTMLInputElement, text: string) {
  await fireEvent.input(input, { target: { value: text } })
}

async function settle() {
  await vi.advanceTimersByTimeAsync(200)
  await Promise.resolve()
}

const options = (c: HTMLElement) => [...c.querySelectorAll('[role="option"]')] as HTMLElement[]

beforeEach(() => {
  vi.useFakeTimers()
  mockFetch.mockReset()
  mockFetch.mockResolvedValue(ROWS)
  setLocale('pl')
})
afterEach(() => {
  vi.useRealTimers()
})

describe('CLUB.24 the club list', () => {
  it('asks nothing for one letter', async () => {
    const { input } = setup()
    await type(input, 'K')
    await settle()
    expect(mockFetch).not.toHaveBeenCalled()
  })

  it('asks one time for two letters, 200 ms after the last letter, with the country of the form', async () => {
    const { input } = setup({ country: 'GER' })
    await type(input, 'K')
    await type(input, 'KS')
    await vi.advanceTimersByTimeAsync(199)
    expect(mockFetch).not.toHaveBeenCalled()
    await settle()
    expect(mockFetch).toHaveBeenCalledTimes(1)
    expect(mockFetch).toHaveBeenCalledWith('KS', 'GER')
  })

  it('shows two lines for a club: the short name, and the long name and the town', async () => {
    const { input, container } = setup()
    await type(input, 'ks')
    await settle()
    const rows = options(container)
    expect(rows).toHaveLength(3)
    expect(rows[0].querySelector('.reg-cs-short')?.textContent).toBe('KS Zmyślony')
    expect(rows[0].querySelector('.reg-cs-guide')?.textContent).toBe('Klub Sportowy Zmyślony · Łódź')
    expect(rows[1].querySelector('.reg-cs-guide')?.textContent).toBe('Kraków')
  })

  it('shows the Latin name of a club with a different alphabet, and the country of a foreign club', async () => {
    const { input, container } = setup()
    await type(input, 'kl')
    await settle()
    const row = options(container)[2]
    expect(row.querySelector('.reg-cs-short')?.textContent).toBe('Клуб Вигаданий')
    expect(row.querySelector('.reg-cs-guide')?.textContent).toBe('Klub Vyhadanyi')
    expect(row.querySelector('.reg-cs-country')?.textContent).toBe('UKR')
    expect(options(container)[0].querySelector('.reg-cs-country')).toBeNull()
  })

  it('names each line and the box for the telemetry (ADR-126)', async () => {
    const { input, container } = setup()
    expect(input.getAttribute('data-tm')).toBe('club')
    await type(input, 'ks')
    await settle()
    expect(options(container).every((o) => o.getAttribute('data-tm') === 'club-suggestion')).toBe(true)
  })

  it('says that no club has the typed text, and tells the fencer to leave the box empty', async () => {
    mockFetch.mockResolvedValue([])
    const { input, container } = setup()
    await type(input, 'qq')
    await settle()
    expect(options(container)).toHaveLength(0)
    expect(container.querySelector('.reg-cs-none')?.textContent).toBe(t('reg_club_none'))
    expect(container.querySelector('.reg-cs-foot')?.textContent).toBe(t('reg_club_footer'))
  })
})

describe('CLUB.25 a pick', () => {
  it('puts the short name in the box, gives the club ID and closes the list', async () => {
    const { input, container, component } = setup()
    await type(input, 'ks')
    await settle()
    await fireEvent.click(options(container)[1])
    expect(input.value).toBe('KSz Wymyślony')
    expect((component as unknown as { picked: () => number | null }).picked()).toBe(12)
    expect(options(container)).toHaveLength(0)
  })

  it('a new letter after a pick removes the club ID', async () => {
    const { input, container, component } = setup()
    await type(input, 'ks')
    await settle()
    await fireEvent.click(options(container)[0])
    await type(input, 'KS Zmyślon')
    expect((component as unknown as { picked: () => number | null }).picked()).toBeNull()
  })
})

describe('CLUB.26 a text with no pick', () => {
  it('becomes empty when the fencer leaves the box, and the box says why', async () => {
    const { input, container, component } = setup()
    await type(input, 'Mój klub')
    await settle()
    await fireEvent.blur(input)
    expect(input.value).toBe('')
    expect((component as unknown as { picked: () => number | null }).picked()).toBeNull()
    expect(container.querySelector('.reg-cs-note')?.textContent).toBe(t('reg_club_pick_only'))
  })

  it('a picked club stays when the fencer leaves the box, with no note', async () => {
    const { input, container } = setup()
    await type(input, 'ks')
    await settle()
    await fireEvent.click(options(container)[0])
    await fireEvent.blur(input)
    expect(input.value).toBe('KS Zmyślony')
    expect(container.querySelector('.reg-cs-note')).toBeNull()
  })

  it('a start value from the form is a picked club', async () => {
    const { input, container, component } = setup({ clubId: 11, clubName: 'KS Zmyślony' })
    await fireEvent.blur(input)
    expect(input.value).toBe('KS Zmyślony')
    expect((component as unknown as { picked: () => number | null }).picked()).toBe(11)
    expect(container.querySelector('.reg-cs-note')).toBeNull()
  })

  it('an emptied box has no club and no note', async () => {
    const { input, container, component } = setup({ clubId: 11, clubName: 'KS Zmyślony' })
    await type(input, '')
    await fireEvent.blur(input)
    expect((component as unknown as { picked: () => number | null }).picked()).toBeNull()
    expect(container.querySelector('.reg-cs-note')).toBeNull()
  })
})

describe('CLUB.27 the keyboard', () => {
  it('the arrow keys move through the list, and Enter picks', async () => {
    const { input, container, component } = setup()
    await type(input, 'ks')
    await settle()
    await fireEvent.keyDown(input, { key: 'ArrowDown' })
    await fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(options(container)[1].getAttribute('aria-selected')).toBe('true')
    await fireEvent.keyDown(input, { key: 'ArrowUp' })
    await fireEvent.keyDown(input, { key: 'Enter' })
    expect(input.value).toBe('KS Zmyślony')
    expect((component as unknown as { picked: () => number | null }).picked()).toBe(11)
  })

  it('Escape closes the list and picks nothing', async () => {
    const { input, container, component } = setup()
    await type(input, 'ks')
    await settle()
    await fireEvent.keyDown(input, { key: 'Escape' })
    expect(options(container)).toHaveLength(0)
    expect((component as unknown as { picked: () => number | null }).picked()).toBeNull()
  })
})

describe('CLUB.28 a failed request', () => {
  it('leaves the box usable, with no list and no club', async () => {
    mockFetch.mockRejectedValue(new Error('network'))
    const { input, container, component } = setup()
    await type(input, 'ks')
    await settle()
    expect(options(container)).toHaveLength(0)
    expect(container.querySelector('.reg-cs-none')).toBeNull()
    expect((component as unknown as { picked: () => number | null }).picked()).toBeNull()
    await type(input, 'ksz')
    expect(input.value).toBe('ksz')
  })

  it('an answer that arrives after a newer request does not fill the list', async () => {
    let first: (rows: FencingClub[]) => void = () => {}
    mockFetch.mockImplementationOnce(() => new Promise((resolve) => { first = resolve }))
    mockFetch.mockResolvedValueOnce([ROWS[1]])
    const { input, container } = setup()
    await type(input, 'ks')
    await settle()
    await type(input, 'ksz')
    await settle()
    first(ROWS)
    await Promise.resolve()
    expect(options(container)).toHaveLength(1)
  })
})
