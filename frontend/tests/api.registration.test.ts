// FR-122/FR-123/FR-124 — Phase 2 registration API client (ADR-079).
// Wires the already-shipped RPCs/view: fn_match_registration_fencer (exact-only
// form-side router — Path A vs email-verify; ADR-079 §2 impl note),
// fn_create_registration (sole public write path), vw_registration_entry_list
// (public roster, no BY/club). Mirrors tests/api.test.ts's mock-client style.

import { describe, it, expect, vi, beforeEach } from 'vitest'

const { mockRpc, mockFrom } = vi.hoisted(() => ({
  mockRpc: vi.fn(),
  mockFrom: vi.fn(),
}))

vi.mock('@supabase/supabase-js', () => ({
  createClient: vi.fn(() => ({ rpc: mockRpc, from: mockFrom })),
}))

import {
  initClient,
  matchRegistrationFencer,
  createRegistration,
  fetchEntryList,
  fetchEventForRegistration,
  deleteRegistration,
  fetchAdminEntryDetails,
  updateRegistrationAsAdmin,
  fetchEventSeasonEndYear,
  fetchNameSuggestions,
  fetchClubSuggestions,
  setRegistrationNameSource,
  fetchEntryRanks,
  fetchEventShowSeed,
  updateEventShowSeed,
  fetchEventShortLinks,
  updateEventShortLinks,
  fetchRevenueReport,
  fetchActualRevenueReport,
  fetchParticipationMarks,
  fetchEventReportToken,
  issueEventReportToken,
  fetchEventLetterToken,
  issueEventLetterToken,
  checkEventLetterKey,
} from '../src/lib/api'

beforeEach(() => {
  vi.clearAllMocks()
  initClient('http://localhost:54321', 'test-key')
})

describe('matchRegistrationFencer (FR-124, exact-only form-side router)', () => {
  it('calls fn_match_registration_fencer with the exact tuple and returns the fencer id', async () => {
    mockRpc.mockResolvedValue({ data: 42, error: null })
    const id = await matchRegistrationFencer('KOWALSKI', 'Jan', 1970)
    expect(mockRpc).toHaveBeenCalledWith('fn_match_registration_fencer', {
      p_surname: 'KOWALSKI',
      p_first_name: 'Jan',
      p_birth_year: 1970,
    })
    expect(id).toBe(42)
  })

  it('returns null on no exact match (→ caller routes to email-verify path)', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await matchRegistrationFencer('NOWAK', 'Anna', 1999)).toBeNull()
  })

  it('throws on RPC error', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { message: 'boom' } })
    await expect(matchRegistrationFencer('X', 'Y', 1980)).rejects.toThrow()
  })
})

describe('fetchNameSuggestions (FR-173, RFAC.13)', () => {
  it('calls fn_registration_name_suggestions with the event and the text and maps the nine columns', async () => {
    mockRpc.mockResolvedValue({
      data: [
        { txt_surname: 'NOWAK', txt_first_name: 'Anna', enum_gender: 'F', txt_country: 'POL', enum_age_category: 'V2',
          txt_club: 'AZS', txt_source: 'ROSTER', bool_entered: true, id_club: 11 },
        { txt_surname: 'NOVÁK', txt_first_name: 'Petr', enum_gender: 'M', txt_country: null, enum_age_category: null,
          txt_club: null, txt_source: 'EVF', bool_entered: false, id_club: null },
      ],
      error: null,
    })
    const rows = await fetchNameSuggestions(3, 'NOW')
    expect(mockRpc).toHaveBeenCalledWith('fn_registration_name_suggestions', { p_id_event: 3, p_typed: 'NOW' })
    expect(rows).toEqual([
      { surname: 'NOWAK', firstName: 'Anna', gender: 'F', country: 'POL', vcat: 'V2', club: 'AZS', clubId: 11, source: 'ROSTER', entered: true },
      { surname: 'NOVÁK', firstName: 'Petr', gender: 'M', country: null, vcat: null, club: null, clubId: null, source: 'EVF', entered: false },
    ])
  })

  it('returns no rows for an empty answer and throws on an error', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await fetchNameSuggestions(3, 'NO')).toEqual([])
    mockRpc.mockResolvedValue({ data: null, error: { message: 'boom' } })
    await expect(fetchNameSuggestions(3, 'NO')).rejects.toThrow()
  })
})

describe('setRegistrationNameSource (FR-173, RFAC.14)', () => {
  it('calls fn_set_registration_name_source with the id, the edit handle and the source', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    await setRegistrationNameSource(7, 'tok-1', 'EVF')
    expect(mockRpc).toHaveBeenCalledWith('fn_set_registration_name_source', {
      p_id_registration: 7,
      p_edit_token: 'tok-1',
      p_source: 'EVF',
    })
  })

  it('throws on an error', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { message: 'REG_NAME_SOURCE_REFUSED' } })
    await expect(setRegistrationNameSource(7, 'tok-1', 'EVF')).rejects.toThrow()
  })
})

describe('fetchClubSuggestions (FR-199, CLUB.24)', () => {
  it('calls fn_fencing_club_suggestions with the text and the country and maps the seven columns', async () => {
    mockRpc.mockResolvedValue({
      data: [
        { id_club: 11, txt_short_name: 'KS Zmyślony', txt_long_name: 'Klub Sportowy Zmyślony', txt_short_name_latin: null,
          txt_long_name_latin: null, txt_town: 'Łódź', txt_country: 'POL' },
        { id_club: 13, txt_short_name: 'Клуб Вигаданий', txt_long_name: null, txt_short_name_latin: 'Klub Vyhadanyi',
          txt_long_name_latin: null, txt_town: null, txt_country: 'UKR' },
      ],
      error: null,
    })
    const rows = await fetchClubSuggestions('ks', 'POL')
    expect(mockRpc).toHaveBeenCalledWith('fn_fencing_club_suggestions', { p_typed: 'ks', p_country: 'POL' })
    expect(rows).toEqual([
      { id: 11, shortName: 'KS Zmyślony', longName: 'Klub Sportowy Zmyślony', shortNameLatin: null, longNameLatin: null, town: 'Łódź', country: 'POL' },
      { id: 13, shortName: 'Клуб Вигаданий', longName: null, shortNameLatin: 'Klub Vyhadanyi', longNameLatin: null, town: null, country: 'UKR' },
    ])
  })

  it('sends no country as null, returns no rows for an empty answer and throws on an error', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await fetchClubSuggestions('ks', '')).toEqual([])
    expect(mockRpc).toHaveBeenCalledWith('fn_fencing_club_suggestions', { p_typed: 'ks', p_country: null })
    mockRpc.mockResolvedValue({ data: null, error: { message: 'boom' } })
    await expect(fetchClubSuggestions('ks', 'POL')).rejects.toThrow()
  })
})

describe('createRegistration (FR-122, sole public write path)', () => {
  it('calls fn_create_registration with mapped params and returns the new id', async () => {
    mockRpc.mockResolvedValue({ data: 7, error: null })
    const id = await createRegistration({
      eventId: 3,
      surname: 'KOWALSKI',
      firstName: 'Jan',
      gender: 'M',
      birthYear: 1970,
      weapons: ['EPEE', 'SABRE'],
    })
    expect(mockRpc).toHaveBeenCalledWith('fn_create_registration', {
      p_event: 3,
      p_surname: 'KOWALSKI',
      p_first_name: 'Jan',
      p_gender: 'M',
      p_birth_year: 1970,
      p_weapons: ['EPEE', 'SABRE'],
      p_id_fencer: null,
      p_email_hash: null,
      p_consent_version: null,
      // Edit capability (2026-08-28). Null when the caller supplies none, and
      // the server then leaves any token already on the row alone — an older
      // cached bundle must not silently revoke a live edit capability.
      p_edit_token: null,
      // FR-199: the club of the club table. The page sends no club text.
      p_id_club: null,
      // Declared country (FR-169). Optional: an old caller stores none.
      p_country: null,
    })
    expect(id).toBe(7)
  })

  it('CLUB.25 forwards the club of the entry as p_id_club, and no club text', async () => {
    mockRpc.mockResolvedValue({ data: 8, error: null })
    await createRegistration({
      eventId: 3, surname: 'KOWALSKI', firstName: 'Jan', gender: 'M', birthYear: 1970, weapons: ['EPEE'], clubId: 11,
    })
    const args = mockRpc.mock.calls[0][1] as Record<string, unknown>
    expect(args.p_id_club).toBe(11)
    expect('p_club' in args).toBe(false)
  })

  it('forwards an optional matched fencer id and email hash', async () => {
    mockRpc.mockResolvedValue({ data: 8, error: null })
    await createRegistration({
      eventId: 3,
      surname: 'KOWALSKI',
      firstName: 'Jan',
      gender: 'M',
      birthYear: 1970,
      weapons: ['EPEE'],
      fencerId: 42,
      emailHash: 'abc123',
    })
    expect(mockRpc).toHaveBeenCalledWith(
      'fn_create_registration',
      expect.objectContaining({ p_id_fencer: 42, p_email_hash: 'abc123' }),
    )
  })

  it('forwards consentVersion (D5 — RODO-accept write timing) as p_consent_version', async () => {
    mockRpc.mockResolvedValue({ data: 9, error: null })
    await createRegistration({
      eventId: 3,
      surname: 'KOWALSKI',
      firstName: 'Jan',
      gender: 'M',
      birthYear: 1970,
      weapons: ['EPEE'],
      fencerId: 42,
      consentVersion: 'v1.0',
    })
    expect(mockRpc).toHaveBeenCalledWith(
      'fn_create_registration',
      expect.objectContaining({ p_consent_version: 'v1.0' }),
    )
  })

  it('RFCTRY.04 forwards the declared country as p_country, and none as null', async () => {
    mockRpc.mockResolvedValue({ data: 9, error: null })
    await createRegistration({ eventId: 3, surname: 'A', firstName: 'B', gender: 'F', birthYear: 1980, weapons: ['FOIL'], country: 'GER' })
    expect(mockRpc).toHaveBeenLastCalledWith('fn_create_registration', expect.objectContaining({ p_country: 'GER' }))
    await createRegistration({ eventId: 3, surname: 'A', firstName: 'B', gender: 'F', birthYear: 1980, weapons: ['FOIL'] })
    expect(mockRpc).toHaveBeenLastCalledWith('fn_create_registration', expect.objectContaining({ p_country: null }))
  })

  it('throws on RPC error', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { message: 'denied' } })
    await expect(
      createRegistration({ eventId: 1, surname: 'A', firstName: 'B', gender: 'F', birthYear: 1980, weapons: ['FOIL'] }),
    ).rejects.toThrow()
  })
})

describe('fetchEntryList (FR-123, public roster)', () => {
  it('queries vw_registration_entry_list filtered by event', async () => {
    const rows = [
      { id_registration: 1, id_event: 3, txt_surname: 'KOWALSKI', txt_first_name: 'Jan', enum_gender: 'M', arr_weapons: ['EPEE'] },
    ]
    const order = vi.fn().mockResolvedValue({ data: rows, error: null })
    const eq = vi.fn().mockReturnValue({ order })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })

    const result = await fetchEntryList(3)
    expect(mockFrom).toHaveBeenCalledWith('vw_registration_entry_list')
    expect(eq).toHaveBeenCalledWith('id_event', 3)
    expect(result).toEqual(rows)
  })

  it('throws on query error', async () => {
    const order = vi.fn().mockResolvedValue({ data: null, error: { message: 'nope' } })
    mockFrom.mockReturnValue({ select: vi.fn().mockReturnValue({ eq: vi.fn().mockReturnValue({ order }) }) })
    await expect(fetchEntryList(3)).rejects.toThrow()
  })
})

describe('fetchEventForRegistration (P2.2, D7 — standalone page resolves the event by code)', () => {
  it('queries vw_calendar by txt_code and returns the single row', async () => {
    const row = {
      id_event: 3,
      txt_code: 'PPW4-2025-2026',
      txt_name: 'IV Puchar Polski Weteranów',
      txt_season_code: 'SPWS-2025-2026',
      dt_start: '2026-06-01',
      dt_end: '2026-06-02',
      dt_registration_deadline: '2026-05-25',
      arr_weapons: ['EPEE', 'SABRE'],
      num_entry_fee: 120,
      num_entry_fee_2w: 200,
      num_entry_fee_3w: 260,
      bool_use_spws_registration: true,
      url_registration: null,
    }
    const single = vi.fn().mockResolvedValue({ data: row, error: null })
    const eq = vi.fn().mockReturnValue({ single })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })

    const result = await fetchEventForRegistration('PPW4-2025-2026')
    expect(mockFrom).toHaveBeenCalledWith('vw_calendar')
    expect(eq).toHaveBeenCalledWith('txt_code', 'PPW4-2025-2026')
    expect(result).toEqual(row)
  })

  it('returns null when the code does not resolve', async () => {
    const single = vi.fn().mockResolvedValue({ data: null, error: { message: 'not found' } })
    mockFrom.mockReturnValue({ select: vi.fn().mockReturnValue({ eq: vi.fn().mockReturnValue({ single }) }) })
    expect(await fetchEventForRegistration('NOPE')).toBeNull()
  })
})

// FR-166 — an administrator removes an entry. A delete that row security
// refuses does not raise: it answers success with zero rows, so the function
// counts a removal as done only when the database returns the removed row.
describe('deleteRegistration (FR-166, an administrator removes an entry)', () => {
  function chain(result: { data: unknown; error: unknown }) {
    const select = vi.fn().mockResolvedValue(result)
    const eq = vi.fn().mockReturnValue({ select })
    const del = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ delete: del })
    return { del, eq, select }
  }

  // REGDEL.03
  it('deletes exactly the one registration identifier', async () => {
    const c = chain({ data: [{ id_registration: 17 }], error: null })
    await deleteRegistration(17)
    expect(mockFrom).toHaveBeenCalledWith('tbl_registration')
    expect(c.del).toHaveBeenCalledTimes(1)
    expect(c.eq).toHaveBeenCalledWith('id_registration', 17)
    expect(c.select).toHaveBeenCalledWith('id_registration')
  })

  // REGDEL.04
  it('fails when the database returns no row (a refused delete)', async () => {
    chain({ data: [], error: null })
    await expect(deleteRegistration(17)).rejects.toThrow()
  })

  it('fails on a database error', async () => {
    chain({ data: null, error: { message: 'permission denied' } })
    await expect(deleteRegistration(17)).rejects.toThrow()
  })
})

// ---------------------------------------------------------------------------
// FR-170 — a signed-in administrator edits an entry (RFADM.04, RFADM.15). The
// admin application reads tbl_registration directly, under the policy that
// already lets „Usuń” delete (pgTAP RFADM.09–12), and saves through
// fn_update_registration_as_admin (pgTAP RFADM.16–22).
// ---------------------------------------------------------------------------
describe('fetchAdminEntryDetails (FR-170, RFADM.15)', () => {
  function chain(result: { data: unknown; error: unknown }) {
    const eq = vi.fn().mockResolvedValue(result)
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })
    return { select, eq }
  }

  // FR-173 (RFAC.29) amends this read: it also brings how the name arrived.
  it('reads the declared year, the club of the club table, country, link, name source and the roster\'s year in one request', async () => {
    const c = chain({
      data: [
        { id_registration: 4, int_birth_year: 1980, id_club: 11, txt_country: 'POL', id_fencer: 12, txt_name_source: 'ROSTER', tbl_fencer: { int_birth_year: 1984 }, tbl_fencing_club: { txt_short_name: 'KS Zmyślony' } },
        { id_registration: 5, int_birth_year: 1975, id_club: null, txt_country: null, id_fencer: null, txt_name_source: 'TYPED', tbl_fencer: null, tbl_fencing_club: null },
      ],
      error: null,
    })
    const rows = await fetchAdminEntryDetails(3)
    expect(mockFrom).toHaveBeenCalledWith('tbl_registration')
    expect(c.select).toHaveBeenCalledWith('id_registration, int_birth_year, id_club, txt_country, id_fencer, txt_name_source, tbl_fencer(int_birth_year), tbl_fencing_club(txt_short_name)')
    expect(c.eq).toHaveBeenCalledWith('id_event', 3)
    expect(rows).toEqual([
      { id_registration: 4, int_birth_year: 1980, id_club: 11, club_short_name: 'KS Zmyślony', txt_country: 'POL', id_fencer: 12, txt_name_source: 'ROSTER', roster_birth_year: 1984 },
      { id_registration: 5, int_birth_year: 1975, id_club: null, club_short_name: null, txt_country: null, id_fencer: null, txt_name_source: 'TYPED', roster_birth_year: null },
    ])
  })

  it('throws on a database error', async () => {
    chain({ data: null, error: { message: 'boom' } })
    await expect(fetchAdminEntryDetails(3)).rejects.toThrow()
  })
})

describe('updateRegistrationAsAdmin (FR-170, RFADM.04, RFADM.23)', () => {
  // The save is one database function: the entry, and a linked entry's changed
  // birth year, gender and country on the roster, in one transaction (pgTAP
  // RFADM.16–22). Never the link, the consent record or the edit token.
  const FIELDS = { gender: 'F' as const, birthYear: 1979, weapons: ['EPEE' as const, 'FOIL' as const], clubId: 11, country: 'UKR' }

  it('sends a newcomer\'s declared fields, names included, to the one function', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    await updateRegistrationAsAdmin(9, { ...FIELDS, surname: 'KUZMICHOVA', firstName: 'Svitlana' })
    expect(mockRpc).toHaveBeenCalledWith('fn_update_registration_as_admin', {
      p_id_registration: 9,
      p_surname: 'KUZMICHOVA',
      p_first_name: 'Svitlana',
      p_gender: 'F',
      p_birth_year: 1979,
      p_weapons: ['EPEE', 'FOIL'],
      // FR-199: the function still has p_club, and the page sends no club text.
      p_club: null,
      p_country: 'UKR',
      p_id_club: 11,
    })
    expect(mockFrom).not.toHaveBeenCalled()
  })

  it('sends no name for a linked entry, and no club or an empty country as null', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    await updateRegistrationAsAdmin(9, { ...FIELDS, clubId: null, country: '' })
    const args = mockRpc.mock.calls[0][1] as Record<string, unknown>
    expect(Object.keys(args).sort()).toEqual(
      ['p_birth_year', 'p_club', 'p_country', 'p_first_name', 'p_gender', 'p_id_club', 'p_id_registration', 'p_surname', 'p_weapons'],
    )
    expect(args.p_surname).toBeNull()
    expect(args.p_first_name).toBeNull()
    expect(args.p_club).toBeNull()
    expect(args.p_id_club).toBeNull()
    expect(args.p_country).toBeNull()
  })

  it('throws the database error itself, so the dialog can name the reason', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { code: '23505', message: 'duplicate key' } })
    await expect(updateRegistrationAsAdmin(9, FIELDS)).rejects.toMatchObject({ code: '23505' })
  })
})

describe('fetchEventSeasonEndYear (FR-170: the dialog\'s year range)', () => {
  function chain(result: { data: unknown; error: unknown }) {
    const maybeSingle = vi.fn().mockResolvedValue(result)
    const eq = vi.fn().mockReturnValue({ maybeSingle })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })
    return { select, eq }
  }

  it('reads the event\'s season and returns its later year', async () => {
    const c = chain({ data: { txt_season_code: 'SPWS-2026-2027' }, error: null })
    expect(await fetchEventSeasonEndYear(3)).toBe(2027)
    expect(mockFrom).toHaveBeenCalledWith('vw_calendar')
    expect(c.select).toHaveBeenCalledWith('txt_season_code')
    expect(c.eq).toHaveBeenCalledWith('id_event', 3)
  })

  it('returns null for an unknown event', async () => {
    chain({ data: null, error: null })
    expect(await fetchEventSeasonEndYear(3)).toBeNull()
  })
})

describe('fetchEntryRanks (FR-175, ELRANK.07)', () => {
  it('asks for the event\'s ranks and returns its rows', async () => {
    const rows = [
      { id_registration: 4, enum_weapon: 'EPEE', enum_age_category: 'V2', int_rank: 3, int_seed_order: 1, txt_ranking: 'EVF', ts_ranking_read: '2026-11-23T05:41:00Z' },
    ]
    mockRpc.mockResolvedValue({ data: rows, error: null })
    expect(await fetchEntryRanks(9)).toEqual(rows)
    expect(mockRpc).toHaveBeenCalledWith('fn_registration_entry_ranks', { p_id_event: 9 })
  })

  it('reads an error as no ranks, never as a broken list', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { message: 'function fn_registration_entry_ranks does not exist' } })
    expect(await fetchEntryRanks(9)).toEqual([])
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await fetchEntryRanks(9)).toEqual([])
  })
})

describe('fetchEventShowSeed / updateEventShowSeed (FR-175, ELRANK.08)', () => {
  function readChain(result: { data: unknown; error: unknown }) {
    const maybeSingle = vi.fn().mockResolvedValue(result)
    const eq = vi.fn().mockReturnValue({ maybeSingle })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })
    return { select, eq }
  }

  it('reads the event\'s switch', async () => {
    const c = readChain({ data: { bool_show_seed: true }, error: null })
    expect(await fetchEventShowSeed(9)).toBe(true)
    expect(mockFrom).toHaveBeenCalledWith('tbl_event')
    expect(c.select).toHaveBeenCalledWith('bool_show_seed')
    expect(c.eq).toHaveBeenCalledWith('id_event', 9)
  })

  it('reads an error or a missing event as off', async () => {
    readChain({ data: null, error: { message: 'boom' } })
    expect(await fetchEventShowSeed(9)).toBe(false)
    readChain({ data: null, error: null })
    expect(await fetchEventShowSeed(9)).toBe(false)
  })

  it('writes the switch, and throws when the database refuses', async () => {
    const eq = vi.fn().mockResolvedValue({ error: null })
    const update = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ update })
    await updateEventShowSeed(9, true)
    expect(mockFrom).toHaveBeenCalledWith('tbl_event')
    expect(update).toHaveBeenCalledWith({ bool_show_seed: true })
    expect(eq).toHaveBeenCalledWith('id_event', 9)

    eq.mockResolvedValue({ error: { message: 'permission denied' } })
    await expect(updateEventShowSeed(9, false)).rejects.toMatchObject({ message: 'permission denied' })
  })
})

describe('fetchEventShortLinks / updateEventShortLinks (FR-200 rev 5, SLINK.14)', () => {
  function readChain(result: { data: unknown; error: unknown }) {
    const maybeSingle = vi.fn().mockResolvedValue(result)
    const eq = vi.fn().mockReturnValue({ maybeSingle })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })
    return { select, eq }
  }

  it('SLINK.14: reads the switch of the event', async () => {
    const c = readChain({ data: { bool_short_links: true }, error: null })
    expect(await fetchEventShortLinks(9)).toBe(true)
    expect(mockFrom).toHaveBeenCalledWith('tbl_event')
    expect(c.select).toHaveBeenCalledWith('bool_short_links')
    expect(c.eq).toHaveBeenCalledWith('id_event', 9)
  })

  it('SLINK.14: reads an error or a missing event as off', async () => {
    readChain({ data: null, error: { message: 'boom' } })
    expect(await fetchEventShortLinks(9)).toBe(false)
    readChain({ data: null, error: null })
    expect(await fetchEventShortLinks(9)).toBe(false)
  })

  it('SLINK.14: writes the switch, and throws when the database refuses', async () => {
    const eq = vi.fn().mockResolvedValue({ error: null })
    const update = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ update })
    await updateEventShortLinks(9, true)
    expect(mockFrom).toHaveBeenCalledWith('tbl_event')
    expect(update).toHaveBeenCalledWith({ bool_short_links: true })
    expect(eq).toHaveBeenCalledWith('id_event', 9)

    eq.mockResolvedValue({ error: { message: 'permission denied' } })
    await expect(updateEventShortLinks(9, false)).rejects.toMatchObject({ message: 'permission denied' })
  })
})

// FR-176 — the event revenue forecast. The key in these tests is invented.
const REPORT_KEY = '11111111-2222-4333-8444-555555555555'

describe('fetchRevenueReport (FR-176, REVFC.11)', () => {
  it('sends the event and the key and returns the answer', async () => {
    const answer = { ts_generated: '2026-11-22T13:05:00Z', currency: 'PLN', fees: { '1': 70, '2': 110, '3': 150, fallback_2: false, fallback_3: false }, entries: [] }
    mockRpc.mockResolvedValue({ data: answer, error: null })
    expect(await fetchRevenueReport(9, REPORT_KEY)).toEqual(answer)
    expect(mockRpc).toHaveBeenCalledWith('fn_event_revenue_report', { p_id_event: 9, p_token: REPORT_KEY })
  })

  it('reads an error or NULL as no report (a database without the function yet included)', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { message: 'function fn_event_revenue_report does not exist' } })
    expect(await fetchRevenueReport(9, REPORT_KEY)).toBeNull()
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await fetchRevenueReport(9, REPORT_KEY)).toBeNull()
  })
})

describe('fetchActualRevenueReport (FR-197, ACTREV.15)', () => {
  it('sends the event and the key and returns the answer', async () => {
    const answer = { has_list: true, fencers: [], refunds: [], no_entry: [], excluded: [], scratched: [] }
    mockRpc.mockResolvedValue({ data: answer, error: null })
    expect(await fetchActualRevenueReport(9, REPORT_KEY)).toEqual(answer)
    expect(mockRpc).toHaveBeenCalledWith('fn_event_actual_revenue_report', { p_id_event: 9, p_token: REPORT_KEY })
  })

  it('reads an error or NULL as no report (a database without the function yet included)', async () => {
    mockRpc.mockResolvedValue({ data: null, error: { message: 'function fn_event_actual_revenue_report does not exist' } })
    expect(await fetchActualRevenueReport(9, REPORT_KEY)).toBeNull()
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await fetchActualRevenueReport(9, REPORT_KEY)).toBeNull()
  })
})

describe('fetchParticipationMarks (FR-197, ACTREV.24)', () => {
  it('maps each entry and weapon to "took part"', async () => {
    mockRpc.mockResolvedValue({ data: [
      { id_registration: 4, weapon: 'EPEE', took_part: true },
      { id_registration: 4, weapon: 'FOIL', took_part: false },
    ], error: null })
    const marks = await fetchParticipationMarks(9)
    expect(mockRpc).toHaveBeenCalledWith('fn_entry_participation_marks', { p_id_event: 9 })
    expect(marks?.get(4)).toEqual({ EPEE: true, FOIL: false })
  })

  it('an event with no list, an error or a visitor gets null', async () => {
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await fetchParticipationMarks(9)).toBeNull()
    mockRpc.mockResolvedValue({ data: null, error: { message: 'permission denied' } })
    expect(await fetchParticipationMarks(9)).toBeNull()
  })
})

describe('fetchEventReportToken / issueEventReportToken (FR-176, REVFC.12)', () => {
  function readChain(result: { data: unknown; error: unknown }) {
    const maybeSingle = vi.fn().mockResolvedValue(result)
    const is = vi.fn().mockReturnValue({ maybeSingle })
    const eq = vi.fn().mockReturnValue({ is })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })
    return { select, eq, is }
  }

  it('reads the event\'s live key', async () => {
    const c = readChain({ data: { uuid_token: REPORT_KEY }, error: null })
    expect(await fetchEventReportToken(9)).toBe(REPORT_KEY)
    expect(mockFrom).toHaveBeenCalledWith('tbl_event_report_token')
    expect(c.select).toHaveBeenCalledWith('uuid_token')
    expect(c.eq).toHaveBeenCalledWith('id_event', 9)
    expect(c.is).toHaveBeenCalledWith('ts_revoked', null)
  })

  it('reads none or an error as no key', async () => {
    readChain({ data: null, error: null })
    expect(await fetchEventReportToken(9)).toBeNull()
    readChain({ data: null, error: { message: 'boom' } })
    expect(await fetchEventReportToken(9)).toBeNull()
  })

  it('issues a key, and throws on a refusal', async () => {
    mockRpc.mockResolvedValue({ data: REPORT_KEY, error: null })
    expect(await issueEventReportToken(9)).toBe(REPORT_KEY)
    expect(mockRpc).toHaveBeenCalledWith('fn_issue_event_report_token', { p_id_event: 9 })
    mockRpc.mockResolvedValue({ data: null, error: { message: 'REPORT_NEEDS_SPWS_REGISTRATION' } })
    await expect(issueEventReportToken(9)).rejects.toMatchObject({ message: 'REPORT_NEEDS_SPWS_REGISTRATION' })
  })
})

// LKAPI.01–03 — the letter key of an event (FR-205; plan
// doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3). The key is invented.
describe('the letter key of an event (FR-205, LKAPI.01–03)', () => {
  const KEY = '11111111-2222-4333-8444-555555555555'

  it('LKAPI.01: reads the live key of the event; none or an error gives null', async () => {
    const maybeSingle = vi.fn().mockResolvedValue({ data: { uuid_token: KEY }, error: null })
    const is = vi.fn().mockReturnValue({ maybeSingle })
    const eq = vi.fn().mockReturnValue({ is })
    const select = vi.fn().mockReturnValue({ eq })
    mockFrom.mockReturnValue({ select })
    expect(await fetchEventLetterToken(9)).toBe(KEY)
    expect(mockFrom).toHaveBeenCalledWith('tbl_event_letter_token')
    expect(select).toHaveBeenCalledWith('uuid_token')
    expect(eq).toHaveBeenCalledWith('id_event', 9)
    expect(is).toHaveBeenCalledWith('ts_revoked', null)
    maybeSingle.mockResolvedValue({ data: null, error: null })
    expect(await fetchEventLetterToken(9)).toBeNull()
    maybeSingle.mockResolvedValue({ data: null, error: { message: 'boom' } })
    expect(await fetchEventLetterToken(9)).toBeNull()
  })

  it('LKAPI.02: makes or replaces the key, and throws when the database refuses', async () => {
    mockRpc.mockResolvedValue({ data: KEY, error: null })
    expect(await issueEventLetterToken(9)).toBe(KEY)
    expect(mockRpc).toHaveBeenCalledWith('fn_issue_event_letter_token', { p_id_event: 9 })
    mockRpc.mockResolvedValue({ data: null, error: { message: 'permission denied' } })
    await expect(issueEventLetterToken(9)).rejects.toMatchObject({ message: 'permission denied' })
  })

  it('LKAPI.03: asks if the key is live; only the answer true is true', async () => {
    mockRpc.mockResolvedValue({ data: true, error: null })
    expect(await checkEventLetterKey(9, KEY)).toBe(true)
    expect(mockRpc).toHaveBeenCalledWith('fn_event_letter_key_ok', { p_id_event: 9, p_token: KEY })
    mockRpc.mockResolvedValue({ data: false, error: null })
    expect(await checkEventLetterKey(9, KEY)).toBe(false)
    mockRpc.mockResolvedValue({ data: null, error: null })
    expect(await checkEventLetterKey(9, KEY)).toBe(false)
    mockRpc.mockResolvedValue({ data: true, error: { message: 'boom' } })
    expect(await checkEventLetterKey(9, KEY)).toBe(false)
  })
})
