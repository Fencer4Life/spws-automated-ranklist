import { createClient, type SupabaseClient } from '@supabase/supabase-js'
import { configureTelemetry, telemetryFetch } from './telemetry/attach'
import type {
  Season,
  RankingPpwRow,
  RankingKadraRow,
  RankingFullRow,
  ScoreRow,
  TournamentDetail,
  CalendarEvent,
  WeaponType,
  GenderType,
  AgeCategory,
  RankingRules,
  ScoringConfig,
  ScoringEngineOption,
  Organizer,
  CreateEventParams,
  UpdateEventParams,
  Tournament,
  CreateTournamentParams,
  UpdateTournamentParams,
  FencerListItem,
  FencerRegistration,
  FencerSendState,
  DeletedFencer,
  FencerTournamentRow,
  CarryoverEngine,
  EuropeanEventType,
  CreateSeasonWithSkeletonsResult,
  FencerWithAliases,
  MatchCandidate,
  CreateRegistrationParams,
  UpdateRegistrationParams,
  RegistrationEntry,
  RegistrationEventInfo,
  AdminEntryDetail,
  AdminEntryUpdate,
  IdentityCandidate,
  IdentityCandidateKind,
  NameSource,
  NameSuggestion,
  FencingClub,
  ConfirmIdentityParams,
  IdentityProposal,
  FtlExportEvent,
  EntryRank,
  RevenueReportRaw,
  ActualRevenueReportRaw,
} from './types'
import type { ExportEntryRow, RosterRow } from './ftlSeedExport'

let client: SupabaseClient | null = null

/** A stored sign-in session of this project: only an admin has one (ADR-004). */
function hasStoredSession(url: string): boolean {
  // The key that supabase-js gives its session: sb-<first label of the host>-auth-token.
  return localStorage.getItem(`sb-${new URL(url).hostname.split('.')[0]}-auth-token`) !== null
}

export function initClient(url: string, key: string): SupabaseClient {
  // ADR-126: the Telemetry module counts each request of an open form (the fetch
  // wrapper reads no body, guard G3) and writes its counts to the same project.
  // An admin session sends nothing (rule R7).
  client = createClient(url, key, { global: { fetch: telemetryFetch((input, init) => fetch(input, init)) } })
  configureTelemetry({ url, key, isAdmin: () => hasStoredSession(url) })
  return client
}

export function getClient(): SupabaseClient {
  if (!client) throw new Error('Supabase client not initialized. Call initClient first.')
  return client
}

// Testing-only seam: allows vitest to inject a mocked client without spinning
// up createClient(). Not exported to runtime callers (treat as internal).
export function _setClientForTesting(c: SupabaseClient | null): void {
  client = c
}

export async function fetchSeasons(): Promise<Season[]> {
  const { data, error } = await getClient()
    .from('tbl_season')
    .select('id_season, txt_code, dt_start, dt_end, bool_active, enum_european_event_type, enum_ranking_publication')
    .order('dt_start', { ascending: false })
  if (error) throw error
  return data ?? []
}

// ADR-077 §7 — per-season child state for the SeasonManager promote button.
// A season is "childless" (promotable) iff none of its events has a tournament.
// Nested embed via the current (CERT) client; one round-trip.
export async function fetchSeasonChildState(): Promise<Record<string, boolean>> {
  const { data, error } = await getClient()
    .from('tbl_season')
    .select('txt_code, tbl_event(id_event, tbl_tournament(id_tournament))')
  if (error) throw error
  const out: Record<string, boolean> = {}
  for (const s of (data ?? []) as Array<{ txt_code: string; tbl_event?: Array<{ tbl_tournament?: unknown[] }> }>) {
    out[s.txt_code] = (s.tbl_event ?? []).some((e) => (e.tbl_tournament ?? []).length > 0)
  }
  return out
}

// ADR-077 §7 — season codes present on PROD, read with a transient PROD client
// (cross-env presence check for the promote/remove button state). Read-only.
export async function fetchProdSeasonCodes(prodUrl: string, prodKey: string): Promise<string[]> {
  const c = createClient(prodUrl, prodKey)
  const { data, error } = await c.from('tbl_season').select('txt_code')
  if (error) throw error
  return ((data ?? []) as Array<{ txt_code: string }>).map((r) => r.txt_code)
}

export async function fetchRankingPpw(
  weapon: WeaponType,
  gender: GenderType,
  category: AgeCategory,
  season?: number | null,
  rolling?: boolean,
): Promise<RankingPpwRow[]> {
  const params: Record<string, unknown> = {
    p_weapon: weapon,
    p_gender: gender,
    p_category: category,
  }
  if (season != null) params.p_season = season
  if (rolling) params.p_rolling = true
  const { data, error } = await getClient().rpc('fn_ranking_ppw', params)
  if (error) throw error
  return data ?? []
}

export async function fetchRankingKadra(
  weapon: WeaponType,
  gender: GenderType,
  category: AgeCategory,
  season?: number | null,
  rolling?: boolean,
): Promise<RankingKadraRow[]> {
  const params: Record<string, unknown> = {
    p_weapon: weapon,
    p_gender: gender,
    p_category: category,
  }
  if (season != null) params.p_season = season
  if (rolling) params.p_rolling = true
  const { data, error } = await getClient().rpc('fn_ranking_kadra', params)
  if (error) throw error
  return data ?? []
}

// SS26.UI (design step 7, ADR-098/ADR-101): the schema-v2 combined-view RPC.
// Replaces fetchRankingKadra as the frontend's RANKING-mode source — kept
// alongside it, not instead of it, since fn_ranking_kadra remains in the
// database as pgTAP's own parity oracle for fn_ranking_full and is not
// removed. Raises with "...historical ranking publication boundary" for a
// PPW_ONLY season; App.svelte never calls this for such a season (it forces
// PPW mode before any fetch), so that exception is not expected to surface
// here in normal operation.
export async function fetchRankingFull(
  weapon: WeaponType,
  gender: GenderType,
  category: AgeCategory,
  season?: number | null,
  rolling?: boolean,
): Promise<RankingFullRow[]> {
  const params: Record<string, unknown> = {
    p_weapon: weapon,
    p_gender: gender,
    p_category: category,
  }
  if (season != null) params.p_season = season
  if (rolling) params.p_rolling = true
  const { data, error } = await getClient().rpc('fn_ranking_full', params)
  if (error) throw error
  return data ?? []
}

export async function fetchFencerScores(
  fencerId: number,
  seasonId: number,
  weapon: WeaponType,
  gender: GenderType,
): Promise<ScoreRow[]> {
  const { data, error } = await getClient()
    .from('vw_score')
    .select('*')
    .eq('id_fencer', fencerId)
    .eq('id_season', seasonId)
    .eq('enum_weapon', weapon)
    .eq('enum_gender', gender)
    .order('num_final_score', { ascending: false })
  if (error) throw error
  return data ?? []
}

export async function fetchFencerScoresRolling(
  fencerId: number,
  weapon: WeaponType,
  gender: GenderType,
  category: AgeCategory,
  season?: number | null,
): Promise<ScoreRow[]> {
  const params: Record<string, unknown> = {
    p_fencer_id: fencerId,
    p_weapon: weapon,
    p_gender: gender,
    p_category: category,
  }
  if (season != null) params.p_season = season
  const { data, error } = await getClient().rpc('fn_fencer_scores_rolling', params)
  if (error) throw error
  return data ?? []
}

export async function fetchRankingRules(seasonId: number): Promise<RankingRules | null> {
  const { data, error } = await getClient()
    .from('tbl_scoring_config')
    .select('json_ranking_rules')
    .eq('id_season', seasonId)
    .single()
  if (error) return null
  return (data?.json_ranking_rules as RankingRules | null) ?? null
}

/**
 * The season's coefficient per tournament type, for the ranklist's season
 * rules (SR.API), from the public RPC the scoring table and the calculator
 * read. null when the call fails: the rules then leave the line out.
 */
export async function fetchSeasonCoefficients(seasonCode: string): Promise<Record<string, number> | null> {
  const { data, error } = await getClient().rpc('fn_public_scoring_params', {
    p_season_code: seasonCode,
  })
  if (error || !Array.isArray(data)) return null
  const coefficients: Record<string, number> = {}
  for (const row of data as { type_code: string, multiplier: number | string }[]) {
    coefficients[row.type_code] = Number(row.multiplier)
  }
  return coefficients
}

export async function fetchCalendarEvents(seasonId: number): Promise<CalendarEvent[]> {
  const { data, error } = await getClient()
    .from('vw_calendar')
    .select('*')
    .eq('id_season', seasonId)
    .order('dt_start', { ascending: true })
  if (error) throw error
  return data ?? []
}

/**
 * Every season's calendar events, for the barrel (ADR-084 §4).
 *
 * The drum rolls back to the start of history with no season clamp, so the
 * single-season `fetchCalendarEvents` cannot feed it. Ordering is by date here,
 * but `buildMonths` re-sorts defensively (CQ.2) — do not rely on it.
 */
export async function fetchAllCalendarEvents(): Promise<CalendarEvent[]> {
  const { data, error } = await getClient()
    .from('vw_calendar')
    .select('*')
    .order('dt_start', { ascending: true })
  if (error) throw error
  return data ?? []
}

// N13.4 — admin saves a per-event source skip/process override from the accordion.
export async function setEventSourceOverride(
  eventId: number,
  overrides: { skip?: string[]; process?: string[] },
): Promise<void> {
  const { error } = await getClient().rpc('fn_set_event_source_override', {
    p_event_id: eventId,
    p_overrides: overrides,
  })
  if (error) throw error
}

// N13.6 — dispatch the NEW-pipeline from-URL re-ingest (keep-rule + saved overrides).
export async function reingestEvent(
  eventCode: string,
  seasonEndYear: number,
): Promise<DispatchResult> {
  return requestDispatch('ingest-event.yml', {
    event_code: eventCode,
    season_end_year: String(seasonEndYear),
    target: 'cert',
  })
}

export async function fetchPriorSeasonEvents(seasonIds: number[]): Promise<CalendarEvent[]> {
  if (seasonIds.length === 0) return []
  const { data, error } = await getClient()
    .from('vw_calendar')
    .select('*')
    .in('id_season', seasonIds)
    .order('txt_code', { ascending: true })
  if (error) throw error
  return data ?? []
}

export async function fetchTournamentDetail(
  tournamentId: number,
): Promise<TournamentDetail | null> {
  const { data, error } = await getClient()
    .from('tbl_tournament')
    .select('url_results')
    .eq('id_tournament', tournamentId)
    .single()
  if (error) return null

  const { data: eventData } = await getClient()
    .from('tbl_tournament')
    .select('id_event')
    .eq('id_tournament', tournamentId)
    .single()

  let txt_location: string | null = null
  if (eventData?.id_event) {
    const { data: ev } = await getClient()
      .from('tbl_event')
      .select('txt_location')
      .eq('id_event', eventData.id_event)
      .single()
    txt_location = ev?.txt_location ?? null
  }

  return { url_results: data?.url_results ?? null, txt_location }
}

export async function fetchScoringConfig(seasonId: number): Promise<ScoringConfig | null> {
  const client = getClient()
  const { data, error } = await client.rpc('fn_export_scoring_config', {
    p_id_season: seasonId,
  })
  if (error) return null
  if (!data) return null
  // Phase 3 (ADR-045): merge the season's carry-over engine into the returned
  // config so ScoringConfigEditor's dropdown reflects the live tbl_season value.
  // The engine is not part of fn_export_scoring_config's payload (it lives on
  // tbl_season, not tbl_scoring_config).
  const { data: seasonRow } = await client
    .from('tbl_season')
    .select('enum_carryover_engine')
    .eq('id_season', seasonId)
    .single()
  const engine = (seasonRow as { enum_carryover_engine?: string } | null)?.enum_carryover_engine
  return { ...(data as ScoringConfig), carryover_engine: engine as ScoringConfig['carryover_engine'] }
}

// SS26.LOCK.01/§05: released scoring-engine codes for ScoringConfigEditor's
// engine selectors. Fetched once (called from App.svelte at admin-view mount),
// never hardcoded — a third released engine then needs no frontend redeploy.
// tbl_scoring_engine has a plain "Public read" RLS policy (20260919000005),
// matching every other reference/lookup table in this codebase.
//
// select('*') rather than a column list, deliberately: the release deploys the
// pages BEFORE it migrates PROD, so for a few minutes this build talks to a
// database without txt_joined_bracket_module (ADR-103 §4). Naming that column
// would fail the whole query and empty every engine selector; '*' returns the
// row either way, and the card then shows no module until the migration lands.
export async function fetchScoringEngines(): Promise<ScoringEngineOption[]> {
  const { data, error } = await getClient()
    .from('tbl_scoring_engine')
    .select('*')
    .eq('bool_active', true)
    .order('id_engine')
  if (error || !data) return []
  return (data as { txt_code: string, txt_label: string, txt_joined_bracket_module?: string | null }[]).map((row) => ({
    code: row.txt_code,
    label: row.txt_label,
    module: row.txt_joined_bracket_module ?? null,
  }))
}

export async function saveScoringConfig(config: Record<string, unknown>): Promise<void> {
  const { error } = await getClient().rpc('fn_import_scoring_config', {
    p_config: config,
  })
  if (error) throw error
}

// Phase 3 (ADR-045): patch tbl_season.enum_carryover_engine in isolation. Used
// by App.svelte's scoring-save handler to flip the engine without going through
// fn_update_season (which doesn't carry an engine param). Direct PostgREST
// PATCH on the table — RLS allows authenticated writes per existing policy.
export async function updateSeasonCarryoverEngine(seasonId: number, engine: string): Promise<void> {
  const { error } = await getClient()
    .from('tbl_season')
    .update({ enum_carryover_engine: engine })
    .eq('id_season', seasonId)
  if (error) throw error
}

// Phase 3 (ADR-044): patch tbl_season's carry-over fields directly. Same
// rationale as updateSeasonCarryoverEngine — fn_update_season is a 4-arg RPC
// we don't want to widen for these admin-form additions.
// Part 2 (ADR-044 amend): carryover-days dropped from the UI — it fed only the
// inactive EVENT_FK_MATCHING engine. The int_carryover_days column stays on disk
// (default 366); only enum_european_event_type is now writable here.
export async function updateSeasonCarryoverFields(
  seasonId: number,
  europeanType: EuropeanEventType,
): Promise<void> {
  const { error } = await getClient()
    .from('tbl_season')
    .update({
      enum_european_event_type: europeanType,
    })
    .eq('id_season', seasonId)
  if (error) throw error
}

export async function createSeason(code: string, dtStart: string, dtEnd: string): Promise<number> {
  const { data, error } = await getClient().rpc('fn_create_season', {
    p_code: code,
    p_dt_start: dtStart,
    p_dt_end: dtEnd,
  })
  if (error) throw error
  return data as number
}

export async function updateSeason(id: number, code: string, dtStart: string, dtEnd: string): Promise<void> {
  const { error } = await getClient().rpc('fn_update_season', {
    p_id: id,
    p_code: code,
    p_dt_start: dtStart,
    p_dt_end: dtEnd,
  })
  if (error) throw error
}

export async function deleteSeason(id: number): Promise<void> {
  const { error } = await getClient().rpc('fn_delete_season', { p_id: id })
  if (error) throw error
}

// ============================================================================
// Phase 3 — season-init wizard RPCs (ADR-044)
// ============================================================================

// Wizard step 2 calls this to pre-fill ScoringConfigEditor with the prior
// season's config. Returns NULL if no chronological prior exists (first-ever
// season) — the wizard then keeps ScoringConfigEditor's static defaults.
export async function copyPriorScoringConfig(dtStart: string): Promise<ScoringConfig | null> {
  const { data, error } = await getClient().rpc('fn_copy_prior_scoring_config', {
    p_dt_start: dtStart,
  })
  if (error) throw error
  return (data as ScoringConfig | null) ?? null
}

// The wizard's atomic commit (✓ Utwórz). Backend wraps season insert + scoring
// config overwrite + skeleton init in one transaction; any failure rolls
// everything back so partial state never persists.
export async function createSeasonWithSkeletons(payload: {
  code: string
  dt_start: string
  dt_end: string
  carryover_days: number
  european_type: EuropeanEventType
  carryover_engine: CarryoverEngine
  scoring_config: ScoringConfig
  show_evf: boolean
}): Promise<CreateSeasonWithSkeletonsResult> {
  const { data, error } = await getClient().rpc('fn_create_season_with_skeletons', {
    p_code: payload.code,
    p_dt_start: payload.dt_start,
    p_dt_end: payload.dt_end,
    p_carryover_days: payload.carryover_days,
    p_european_type: payload.european_type,
    p_carryover_engine: payload.carryover_engine,
    p_scoring_config: payload.scoring_config as unknown as Record<string, unknown>,
    p_show_evf: payload.show_evf,
  })
  if (error) throw error
  // RPC returns a single-row TABLE; PostgREST surfaces it as an array.
  const row = Array.isArray(data) ? data[0] : data
  return row as CreateSeasonWithSkeletonsResult
}

// EDIT form's "↶ Cofnij całość" link. Backend refuses if any skeleton has
// advanced past CREATED; otherwise deletes children → events → scoring_config
// → season in a single transaction.
export async function revertSeasonInit(seasonId: number): Promise<void> {
  const { error } = await getClient().rpc('fn_revert_season_init', {
    p_id_season: seasonId,
  })
  if (error) throw error
}

// ===========================================================================
// Phase 2 (ADR-079) — event self-registration public client
// ===========================================================================

// Exact-tuple identity match — the COMPLETE form-side router (ADR-079 §2 impl
// note). An exact (surname, first, BY) hit returns the fencer id → Path A
// (skip email); any miss returns null → the caller routes to the email-verify
// path. The form does NO fuzzy matching: Paths B/C/D are reconciled at
// ingestion by the existing Python find_best_match, never from the browser.
export async function matchRegistrationFencer(
  surname: string,
  firstName: string,
  birthYear: number,
): Promise<number | null> {
  const { data, error } = await getClient().rpc('fn_match_registration_fencer', {
    p_surname: surname,
    p_first_name: firstName,
    p_birth_year: birthYear,
  })
  if (error) throw error
  return (data as number | null) ?? null
}

// The near-miss lookup, called ONLY when matchRegistrationFencer above has
// already missed. That ordering is deliberate and load-bearing: the exact
// matcher keeps serving the registrations that resolve cleanly — 36 of PPW1's
// 43 on PROD — with the same call, the same result and no extra round trip, so
// the path that already works is not disturbed by the path that fixes the rest.
//
// Scans tbl_fencer by NAME rather than by tuple, so unlike the exact matcher it
// can see fencers whose birth year we never recorded. Returns EVERY candidate:
// where two people share a name (MŁYNEK Janusz 1951 with 19 results beside
// MŁYNEK Janusz 1984), picking one of them in software is exactly the
// unrecoverable mistake this design refuses to make.
export async function fetchIdentityCandidates(
  surname: string,
  firstName: string,
  birthYear: number,
): Promise<IdentityCandidate[]> {
  const { data, error } = await getClient().rpc('fn_registration_identity_candidates', {
    p_surname: surname,
    p_first_name: firstName,
    p_birth_year: birthYear,
  })
  if (error) throw error
  return ((data ?? []) as RawIdentityCandidate[]).map((r) => ({
    idFencer: r.id_fencer,
    surname: r.txt_surname,
    firstName: r.txt_first_name,
    birthYear: r.int_birth_year,
    birthYearEstimated: r.bool_birth_year_estimated,
    kind: r.enum_kind,
  }))
}

// FR-167 — two yes/no answers about a newcomer's typed name, from the known
// given names (the EVF ranking's and our fencer table's). A visitor never
// reads either list; fn_registration_name_check answers only these two.
export interface RegistrationNameCheck {
  surnameIsGivenName: boolean
  givenNameKnown: boolean
}

export async function checkRegistrationName(surname: string, firstName: string): Promise<RegistrationNameCheck> {
  const { data, error } = await getClient().rpc('fn_registration_name_check', {
    p_surname: surname,
    p_first_name: firstName,
  })
  if (error) throw error
  const row = ((data ?? []) as { bool_surname_is_given_name: boolean; bool_given_name_known: boolean }[])[0]
  return {
    surnameIsGivenName: row?.bool_surname_is_given_name ?? false,
    givenNameKnown: row?.bool_given_name_known ?? true,
  }
}

// FR-173 — the name list under SURNAME: at most 8 people for two or more typed
// letters, filtered in the database (fn_registration_name_suggestions), so a
// visitor never receives the whole list. No birth year, no id (pgTAP RFAC.10).
export async function fetchNameSuggestions(eventId: number, typed: string): Promise<NameSuggestion[]> {
  const { data, error } = await getClient().rpc('fn_registration_name_suggestions', {
    p_id_event: eventId,
    p_typed: typed,
  })
  if (error) throw error
  return ((data ?? []) as RawNameSuggestion[]).map((r) => ({
    surname: r.txt_surname,
    firstName: r.txt_first_name,
    gender: r.enum_gender,
    country: r.txt_country,
    vcat: r.enum_age_category,
    club: r.txt_club,
    clubId: r.id_club,
    source: r.txt_source,
    entered: r.bool_entered,
  }))
}

// FR-173 — records how a new entry's name arrived, after the entry is saved,
// authorised by that entry's own edit handle (pgTAP RFAC.12).
export async function setRegistrationNameSource(
  idRegistration: number,
  editToken: string,
  source: NameSource | 'TYPED',
): Promise<void> {
  const { error } = await getClient().rpc('fn_set_registration_name_source', {
    p_id_registration: idRegistration,
    p_edit_token: editToken,
    p_source: source,
  })
  if (error) throw error
}

interface RawNameSuggestion {
  txt_surname: string
  txt_first_name: string
  enum_gender: GenderType
  txt_country: string | null
  enum_age_category: string | null
  txt_club: string | null
  txt_source: NameSource
  bool_entered: boolean
  id_club: number | null
}

// FR-199 — the club list under the club box: at most 8 clubs of the club table
// for two or more typed letters, filtered in the database
// (fn_fencing_club_suggestions), so a visitor never receives the whole table.
// The clubs of the form's country come first.
export async function fetchClubSuggestions(typed: string, country: string): Promise<FencingClub[]> {
  const { data, error } = await getClient().rpc('fn_fencing_club_suggestions', {
    p_typed: typed,
    p_country: country === '' ? null : country,
  })
  if (error) throw error
  return ((data ?? []) as RawFencingClub[]).map((r) => ({
    id: r.id_club,
    shortName: r.txt_short_name,
    longName: r.txt_long_name,
    shortNameLatin: r.txt_short_name_latin,
    longNameLatin: r.txt_long_name_latin,
    town: r.txt_town,
    country: r.txt_country,
  }))
}

interface RawFencingClub {
  id_club: number
  txt_short_name: string
  txt_long_name: string | null
  txt_short_name_latin: string | null
  txt_long_name_latin: string | null
  txt_town: string | null
  txt_country: string
}

interface RawIdentityCandidate {
  id_fencer: number
  txt_surname: string
  txt_first_name: string
  int_birth_year: number | null
  bool_birth_year_estimated: boolean
  enum_kind: IdentityCandidateKind
}

// Records the fencer's answer to the B or D prompt. Called AFTER the
// registration exists, because the write is authorised by that row's edit
// token — the caller must hold the handle for the row they just created, which
// is what keeps a master-data write out of reach of a passing visitor.
//
// ADOPT_DECLARED writes tbl_fencer, deliberately reversing ADR-079's
// read-only-birth-year invariant: a fencer's own declaration about their own
// birth year outranks a value we derived by scraping.
export async function confirmRegistrationIdentity(
  params: ConfirmIdentityParams,
): Promise<number> {
  const { data, error } = await getClient().rpc('fn_confirm_registration_identity', {
    p_id_registration: params.idRegistration,
    p_edit_token: params.editToken,
    p_id_fencer: params.idFencer,
    p_action: params.action,
  })
  if (error) throw error
  return data as number
}

// Pending birth-year proposals awaiting an administrator. Read directly rather
// than through an RPC: `authenticated` holds SELECT on the table and the RLS
// policy is the control, matching how every other admin projection here works.
// anon has no grant at all, so this is unreachable from the public bundle.
export async function fetchIdentityProposals(): Promise<IdentityProposal[]> {
  const { data, error } = await getClient()
    .from('tbl_registration_identity_override')
    .select('id_override, id_fencer, txt_surname, txt_first_name, int_birth_year_before, int_birth_year_after, ts_created')
    .eq('enum_status', 'PENDING')
    .order('ts_created', { ascending: true })
  if (error) throw error
  return ((data ?? []) as RawIdentityProposal[]).map((r) => ({
    idOverride: r.id_override,
    idFencer: r.id_fencer,
    surname: r.txt_surname,
    firstName: r.txt_first_name,
    birthYearBefore: r.int_birth_year_before,
    birthYearAfter: r.int_birth_year_after,
    tsCreated: r.ts_created,
  }))
}

interface RawIdentityProposal {
  id_override: number
  id_fencer: number
  txt_surname: string
  txt_first_name: string
  int_birth_year_before: number
  int_birth_year_after: number
  ts_created: string
}

// The two decisions. Both close the proposal, so neither can be applied twice;
// the server raises on a second call rather than silently repeating the write.
export async function applyIdentityOverride(idOverride: number): Promise<number> {
  const { data, error } = await getClient().rpc('fn_apply_identity_override', {
    p_id_override: idOverride,
  })
  if (error) throw error
  return data as number
}

export async function rejectIdentityOverride(idOverride: number): Promise<number> {
  const { data, error } = await getClient().rpc('fn_reject_identity_override', {
    p_id_override: idOverride,
  })
  if (error) throw error
  return data as number
}

// The sole public write path (FR-122). anon has no INSERT policy on
// tbl_registration; this SECURITY DEFINER RPC upserts on (id_event, id_fencer)
// and returns the new/updated registration id.
export async function createRegistration(params: CreateRegistrationParams): Promise<number> {
  const { data, error } = await getClient().rpc('fn_create_registration', {
    p_event: params.eventId,
    p_surname: params.surname,
    p_first_name: params.firstName,
    p_gender: params.gender,
    p_birth_year: params.birthYear,
    p_weapons: params.weapons,
    p_id_fencer: params.fencerId ?? null,
    p_email_hash: params.emailHash ?? null,
    p_consent_version: params.consentVersion ?? null,
    p_edit_token: params.editToken ?? null,
    p_country: params.country ?? null,
    // FR-199: the club of the club table. The page sends no club text.
    p_id_club: params.clubId ?? null,
  })
  if (error) throw error
  return data as number
}

// Correct a declaration already submitted (edit token, 2026-08-28). This is a
// different RPC from createRegistration on purpose: the create path dedupes an
// unmatched entrant BY the declared name and birth year, so changing either
// there reads as a different person and inserts a second row. Updating by
// primary key consults no arbiter, which is what makes a typo fixable.
export async function updateRegistration(params: UpdateRegistrationParams): Promise<number> {
  const { data, error } = await getClient().rpc('fn_update_registration', {
    p_id_registration: params.idRegistration,
    p_edit_token: params.editToken,
    p_surname: params.surname,
    p_first_name: params.firstName,
    p_gender: params.gender,
    p_birth_year: params.birthYear,
    p_weapons: params.weapons,
    p_country: params.country ?? null,
    // FR-199: set as given; no club removes the club of the entry.
    p_id_club: params.clubId ?? null,
  })
  if (error) throw error
  return data as number
}
// Public roster (FR-123) — every declared registration for the event, no
// payment gate, no birth year / club (the view enforces that projection).
export async function fetchEntryList(eventId: number): Promise<RegistrationEntry[]> {
  const { data, error } = await getClient()
    .from('vw_registration_entry_list')
    .select('*')
    .eq('id_event', eventId)
    .order('id_registration', { ascending: true })
  if (error) throw error
  return (data ?? []) as RegistrationEntry[]
}

// FR-175 — each start's place in the organiser's ranking, for the entry list.
// Empty for an event whose administrator has not ticked the box. A database
// that does not have the function yet (the page is published before PROD's
// migration is approved) answers an error: that reads as "no ranks", never as
// a broken list (ELRANK.07).
export async function fetchEntryRanks(eventId: number): Promise<EntryRank[]> {
  const { data, error } = await getClient().rpc('fn_registration_entry_ranks', { p_id_event: eventId })
  if (error) return []
  return (data ?? []) as EntryRank[]
}

// FR-175 — the administrator's switch, read and written like the event's status
// (updateEventStatus): the table's own policy lets only a signed-in
// administrator write (ELRANK.06, ELRANK.08).
export async function fetchEventShowSeed(id: number): Promise<boolean> {
  const { data, error } = await getClient()
    .from('tbl_event')
    .select('bool_show_seed')
    .eq('id_event', id)
    .maybeSingle()
  if (error || !data) return false
  return (data as { bool_show_seed: boolean }).bool_show_seed === true
}

export async function updateEventShowSeed(id: number, show: boolean): Promise<void> {
  const { error } = await getClient()
    .from('tbl_event')
    .update({ bool_show_seed: show })
    .eq('id_event', id)
  if (error) throw error
}

// FR-200 rev 5 — the switch of the event for short links, read and written like
// FR-175's switch: the table's own policy lets only a signed-in administrator
// write (SLINK.16). Per environment; the Short pages never read it (E4 A).
export async function fetchEventShortLinks(id: number): Promise<boolean> {
  const { data, error } = await getClient()
    .from('tbl_event')
    .select('bool_short_links')
    .eq('id_event', id)
    .maybeSingle()
  if (error || !data) return false
  return (data as { bool_short_links: boolean }).bool_short_links === true
}

export async function updateEventShortLinks(id: number, on: boolean): Promise<void> {
  const { error } = await getClient()
    .from('tbl_event')
    .update({ bool_short_links: on })
    .eq('id_event', id)
  if (error) throw error
}

// FR-176 — the event revenue forecast. The report is answered only to the
// holder of the event's live key, checked inside fn_event_revenue_report (the
// bundle is public, so a check here would be decoration). NULL, an error, or a
// database that does not have the function yet (the pages are published before
// PROD's migration) all read as „link not active”, never a broken page.
export async function fetchRevenueReport(eventId: number, token: string): Promise<RevenueReportRaw | null> {
  const { data, error } = await getClient().rpc('fn_event_revenue_report', { p_id_event: eventId, p_token: token })
  if (error || !data) return null
  return data as RevenueReportRaw
}

// FR-197 — the actual revenue report: the same key, checked inside
// fn_event_actual_revenue_report. NULL, an error or a database without the
// function yet: null, and the page shows the forecast only.
export async function fetchActualRevenueReport(eventId: number, token: string): Promise<ActualRevenueReportRaw | null> {
  const { data, error } = await getClient().rpc('fn_event_actual_revenue_report', { p_id_event: eventId, p_token: token })
  if (error || !data) return null
  return data as ActualRevenueReportRaw
}

// FR-197 (idea O4) — for a signed-in administrator: for each entry, the weapons
// of the participation list, "took part" or not. A visitor, an event with no
// list or an error: null, and the entry list shows no mark.
export async function fetchParticipationMarks(eventId: number): Promise<Map<number, Partial<Record<WeaponType, boolean>>> | null> {
  const { data, error } = await getClient().rpc('fn_entry_participation_marks', { p_id_event: eventId })
  if (error || !data) return null
  const marks = new Map<number, Partial<Record<WeaponType, boolean>>>()
  for (const m of data as { id_registration: number; weapon: WeaponType; took_part: boolean }[]) {
    const row = marks.get(m.id_registration) ?? {}
    row[m.weapon] = m.took_part
    marks.set(m.id_registration, row)
  }
  return marks
}

// The event's live report key, read by a signed-in administrator (the table's
// one policy; a visitor cannot read it). None or an error: null.
export async function fetchEventReportToken(eventId: number): Promise<string | null> {
  const { data, error } = await getClient()
    .from('tbl_event_report_token')
    .select('uuid_token')
    .eq('id_event', eventId)
    .is('ts_revoked', null)
    .maybeSingle()
  if (error || !data) return null
  return (data as { uuid_token: string }).uuid_token
}

// Creates the event's key, or replaces it (the old one stops working).
export async function issueEventReportToken(eventId: number): Promise<string> {
  const { data, error } = await getClient().rpc('fn_issue_event_report_token', { p_id_event: eventId })
  if (error) throw error
  return data as string
}

// FR-205 — the letter key of an event opens the Parts page of the invitation
// letter. A signed-in administrator reads the live key (the one policy of the
// table). None or an error: null.
export async function fetchEventLetterToken(eventId: number): Promise<string | null> {
  const { data, error } = await getClient()
    .from('tbl_event_letter_token')
    .select('uuid_token')
    .eq('id_event', eventId)
    .is('ts_revoked', null)
    .maybeSingle()
  if (error || !data) return null
  return (data as { uuid_token: string }).uuid_token
}

// Makes the letter key of the event, or replaces it (the old one stops).
export async function issueEventLetterToken(eventId: number): Promise<string> {
  const { data, error } = await getClient().rpc('fn_issue_event_letter_token', { p_id_event: eventId })
  if (error) throw error
  return data as string
}

// What the Parts page asks. Only the answer TRUE opens the page: an error, no
// answer and FALSE are all "no".
export async function checkEventLetterKey(eventId: number, key: string): Promise<boolean> {
  const { data, error } = await getClient().rpc('fn_event_letter_key_ok', { p_id_event: eventId, p_token: key })
  return !error && data === true
}

// FR-166 — an administrator removes one entry from the entry list. The table's
// one policy lets a signed-in administrator delete and refuses everyone else
// (pgTAP REGDEL.01–02). A delete that row security filters out does not raise:
// it answers success with zero rows. So the removal counts as done only when
// the database hands back the removed row; anything else throws, and the list
// keeps the row.
export async function deleteRegistration(id: number): Promise<void> {
  const { data, error } = await getClient()
    .from('tbl_registration')
    .delete()
    .eq('id_registration', id)
    .select('id_registration')
  if (error) throw error
  if (!data || data.length !== 1) throw new Error(`Registration ${id} was not removed`)
}

// FR-170 — a signed-in administrator edits an entry. Like the removal above it
// reads and writes tbl_registration directly, under the table's one policy:
// a signed-in administrator may read and update every row, a visitor sees none
// (pgTAP RFADM.09–12). The rules of the form hold because they are the table's
// own triggers: the name form, the roster's name for a linked entry, the
// season's year range and the country's code.

// The declared year, the club of the club table, country and link, with the
// linked fencer's roster year, in one request (D5).
export async function fetchAdminEntryDetails(eventId: number): Promise<AdminEntryDetail[]> {
  const { data, error } = await getClient()
    .from('tbl_registration')
    .select('id_registration, int_birth_year, id_club, txt_country, id_fencer, txt_name_source, tbl_fencer(int_birth_year), tbl_fencing_club(txt_short_name)')
    .eq('id_event', eventId)
  if (error) throw error
  type Row = Omit<AdminEntryDetail, 'roster_birth_year' | 'club_short_name'> & {
    tbl_fencer: { int_birth_year: number | null } | null
    tbl_fencing_club: { txt_short_name: string } | null
  }
  return ((data ?? []) as unknown as Row[]).map(({ tbl_fencer, tbl_fencing_club, ...r }) => ({
    ...r,
    club_short_name: tbl_fencing_club?.txt_short_name ?? null,
    roster_birth_year: tbl_fencer?.int_birth_year ?? null,
  }))
}

// One database function saves the entry and, for a linked entry, copies what
// this save changed (birth year, gender, country) to the roster in the same
// transaction (fn_update_registration_as_admin, pgTAP RFADM.16–22). Only the
// declared fields: never the link, the consent record or the edit token; a
// linked entry sends no name, because the roster's name is kept. The
// database's own error is thrown as it is, so the dialog can name the reason.
export async function updateRegistrationAsAdmin(id: number, u: AdminEntryUpdate): Promise<void> {
  const { error } = await getClient().rpc('fn_update_registration_as_admin', {
    p_id_registration: id,
    p_surname: u.surname ?? null,
    p_first_name: u.firstName ?? null,
    p_gender: u.gender,
    p_birth_year: u.birthYear,
    p_weapons: u.weapons,
    // FR-199: the function still has p_club, and the page sends no club text.
    p_club: null,
    p_country: u.country === '' ? null : u.country,
    p_id_club: u.clubId,
  })
  if (error) throw error
}

// The event's season's later year, for the dialog's year range (FR-168).
export async function fetchEventSeasonEndYear(eventId: number): Promise<number | null> {
  const { data, error } = await getClient()
    .from('vw_calendar')
    .select('txt_season_code')
    .eq('id_event', eventId)
    .maybeSingle()
  if (error || !data) return null
  const m = (data as { txt_season_code: string }).txt_season_code.match(/(\d{4})$/)
  return m ? parseInt(m[1], 10) : null
}

// P2.2 (D7) — the standalone registration page resolves its event by
// txt_code (from the ?event= URL param), not by id. anon-readable (vw_calendar
// already grants anon SELECT). Returns null on no-match/error so the caller
// can render a "wydarzenie nie znalezione" state instead of throwing.
export async function fetchEventForRegistration(code: string): Promise<RegistrationEventInfo | null> {
  const { data, error } = await getClient()
    .from('vw_calendar')
    // '*' rather than an explicit column list, deliberately: the Pages bundle is
    // published before deploy-prod is approved, so this query runs against a PROD
    // database that may not yet have the payment columns. Naming them there
    // returns 42703 and the page renders "event not found" for every fencer.
    .select('*')
    .eq('txt_code', code)
    .single()
  if (error) return null
  return (data as RegistrationEventInfo) ?? null
}

// ---------------------------------------------------------------------------
// The FTL export surface (migration 20260912000004/5).
//
// All three calls are gated on the same capability token, checked inside the
// functions rather than here: the bundle is public, so a check in this file
// would be decoration. An absent, unknown or revoked token returns no rows
// rather than raising, so a stale link renders an empty page instead of an
// error.
// ---------------------------------------------------------------------------

/** Events with entries that have not happened yet — the page's event picker. */
export async function fetchFtlExportEvents(token: string): Promise<FtlExportEvent[]> {
  const { data, error } = await getClient().rpc('fn_ftl_export_events', { p_token: token })
  if (error) throw error
  return (data ?? []) as FtlExportEvent[]
}

/**
 * The public seed projection. One row per registration × declared weapon,
 * carrying the canonical-name inputs, the sub-ranking key and the resolved seed
 * position — and deliberately no birth year, fencer id or edit token, so this
 * call is safe from a page holding only the anon key.
 */
export async function fetchFtlExportEntries(
  idEvent: number,
  token: string,
): Promise<ExportEntryRow[]> {
  const { data, error } = await getClient().rpc('fn_ftl_export_entries', {
    p_id_event: idEvent,
    p_token: token,
  })
  if (error) throw error
  return (data ?? []) as ExportEntryRow[]
}

/** The organizer's pick-list for one weapon, already suppressed and ordered. */
export async function fetchFtlRoster(
  idEvent: number,
  weapon: string,
  token: string,
): Promise<RosterRow[]> {
  const { data, error } = await getClient().rpc('fn_ftl_roster', {
    p_id_event: idEvent,
    p_weapon: weapon,
    p_token: token,
  })
  if (error) throw error
  return (data ?? []) as RosterRow[]
}

export async function fetchOrganizers(): Promise<Organizer[]> {
  const { data, error } = await getClient()
    .from('tbl_organizer')
    .select('id_organizer, txt_code, txt_name')
    .order('txt_name')
  if (error) throw error
  return data ?? []
}

export async function createEvent(params: CreateEventParams): Promise<number> {
  const { data, error } = await getClient().rpc('fn_create_event', {
    p_code: params.code,
    p_name: params.name,
    p_id_season: params.seasonId,
    p_id_organizer: params.organizerId,
    p_location: params.location ?? null,
    p_dt_start: params.dtStart ?? null,
    p_dt_end: params.dtEnd ?? null,
    p_url_event: params.urlEvent ?? null,
    p_country: params.country ?? null,
    p_venue_address: params.venueAddress ?? null,
    p_invitation: params.invitation ?? null,
    p_entry_fee: params.entryFee ?? null,
    p_entry_fee_currency: params.entryFeeCurrency ?? null,
    p_weapons: params.weapons ?? null,
    p_registration: params.registration ?? null,
    p_registration_deadline: params.registrationDeadline ?? null,
    p_url_event_2: params.urlEvent2 ?? null,
    p_url_event_3: params.urlEvent3 ?? null,
    p_url_event_4: params.urlEvent4 ?? null,
    p_url_event_5: params.urlEvent5 ?? null,
  })
  if (error) throw error
  return data as number
}

export async function updateEvent(id: number, params: UpdateEventParams): Promise<void> {
  const { error } = await getClient().rpc('fn_update_event', {
    p_id: id,
    p_name: params.name,
    p_location: params.location ?? null,
    p_dt_start: params.dtStart ?? null,
    p_dt_end: params.dtEnd ?? null,
    p_url_event: params.urlEvent ?? null,
    p_country: params.country ?? null,
    p_venue_address: params.venueAddress ?? null,
    p_invitation: params.invitation ?? null,
    p_entry_fee: params.entryFee ?? null,
    p_entry_fee_currency: params.entryFeeCurrency ?? null,
    p_id_organizer: params.organizerId ?? null,
    p_weapons: params.weapons ?? null,
    p_registration: params.registration ?? null,
    p_registration_deadline: params.registrationDeadline ?? null,
    p_url_event_2: params.urlEvent2 ?? null,
    p_url_event_3: params.urlEvent3 ?? null,
    p_url_event_4: params.urlEvent4 ?? null,
    p_url_event_5: params.urlEvent5 ?? null,
    // Phase 3 (ADR-044) — fn_update_event v2 trailing params. NULL means
    // "leave unchanged" so legacy callers still see no change in behavior.
    p_code: params.code ?? null,
    p_id_prior_event: params.priorEventId ?? null,
    // P2.8 (ADR-079/080) — EventManager "Rejestracja SPWS" section.
    p_use_spws_registration: params.useSpwsRegistration ?? null,
    p_entry_fee_2w: params.entryFee2w ?? null,
    p_entry_fee_3w: params.entryFee3w ?? null,
    // ADR-079 amend — entry-list URL. `|| null` collapses '' → NULL (untick /
    // no SPWS registration) so the column is cleared, not stored as an empty
    // string that CalendarView would render as a link with an empty href.
    p_url_entry_list: params.urlEntryList || null,
    // p_txt_organizer_email is not sent: the column is retired and the RPC's
    // NULL default leaves it unchanged (ADR-080 amendment 2026-10-24).
    // Per-event payment override. '' clears it and falls the event back to its
    // organizer's account; undefined leaves whatever is stored untouched.
    p_payee: params.payee ?? null,
    p_iban: params.iban ?? null,
  })
  if (error) throw error
}

export async function updateEventStatus(id: number, status: string): Promise<void> {
  const { error } = await getClient()
    .from('tbl_event')
    .update({ enum_status: status })
    .eq('id_event', id)
  if (error) throw error
}

export async function deleteEventCascade(id: number): Promise<void> {
  const { error } = await getClient().rpc('fn_delete_event_cascade', { p_id: id })
  if (error) throw error
}

export async function fetchMatchCandidates(): Promise<MatchCandidate[]> {
  const { data, error } = await getClient()
    .from('vw_match_candidates')
    .select('*')
    .order('id_match', { ascending: false })
    .limit(200)
  if (error) throw error
  return (data ?? []) as MatchCandidate[]
}

export async function approveMatch(matchId: number, fencerId: number): Promise<void> {
  const { error } = await getClient().rpc('fn_approve_match', { p_match_id: matchId, p_fencer_id: fencerId })
  if (error) throw error
}

export async function dismissMatch(matchId: number, note?: string): Promise<void> {
  const { error } = await getClient().rpc('fn_dismiss_match', { p_match_id: matchId, p_note: note ?? null })
  if (error) throw error
}

export async function createFencerFromMatch(matchId: number, surname: string, firstName: string, birthYear?: number, gender?: GenderType, birthYearEstimated?: boolean): Promise<void> {
  const { error } = await getClient().rpc('fn_create_fencer_from_match', {
    p_match_id: matchId, p_surname: surname, p_first_name: firstName, p_birth_year: birthYear ?? null, p_gender: gender ?? null, p_birth_year_estimated: birthYearEstimated ?? true
  })
  if (error) throw error
}

export async function undismissMatch(matchId: number): Promise<void> {
  const { error } = await getClient().rpc('fn_undismiss_match', { p_match_id: matchId })
  if (error) throw error
}

export async function fetchAllFencers(): Promise<FencerListItem[]> {
  const { data, error } = await getClient()
    .from('tbl_fencer')
    .select('id_fencer, txt_surname, txt_first_name, int_birth_year, txt_club, enum_gender, bool_birth_year_estimated, txt_nationality')
    .order('txt_surname')
  if (error) throw error
  return data ?? []
}

export async function fetchFencerTournamentHistory(fencerId: number): Promise<FencerTournamentRow[]> {
  const { data, error } = await getClient()
    .from('vw_score')
    .select('id_result, txt_tournament_code, txt_tournament_name, dt_tournament, enum_type, enum_weapon, enum_gender, enum_age_category, int_place, num_final_score, int_participant_count, txt_season_code, txt_location')
    .eq('id_fencer', fencerId)
    .order('dt_tournament', { ascending: false })
  if (error) throw error
  return data ?? []
}

export async function updateFencerBirthYear(fencerId: number, birthYear: number, estimated: boolean): Promise<void> {
  const { error } = await getClient().rpc('fn_update_fencer_birth_year', {
    p_fencer_id: fencerId, p_birth_year: birthYear, p_estimated: estimated
  })
  if (error) throw error
}

export async function updateFencerGender(fencerId: number, gender: GenderType): Promise<void> {
  const { error } = await getClient().rpc('fn_update_fencer_gender', {
    p_fencer_id: fencerId, p_gender: gender
  })
  if (error) throw error
}

// ---------------------------------------------------------------------------
// ADR-129 release 2: the Admin view "Fencers" (the sheet approved on 15 Dec 2026)
// ---------------------------------------------------------------------------

/** S2: the fencers that a finished ingest made (the run records; none on PROD). */
export interface FencerMadeByIngest {
  id_fencer: number
  txt_event_code: string
  dt_made: string
  /** Release 3 (R10): PROD does not have him yet. */
  bool_waits?: boolean
  jsonb_results?: { category: string; weapon: string; place: number | null }[]
}

export async function fetchFencersMadeByIngest(): Promise<FencerMadeByIngest[]> {
  const { data, error } = await getClient().rpc('fn_fencers_made_by_ingest')
  if (error) throw error
  return data ?? []
}

/** S2: the registrations with a link to the fencer, and those with his name and no link. */
export async function fetchFencerRegistrations(fencerId: number): Promise<FencerRegistration[]> {
  const { data, error } = await getClient().rpc('fn_fencer_registrations', { p_id_fencer: fencerId })
  if (error) throw error
  return data ?? []
}

/** Q2 A: a new name; the database keeps the old name as an alias. */
export async function updateFencerName(fencerId: number, surname: string, firstName: string): Promise<void> {
  const { error } = await getClient().rpc('fn_update_fencer_name', {
    p_id_fencer: fencerId, p_surname: surname, p_first_name: firstName,
  })
  if (error) throw error
}

/** S3: two entries become one. The database records the send to PROD. */
export async function adminMergeFencers(survivorId: number, duplicateId: number): Promise<void> {
  const { error } = await getClient().rpc('fn_admin_merge_fencers', { p_survivor: survivorId, p_duplicate: duplicateId })
  if (error) throw error
}

/** S3: the delete of a fencer that an ingest made. Returns the number of results that went. */
export async function deleteIngestFencer(fencerId: number): Promise<number> {
  const { data, error } = await getClient().rpc('fn_delete_ingest_fencer', { p_id_fencer: fencerId })
  if (error) throw error
  return (data as number) ?? 0
}

/** Q1 A: the kept delete decisions. */
export async function fetchDeletedFencers(): Promise<DeletedFencer[]> {
  const { data, error } = await getClient().rpc('fn_deleted_fencers')
  if (error) throw error
  return data ?? []
}

/** Q1 A: take a delete back. The database records the send to PROD. */
export async function allowDeletedFencer(idDeleted: number): Promise<void> {
  const { error } = await getClient().rpc('fn_allow_deleted_fencer', { p_id_fencer_deleted: idDeleted })
  if (error) throw error
}

/** S4: the last send of each fencer to PROD. */
export async function fetchFencerSendStates(): Promise<(FencerSendState & { id_fencer: number; jsonb_payload: Record<string, unknown> })[]> {
  const { data, error } = await getClient().rpc('fn_fencer_send_states')
  if (error) throw error
  return data ?? []
}

/** D13 A: record a save of the fencer for "fencer to PROD". The database
 *  writes the action and the payload; the page gives only the id. */
export async function recordFencerSave(fencerId: number): Promise<void> {
  const { error } = await getClient().rpc('fn_record_fencer_save', { p_id_fencer: fencerId })
  if (error) throw error
}

/** S4: start the recorded send again, with the action and the payload that
 *  the database recorded. */
export async function restartFencerSend(fencerId: number): Promise<void> {
  const { error } = await getClient().rpc('fn_fencer_send_again', { p_id_fencer: fencerId })
  if (error) throw error
}

/** S4: start the workflow "fencer to PROD" for the send that CERT recorded. */
export async function sendFencerToProd(fencerId: number): Promise<DispatchResult> {
  return requestDispatch('fencer-to-prod.yml', { id_fencer: String(fencerId) })
}

export async function fetchAllTournaments(eventIds: number[]): Promise<Tournament[]> {
  if (eventIds.length === 0) return []
  const { data, error } = await getClient()
    .from('tbl_tournament')
    .select('*')
    .in('id_event', eventIds)
    .order('dt_tournament')
  if (error) throw error
  return data ?? []
}

export async function fetchTournaments(eventId: number): Promise<Tournament[]> {
  const { data, error } = await getClient()
    .from('tbl_tournament')
    .select('*')
    .eq('id_event', eventId)
    .order('dt_tournament')
  if (error) throw error
  return data ?? []
}

export async function createTournament(params: CreateTournamentParams): Promise<number> {
  const { data, error } = await getClient().rpc('fn_create_tournament', {
    p_id_event: params.idEvent,
    p_code: params.code,
    p_name: params.name,
    p_type: params.type,
    p_weapon: params.weapon,
    p_gender: params.gender,
    p_age_category: params.ageCategory,
    p_dt_tournament: params.dtTournament ?? null,
    p_participant_count: params.participantCount ?? null,
    p_url_results: params.urlResults ?? null,
  })
  if (error) throw error
  return data as number
}

export async function updateTournament(id: number, params: UpdateTournamentParams): Promise<void> {
  const { error } = await getClient().rpc('fn_update_tournament', {
    p_id: id,
    p_url_results: params.urlResults ?? null,
    p_import_status: params.importStatus ?? null,
    p_status_reason: params.statusReason ?? null,
    p_code: params.code ?? null,
  })
  if (error) throw error
}

export async function deleteTournamentCascade(id: number): Promise<void> {
  const { error } = await getClient().rpc('fn_delete_tournament_cascade', { p_id: id })
  if (error) throw error
}

export type DispatchResult =
  | { ok: true; workflow: string; inputs: Record<string, string>; runs_url: string }
  | { ok: false; code: string; message: string }

// ADR-041: Server-side workflow dispatch via Supabase Edge Function.
// The PAT lives only as a Supabase env secret in the function's runtime —
// never in the browser. The caller's session JWT is auto-attached by
// supabase-js; the function verifies it before reaching the handler.
export async function requestDispatch(
  workflow: string, inputs: Record<string, string>
): Promise<DispatchResult> {
  const { data, error } = await getClient().functions.invoke('dispatch-workflow', {
    body: { workflow, inputs },
  })
  if (error) {
    return { ok: false, code: 'invoke_error', message: error.message ?? String(error) }
  }
  return data as DispatchResult
}

export async function triggerGitHubWorkflow(
  pat: string, repo: string, workflow: string, inputs: Record<string, string>
): Promise<void> {
  const resp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`,
    {
      method: 'POST',
      headers: {
        Authorization: `token ${pat}`,
        Accept: 'application/vnd.github.v3+json',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ref: 'main', inputs }),
    },
  )
  if (!resp.ok) {
    const text = await resp.text()
    throw new Error(`GitHub Actions trigger failed (${resp.status}): ${text}`)
  }
}

// ===========================================================================
// Phase 4 (ADR-050) — Fencer alias management
// ===========================================================================

export async function listFencerAliases(): Promise<FencerWithAliases[]> {
  const { data, error } = await getClient().rpc('fn_list_fencer_aliases')
  if (error) throw new Error(`fn_list_fencer_aliases: ${error.message}`)
  return (data ?? []) as FencerWithAliases[]
}

export interface AliasTransferResult {
  alias: string
  from_fencer: number
  to_fencer: number
  results_moved: number
  tournaments_recomputed: number
}

export async function transferFencerAlias(
  fromFencer: number, toFencer: number, alias: string,
): Promise<AliasTransferResult> {
  const { data, error } = await getClient().rpc('fn_transfer_fencer_alias', {
    p_from_fencer: fromFencer,
    p_to_fencer: toFencer,
    p_alias: alias,
  })
  if (error) throw new Error(`fn_transfer_fencer_alias: ${error.message}`)
  return data as AliasTransferResult
}

export interface NewFencerData {
  txt_surname: string
  txt_first_name: string
  int_birth_year: number
  enum_gender: GenderType
  txt_nationality?: string
  txt_club?: string
}

export interface AliasSplitResult {
  new_fencer_id: number
  transfer_result: AliasTransferResult
}

export async function splitFencerFromAlias(
  fromFencer: number, alias: string, newFencerData: NewFencerData,
): Promise<AliasSplitResult> {
  const { data, error } = await getClient().rpc('fn_split_fencer_from_alias', {
    p_from_fencer: fromFencer,
    p_alias: alias,
    p_new_fencer_data: newFencerData,
  })
  if (error) throw new Error(`fn_split_fencer_from_alias: ${error.message}`)
  return data as AliasSplitResult
}

export interface AliasDiscardResult {
  alias: string
  fencer: number
  results_deleted: number
  tournaments_recomputed: number
}

export async function discardFencerAliasAndResults(
  fromFencer: number, alias: string,
): Promise<AliasDiscardResult> {
  const { data, error } = await getClient().rpc('fn_discard_fencer_alias_and_results', {
    p_from_fencer: fromFencer,
    p_alias: alias,
  })
  if (error) throw new Error(`fn_discard_fencer_alias_and_results: ${error.message}`)
  return data as AliasDiscardResult
}

// Phase 5 — operator clicks Keep ➜ alias is appended to
// json_user_confirmed_aliases so the staging verdict logic stops
// surfacing it as ❌ on subsequent runs.
export async function confirmFencerAlias(
  idFencer: number, alias: string,
): Promise<unknown> {
  const { data, error } = await getClient().rpc('fn_confirm_fencer_alias', {
    p_id_fencer: idFencer,
    p_alias: alias,
  })
  if (error) throw new Error(`fn_confirm_fencer_alias: ${error.message}`)
  return data
}

// ===========================================================================
// Phase 5.5 (ADR-058+059+061) — Verdict .md regen via dispatch-workflow
// ===========================================================================

export interface RegenStagingReportResult {
  ok?: boolean
  skipped?: 'local'
  runs_url?: string
}

// Dispatches regen-report.yml on CERT/PROD via the dispatch-workflow edge fn.
// On LOCAL (VITE_DEPLOY_ENV unset / empty / 'LOCAL'), this is a NO-OP per
// ADR-061 — the LOCAL operator continues to rerun phase5_report from shell
// after a triage session, which is the habit they have today. The function
// returns {skipped: 'local'} so the caller can render an informational
// step instead of a "regen complete" step.
export async function regenStagingReport(
  eventCode: string,
): Promise<RegenStagingReportResult> {
  const env = ((import.meta.env.VITE_DEPLOY_ENV ?? '') as string).toUpperCase()
  if (env !== 'CERT' && env !== 'PROD') {
    return { skipped: 'local' }
  }
  const target = env === 'PROD' ? 'prod' : 'cert'
  const { data, error } = await getClient().functions.invoke('dispatch-workflow', {
    body: {
      workflow: 'regen-report.yml',
      inputs: { event_code: eventCode, target },
    },
  })
  if (error) {
    throw new Error(`regenStagingReport: ${error.message ?? String(error)}`)
  }
  return data as RegenStagingReportResult
}

// The alias screen's line for one regen. A dispatch returns when GitHub accepts the
// start; regen-report.yml renders and sends the report afterwards and can still fail,
// so the line says it started (test 5.3.5).
export function regenStagingReportStep(
  eventCode: string,
  result: RegenStagingReportResult | null | undefined,
): string {
  return result?.skipped === 'local'
    ? `ℹ ${eventCode}/full.md regen skipped on LOCAL (rerun phase5_report from shell)`
    : `✓ ${eventCode}/full.md regeneration started · the report arrives on Telegram`
}
