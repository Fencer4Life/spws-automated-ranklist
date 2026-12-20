import type { ScoreMethod } from './scoring'

export type WeaponType = 'EPEE' | 'FOIL' | 'SABRE'
export type GenderType = 'M' | 'F'
export type AgeCategory = 'V0' | 'V1' | 'V2' | 'V3' | 'V4'
export type TournamentType = 'PPW' | 'MPW' | 'PEW' | 'MEW' | 'MSW' | 'PSW' | 'PPS' | 'MPS'
// The range of an engine that scored a result (enum_score_method, ADR-103).
// Defined beside the formula it names; re-exported so callers import types here.
export type { ScoreMethod }

export interface RankingBucket {
  types: string[]
  best?: number
  always?: boolean
}

export interface RankingRules {
  domestic: RankingBucket[]
  international: RankingBucket[]
  // From 2026/27 (ADR-103, FR-141): the types whose start brings a fencer into
  // the ranking. Older seasons store none.
  entry_types?: string[]
}
// SS26.UI (design step 7, ADR-101): renamed from 'PPW' | 'KADRA'. RANKING
// calls fn_ranking_full (schema v2, ADR-098); PPW is unchanged (fn_ranking_ppw).
export type RankingMode = 'PPW' | 'RANKING'
export type AppView = 'ranklist' | 'calendar' | 'admin_seasons' | 'admin_events' | 'admin_fencers' | 'admin_health'
// ADR-090 amendment 2026-10-03 (FR-148). On the association's WordPress pages
// every drawer entry is its own page, so the drawer marks one of four pages as
// current; the calculator and the points table are pages there, not app views.
export type SitePage = 'ranklist' | 'calendar' | 'calculator' | 'table'
// The addresses a WordPress page body gives the bar and the drawer
// (href-home, href-ranking, href-calendar, href-calculator, href-table).
export interface SiteLinks {
  home: string
  ranking: string
  calendar: string
  calculator: string
  table: string
}
export type FencerTab = 'identities' | 'birth_year_review' | 'aliases'

// Phase 4 (ADR-050) alias UI — vw_fencer_aliases shape.
// Phase 5.5 (ADR-058+059) extends with alias staging context + reviewed
// counts (migration 20260503000001). New fields are optional so older view
// versions don't break the type.
export interface FencerWithAliases {
  id_fencer: number
  txt_first_name: string
  txt_surname: string
  json_name_aliases: string[]
  json_revoked_aliases: string[]
  alias_count: number
  ts_last_alias_added: string | null
  // Phase 5.5 additions
  json_user_confirmed_aliases?: string[]
  int_unreviewed_alias_count?: number
  latest_category_hint?: string | null
  latest_season_end_year?: number | null
  // Phase 5.5 (5.18) — source-bracket V-cat + URL, used by Create-new-fencer
  // modal to pre-fill BY from the SOURCE bracket (not the misroute
  // destination) and link to FTL for verification.
  latest_source_category_hint?: string | null
  latest_source_bracket_url?: string | null
}

// Phase 5.5 (ADR-058+059) — payload for fn_split_fencer_from_alias.
export interface NewFencerData {
  txt_surname: string
  txt_first_name: string
  int_birth_year: number
  enum_gender: GenderType
}

// Phase 5.5 (ADR-050+058) — extended alias-RPC return shape (migration
// 20260503000002). id_tournaments + tournament_labels surface the cross-
// event cascade so the UI banner can list which tournaments were touched.
export interface AliasMutationResult {
  alias: string
  from_fencer: number
  to_fencer?: number
  new_fencer_id?: number
  results_moved?: number
  results_deleted?: number
  draft_results_moved?: number
  draft_results_deleted?: number
  tournaments_recomputed: number
  id_tournaments: number[]
  tournament_labels: string[]
  revoked?: boolean
  // For split: the transfer_result is nested
  transfer_result?: AliasMutationResult
}
export type BirthYearFilter = 'ALL' | 'NEW' | 'ESTIMATED' | 'MISSING' | 'CONFIRMED'
export type Environment = 'CERT' | 'PROD'

export interface Season {
  id_season: number
  txt_code: string
  dt_start: string
  dt_end: string
  bool_active: boolean
  // Phase 3 admin-editable fields. Optional in the runtime payload because
  // older seed exports / view rows may not surface them yet; UI gracefully
  // falls back to defaults (366 / null / EVENT_FK_MATCHING).
  int_carryover_days?: number
  enum_european_event_type?: EuropeanEventType
  enum_carryover_engine?: CarryoverEngine
  // SS26.UIHIST (design step 7, ADR-101/ADR-099): the season's permanent
  // publication capability. NOT NULL in the database — no optional marker,
  // unlike the Phase 3 fields above.
  enum_ranking_publication: 'PPW_ONLY' | 'FULL'
}

export interface RankingPpwRow {
  rank: number
  id_fencer: number
  fencer_name: string
  ppw_score: number
  mpw_score: number
  total_score: number
  bool_has_carryover?: boolean
}

export interface RankingKadraRow {
  rank: number
  id_fencer: number
  fencer_name: string
  ppw_total: number
  pew_total: number
  total_score: number
  bool_has_carryover?: boolean
}

// SS26.UI (design step 7, ADR-098/ADR-101): fn_ranking_full's row shape —
// replaces RankingKadraRow as the frontend's combined-view source. Kept
// alongside RankingKadraRow rather than replacing it: fn_ranking_kadra
// stays in the database as pgTAP's own parity oracle and is not removed.
export interface RankingFullRow {
  rank: number
  id_fencer: number
  fencer_name: string
  spws_total: number
  evf_plus_total: number
  total_score: number
  bool_has_carryover?: boolean
}

export interface ScoreRow {
  id_result: number
  id_fencer: number
  fencer_name: string
  int_birth_year: number | null
  id_tournament: number
  txt_tournament_code: string
  txt_tournament_name: string | null
  dt_tournament: string | null
  enum_type: TournamentType
  enum_weapon: WeaponType
  enum_gender: GenderType
  enum_age_category: AgeCategory
  int_participant_count: number | null
  num_multiplier: number | null
  int_place: number
  num_place_pts: number | null
  num_de_bonus: number | null
  num_podium_bonus: number | null
  num_final_score: number | null
  ts_points_calc: string | null
  id_season: number
  txt_season_code: string
  url_results: string | null
  txt_location: string | null
  bool_carried_over?: boolean
  txt_source_season_code?: string
  // ADR-103 (FR-140): the method that scored the result. NULL (or absent, on a
  // payload that predates the column) means it has not been scored.
  enum_score_method?: ScoreMethod | null
  // ADR-104 §6: EVF_JOINED's components, -1 under any other method. The
  // premium and the cap reduction are before the coefficient; d is the steps
  // from the youngest category of the bracket.
  num_joined_premium?: number | null
  num_cap_reduction?: number | null
  int_category_steps?: number | null
}

export interface TournamentDetail {
  url_results: string | null
  txt_location: string | null
}

export interface DrilldownContext {
  rank: number
  birthYear: number | null
  age: number | null
  category: AgeCategory
  totalScore: number
  ppwBestCount: number
  pewBestCount: number
}

export type EventStatus = 'CREATED' | 'PLANNED' | 'SCHEDULED' | 'CHANGED' | 'IN_PROGRESS' | 'SCORED' | 'COMPLETED' | 'CANCELLED'

export type CarryoverEngine = 'EVENT_FK_MATCHING' | 'EVENT_CODE_MATCHING'

// Ordered for display purposes (default first, legacy last). When a new engine
// is added to the SQL enum `enum_event_carryover_engine`, append it here too.
export const CARRYOVER_ENGINE_VALUES: CarryoverEngine[] = ['EVENT_FK_MATCHING', 'EVENT_CODE_MATCHING']

export type EuropeanEventType = 'IMEW' | 'DMEW' | null

export interface SkeletonByKind {
  PPW?: number
  PEW?: number
  MPW?: number
  MSW?: number
  IMEW?: number
  DMEW?: number
}

export interface InitSeasonResult {
  skeletons_created: number
  by_kind: SkeletonByKind
}

export interface CreateSeasonWithSkeletonsResult {
  id_season: number
  skeletons_created: number
}

export interface CalendarEvent {
  id_event: number
  txt_code: string
  txt_name: string
  id_season: number
  txt_season_code: string
  id_organizer: number | null
  txt_organizer_name: string | null
  /** The organizer's stable code — 'SPWS' | 'EVF' | 'FIE' | 'PZSz'.
   *  Prefer this over inferring the registry from txt_code: the prefix
   *  heuristic disagrees with the database on DMEW and IMEW, both of which
   *  are EVF's.
   *
   *  Optional, following txt_event_iban: every vw_calendar row carries it, but
   *  a CalendarEvent is also built by hand in demo mocks and fixtures. The card
   *  falls back to the code heuristic when it is absent. */
  txt_organizer_code?: string | null
  txt_location: string | null
  txt_country: string | null
  txt_venue_address: string | null
  url_invitation: string | null
  num_entry_fee: number | null
  txt_entry_fee_currency: string | null
  dt_start: string | null
  dt_end: string | null
  // ADR-077 amendment: the FIRST start date EVF published. Set on insert, never
  // updated, so dt_start differing from it means EVF moved the event. Drives the
  // "moved from" pill. Optional — older cached projections predate the column.
  dt_start_first_published?: string | null
  arr_weapons: WeaponType[]
  url_event: string | null
  enum_status: EventStatus
  num_tournaments: number
  bool_has_international: boolean
  url_registration: string | null
  dt_registration_deadline: string | null
  url_event_2: string | null
  url_event_3: string | null
  url_event_4: string | null
  url_event_5: string | null
  // Phase 3 (ADR-044) — carry-over picker FK: this event's previous-season
  // counterpart. Exposed by vw_calendar (migration 20260627000001) so the admin
  // form round-trips the saved link.
  id_prior_event?: number | null
  json_ingest_sources?: IngestSource[] | null
  json_source_overrides?: { skip?: string[]; process?: string[] } | null
  // P2.8 (ADR-079/080) — event self-registration admin toggle + fee tiers,
  // exposed by vw_calendar since migration 20260704000001. Optional: older
  // seed exports / view rows may predate them.
  bool_use_spws_registration?: boolean
  num_entry_fee_2w?: number | null
  num_entry_fee_3w?: number | null
  url_entry_list?: string | null
  // Payment account, resolved by vw_calendar: the event's own override where it
  // has one, else the organizer's default. txt_payment_source names which level
  // answered, so the admin UI states it rather than inferring it from whether a
  // field looks empty (migration 20260902000001).
  txt_payee?: string | null
  txt_iban?: string | null
  txt_payment_source?: 'EVENT' | 'ORGANIZER' | 'NONE'
  // The event's OWN override, distinct from the resolved pair above. The editor
  // must bind to these: binding to the resolved values would show the
  // organizer's account in the override fields and silently pin it to the event
  // on the next save.
  txt_event_payee?: string | null
  txt_event_iban?: string | null
}

// N13.4 — a discovered FTL round + the keep-rule's verdict, shown in the event accordion.
export interface IngestSource {
  name: string
  url: string | null
  weapon?: string | null
  gender?: string | null
  status: 'committed' | 'dropped' | 'skipped'
  reason?: string
  count?: number | null
  categories?: string[]
  committed_categories?: string[]
  duplicate_of?: { category: string; kept: string }[]
}

export interface ScoringConfig {
  season_code: string
  mp_value: number
  podium_gold: number
  podium_silver: number
  podium_bronze: number
  ppw_multiplier: number
  ppw_best_count: number
  ppw_total_rounds: number
  mpw_multiplier: number
  mpw_droppable: boolean
  pew_multiplier: number
  pew_best_count: number
  mew_multiplier: number
  mew_droppable: boolean
  msw_multiplier: number
  psw_multiplier: number
  // PZSz senior events (SS26 design §07). Optional: legacy configs predate
  // these two columns (COALESCE 1.0 server-side), and required fields would
  // break MOCK_CONFIG fixtures in ScoringConfigEditor.test.ts and
  // SeasonManagerWizard.test.ts as compile errors.
  pps_multiplier?: number
  mps_multiplier?: number
  min_participants_evf: number
  min_participants_ppw: number
  // Ranklist +EVF/Kadra toggle (default FALSE — SPWS lost the national-team
  // appointment privilege). Independent of the Calendar flag below.
  show_evf_toggle: boolean
  // Calendar +EVF toggle (default TRUE — the richer EVF + FIE calendar view).
  // ADR-044 amend: split from show_evf_toggle so the two surfaces are
  // independently configurable. Optional for legacy configs (COALESCE TRUE).
  show_evf_toggle_calendar?: boolean
  ranking_rules: RankingRules | null
  // Phase 3 — selected carry-over engine for the season. Lives on
  // tbl_season.enum_carryover_engine but is exposed alongside the scoring
  // config so the ScoringConfigEditor's engine dropdown can read/write it.
  // Optional because legacy seasons predate the field; default is FK.
  // Renamed from the bare `engine` (design step 7, ADR-101 SS26.CARRY): that
  // name was the last ambiguous carry-over alias in the frontend — the
  // database column, CarryoverEngine type and Admin selector variables were
  // already unambiguous.
  carryover_engine?: CarryoverEngine
  // SS26.LOCK/§05 (governance lock, 2026-09-19): server-authoritative lock
  // state, keyed off the season's first scored result, not a season date.
  // Optional for the same reason as pps_multiplier above — legacy configs
  // and MOCK_CONFIG fixtures predate these columns.
  scoring_admin_locked?: boolean
  scoring_locked_at?: string | null
  // tbl_scoring_engine.txt_code for the season's current id_scoring_engine —
  // distinct from `carryover_engine` above (ADR-045), never conflated. Since
  // ADR-103 it is the season DEFAULT: a type without its own engine uses it.
  engine_code?: string
  // ADR-103 §2: the resolved engine code of every tournament type. Exported
  // resolved, so an unchanged resend compares equal and pins nothing; the
  // server writes a type only when the sent code changes its resolved engine.
  type_engines?: Partial<Record<TournamentType, string>>
  // SS26.UIHIST (design step 7, ADR-098): the season's configured landing
  // view, read by the public ranklist page to pick its initial mode for a
  // FULL-publication season (a PPW_ONLY season always forces 'PPW' instead).
  default_ranking_mode?: 'PPW' | 'RANKING'
}

// One released row of tbl_scoring_engine, as the Admin scoring editor lists
// it. `module` is txt_joined_bracket_module (ADR-103 §4); absent while a
// deployed page still talks to a database without that column.
export interface ScoringEngineOption {
  code: string
  label: string
  module?: string | null
}

export type ImportStatus = 'PLANNED' | 'PENDING' | 'IMPORTED' | 'SCORED' | 'REJECTED'

export interface Tournament {
  id_tournament: number
  id_event: number
  txt_code: string
  txt_name: string | null
  enum_type: TournamentType
  enum_weapon: WeaponType
  enum_gender: GenderType
  enum_age_category: AgeCategory
  dt_tournament: string | null
  int_participant_count: number | null
  num_multiplier: number | null
  url_results: string | null
  enum_import_status: ImportStatus
  txt_import_status_reason: string | null
}

export interface CreateTournamentParams {
  idEvent: number
  code: string
  name: string
  type: TournamentType
  weapon: WeaponType
  gender: GenderType
  ageCategory: AgeCategory
  dtTournament?: string
  participantCount?: number
  urlResults?: string
}

export interface UpdateTournamentParams {
  code?: string
  urlResults?: string
  importStatus?: ImportStatus
  statusReason?: string
}

export interface Organizer {
  id_organizer: number
  txt_code: string
  txt_name: string
}

export interface CreateEventParams {
  code: string
  name: string
  seasonId: number
  organizerId: number
  location?: string
  dtStart?: string
  dtEnd?: string
  urlEvent?: string
  country?: string
  venueAddress?: string
  invitation?: string
  entryFee?: number
  entryFeeCurrency?: string
  weapons?: WeaponType[]
  registration?: string
  registrationDeadline?: string
  urlEvent2?: string | null
  urlEvent3?: string | null
  urlEvent4?: string | null
  urlEvent5?: string | null
}

export interface UpdateEventParams {
  name: string
  location?: string
  dtStart?: string
  dtEnd?: string
  urlEvent?: string | null
  country?: string
  venueAddress?: string
  invitation?: string
  entryFee?: number
  entryFeeCurrency?: string
  organizerId?: number
  weapons?: WeaponType[]
  registration?: string
  registrationDeadline?: string
  urlEvent2?: string | null
  urlEvent3?: string | null
  urlEvent4?: string | null
  urlEvent5?: string | null
  // Phase 3 (ADR-044): the v2 fn_update_event signature accepts these.
  // NULL on either means "leave unchanged" — matches organizerId semantics
  // and preserves backward-compat for callers still on the 19-arg shape.
  code?: string
  priorEventId?: number | null
  // P2.8 (ADR-079/080) — EventManager "Rejestracja SPWS" section. Undefined
  // means "leave unchanged" (fn_update_event's p_use_spws_registration/
  // p_entry_fee_2w/_3w default to NULL).
  useSpwsRegistration?: boolean
  entryFee2w?: number
  entryFee3w?: number
  // ADR-079 amend — entry-list URL, auto-derived alongside `registration`
  // (url_registration) when the SPWS-registration toggle is on. Direct-assign
  // in fn_update_event (value sets, null clears) — always sent with the form.
  urlEntryList?: string | null
  // Per-event payment override (migration 20260902000001). Empty string clears
  // it, so the event falls back to its organizer's default account.
  payee?: string
  iban?: string
}

export type MatchStatus = 'PENDING' | 'AUTO_MATCHED' | 'UNMATCHED' | 'APPROVED' | 'NEW_FENCER' | 'DISMISSED'

// Phase 2 (ADR-079) — event self-registration.
export interface UpdateRegistrationParams {
  idRegistration: number
  // The handle handed out by a successful submission. No public projection
  // returns it — id_registration alone cannot authorise an edit, since
  // vw_registration_entry_list publishes that column.
  editToken: string
  surname: string
  firstName: string
  gender: GenderType
  birthYear: number
  weapons: WeaponType[]
  // FR-199: the club of the entry, a club of the club table. Set directly by
  // fn_update_registration, not COALESCEd — an edit with no club removes the
  // club of the entry. Never published by vw_registration_entry_list, only by
  // the token-gated FTL export. The page sends no club text (rule R9).
  clubId?: number | null
  // FR-169: the declared fencing country (three-letter code). Omitted by an
  // old cached page; the database then keeps the stored one.
  country?: string | null
}

export interface CreateRegistrationParams {
  eventId: number
  surname: string
  firstName: string
  gender: GenderType
  birthYear: number
  weapons: WeaponType[]
  // Optional: an exact-tuple match (Path A) links the fencer; email hash is the
  // salted abuse-log token for the verified path. Both default null.
  fencerId?: number | null
  emailHash?: string | null
  // Client-generated edit handle, stored on the row. Re-submitting the declared
  // tuple rotates it to the new caller — that is how a returning fencer obtains
  // a usable handle. A caller omitting it never clears the stored one.
  editToken?: string | null
  // RODO-accept version stamp (D5) — the write happens at RODO-accept, so this
  // is always passed by the real flow; optional here for legacy callers.
  consentVersion?: string | null
  // FR-169: the declared fencing country (three-letter code); null stores none.
  country?: string | null
  // FR-199: the club of the entry, a club of the club table; optional. Never
  // published by vw_registration_entry_list, only by the token-gated FTL
  // export. The page sends no club text (rule R9).
  clubId?: number | null
}

// How a fencer already in tbl_fencer relates to what this registrant typed.
// Returned by fn_registration_identity_candidates, which CLASSIFIES and never
// decides — the six-rung resolution order lives in the form.
//   EXACT      — same name, same birth year. The fast path already found this.
//   SWAPPED    — surname and given name typed into each other's boxes.
//   BY_NULL    — same name, and we hold no birth year for them at all.
//   BY_DIFFERS — same name, but a different birth year than declared.
export type IdentityCandidateKind = 'EXACT' | 'SWAPPED' | 'BY_NULL' | 'BY_DIFFERS'

export interface IdentityCandidate {
  idFencer: number
  surname: string
  firstName: string
  // Null exactly when the kind is BY_NULL.
  birthYear: number | null
  birthYearEstimated: boolean
  kind: IdentityCandidateKind
}

// FR-173 — one person in the name list under the form's SURNAME box. Where the
// person comes from: our fencer table, the EVF ranking, or an earlier entry of
// someone on neither. Never a birth year and never an id: every person gives
// their own year, which is the only check on an entry.
export type NameSource = 'ROSTER' | 'EVF' | 'ENTRY'

// FR-199 — one club of the club table, as the club box shows it
// (fn_fencing_club_suggestions).
export interface FencingClub {
  id: number
  // The club value: the box shows it after a pick, and the seed files carry it.
  shortName: string
  // A guide in the list.
  longName: string | null
  // For a club whose source uses a different alphabet.
  shortNameLatin: string | null
  longNameLatin: string | null
  town: string | null
  // A fencing code.
  country: string
}

export interface NameSuggestion {
  surname: string
  firstName: string
  gender: GenderType
  // A fencing code, or null (EVF's OTH, or not known).
  country: string | null
  // 'V0'…'V4' in the event's season, or null when no year is held.
  vcat: string | null
  // FR-199: the club of the person's newest entry (its short name and its ID),
  // and only if that entry has the consent text of v1.5 or later.
  club: string | null
  clubId: number | null
  source: NameSource
  // Already entered in this event.
  entered: boolean
}

// The three answers on the D prompt, and the only actions
// fn_confirm_registration_identity accepts.
//   ADOPT_DECLARED   — "it is me, my year is right": corrects the MASTER row.
//   FIX_REGISTRATION — "it is me, I mistyped": corrects the REGISTRATION.
//   DIFFERENT_PERSON — writes nothing; identity is resolved at ingestion.
export type IdentityAction = 'ADOPT_DECLARED' | 'FIX_REGISTRATION' | 'DIFFERENT_PERSON'

// A request from a public registration to change an already-CONFIRMED birth
// year. The public can only ever create one of these — applying it is
// administrator-only (migration 20260912000003), because the action a fencer
// picks arrives as an ordinary parameter and the server cannot tell a button
// press from a crafted call.
//
// The declared name is carried on the proposal rather than joined from the
// registration: ADR-079 purges tbl_registration once results are ingested, so
// a join would lose the evidence exactly when somebody asks what happened.
export interface IdentityProposal {
  idOverride: number
  idFencer: number
  surname: string
  firstName: string
  birthYearBefore: number
  birthYearAfter: number
  tsCreated: string
}

export interface ConfirmIdentityParams {
  idRegistration: number
  // Same capability fn_update_registration requires. The server refuses the
  // write without it, so a caller who did not create this row cannot reach
  // tbl_fencer through it.
  editToken: string
  idFencer: number
  action: IdentityAction
}

// The subset of vw_calendar the standalone registration page needs to
// resolve `?event=<txt_code>` (P2.2, D7). Deliberately its own type rather
// than widening CalendarEvent here — the admin-facing bool_use_spws_
// registration/url_entry_list additions to CalendarEvent are P2.8 scope
// (Calendar integration), shipped alongside the admin toggle that writes them.
/**
 * One row of fn_ftl_export_events — an event with entries that has not happened
 * yet, for the FTL export page's picker. Public facts only: every field is
 * already served by vw_calendar or derivable from the public entry list.
 */
export interface FtlExportEvent {
  id_event: number
  txt_code: string
  txt_name: string
  txt_location: string | null
  dt_start: string | null
  int_registrations: number
}

export interface RegistrationEventInfo {
  id_event: number
  txt_code: string
  txt_name: string
  txt_season_code: string
  dt_start: string | null
  dt_end: string | null
  dt_registration_deadline: string | null
  arr_weapons: WeaponType[]
  num_entry_fee: number | null
  num_entry_fee_2w: number | null
  num_entry_fee_3w: number | null
  // Not every event is priced in złoty — EUR events exist. Null means the
  // association's home currency; see RegistrationForm's `currency`.
  txt_entry_fee_currency: string | null
  bool_use_spws_registration: boolean
  url_registration: string | null
  // Resolved server-side by vw_calendar: the event's own override where it has
  // one, otherwise the organizer's default. txt_payment_source says which level
  // answered ('EVENT' | 'ORGANIZER' | 'NONE') so the admin UI can state it
  // rather than infer it from whether a field looks empty.
  txt_payee: string | null
  txt_iban: string | null
  txt_payment_source: 'EVENT' | 'ORGANIZER' | 'NONE'
  // The place, as vw_calendar names it (FR-176's report head reads it).
  txt_location?: string | null
}

// A row of the public roster view (vw_registration_entry_list) — deliberately
// excludes birth year and club (GDPR minimisation, ADR-078). enum_age_category
// is DERIVED server-side via fn_age_category; null when the fencer is <30
// (not a veteran) since fn_age_category has no under-30 band.
export interface RegistrationEntry {
  id_registration: number
  id_event: number
  txt_surname: string
  txt_first_name: string
  enum_gender: GenderType
  arr_weapons: WeaponType[]
  enum_age_category: AgeCategory | null
  // FR-169: the declared fencing code; null for an entry made before it was asked.
  txt_country?: string | null
}

// FR-175 — one start (entry × weapon) with its place in the organiser's
// ranking (fn_registration_entry_ranks). Rows come only for an event whose
// administrator ticked "show the ranking place"; an unranked start has null
// rank and seed order. Never a birth year, points or a fencer id.
export interface EntryRank {
  id_registration: number
  enum_weapon: WeaponType
  enum_age_category: AgeCategory
  int_rank: number | null
  int_seed_order: number | null
  txt_ranking: 'EVF' | 'SPWS'
  ts_ranking_read: string | null
}

// FR-170 — what a signed-in administrator reads about an entry beyond the
// public list: the declared year, the club (FR-199: its ID and its short name)
// and the country, the link, and the linked fencer's roster year (null for a
// newcomer).
export interface AdminEntryDetail {
  id_registration: number
  int_birth_year: number
  id_club: number | null
  club_short_name: string | null
  txt_country: string | null
  id_fencer: number | null
  // FR-173: how the name arrived ('TYPED', 'ROSTER', 'EVF', 'ENTRY').
  txt_name_source: string
  roster_birth_year: number | null
}

// FR-170 — the declared fields an administrator saves. The names are left out
// for a linked entry, whose name is the roster's. No club or an empty country
// is stored as none.
export interface AdminEntryUpdate {
  surname?: string
  firstName?: string
  gender: GenderType
  birthYear: number
  weapons: WeaponType[]
  // FR-199: a club of the club table, or null.
  clubId: number | null
  country: string
}

export interface MatchCandidate {
  id_match: number
  id_result: number
  txt_scraped_name: string
  id_fencer: number | null
  txt_fencer_name: string | null
  num_confidence: number | null
  enum_status: MatchStatus
  txt_admin_note: string | null
  txt_tournament_code: string | null
  enum_type: TournamentType | null
  enum_tournament_gender: GenderType | null
  enum_fencer_gender: GenderType | null
}

export interface FencerListItem {
  id_fencer: number
  txt_surname: string
  txt_first_name: string
  int_birth_year: number | null
  txt_club: string | null
  enum_gender: GenderType | null
  bool_birth_year_estimated: boolean
  txt_nationality: string | null
}

// ADR-129 release 2: the Admin view "Fencers" (the sheet of 15 Dec 2026).
/** fn_fencer_registrations: a registration with a link to the fencer, or with his name and no link. */
export interface FencerRegistration {
  id_registration: number
  txt_event_code: string
  txt_surname: string
  txt_first_name: string
  enum_gender: string
  int_birth_year: number
  arr_weapons: string[] | null
  txt_country: string | null
  dt_created: string
  bool_linked: boolean
}

/** fn_fencer_send_states: the last send of a fencer of CERT to PROD. */
export interface FencerSendState {
  id_fencer?: number
  txt_action?: 'SAVE' | 'MERGE' | 'DELETE'
  txt_state: 'SENDING' | 'WRITTEN' | 'REFUSED'
  txt_reason: string | null
  ts_updated: string
}

/** fn_deleted_fencers: a kept delete decision (Q1 A). */
export interface DeletedFencer {
  id_fencer_deleted: number
  id_fencer: number
  txt_surname: string
  txt_first_name: string
  txt_event_code: string | null
  dt_deleted: string
}

export interface FencerTournamentRow {
  id_result: number
  txt_tournament_code: string
  txt_tournament_name: string | null
  dt_tournament: string | null
  enum_type: TournamentType
  enum_weapon: WeaponType
  enum_gender: GenderType
  enum_age_category: AgeCategory
  int_place: number
  num_final_score: number | null
  int_participant_count: number | null
  txt_season_code: string
  txt_location: string | null
}

export interface FencerCandidate {
  id_fencer: number
  txt_surname: string
  txt_first_name: string
  int_birth_year: number | null
  txt_club: string | null
  num_confidence: number
  bool_age_match: boolean
}

export interface Filters {
  season: number | null
  weapon: WeaponType
  gender: GenderType
  category: AgeCategory
  mode: RankingMode
}

// FR-176 — fn_event_revenue_report's JSON: the fees an event's entries declared,
// never a birth year, club, e-mail hash, edit token, country or fencer id.
// FR-197 — what fn_event_actual_revenue_report answers: the fees counted from
// the participation list of the event (FR-196), and four lists.
export interface ActualRevenueReportRaw {
  ts_generated: string
  currency: string
  fees: RevenueReportRaw['fees']
  has_list: boolean
  ts_list: string | null
  event_status: string
  fencers: {
    name: string
    country: string | null
    gender: GenderType | null
    category: AgeCategory | null
    weapons: WeaponType[]
    marks: Partial<Record<WeaponType, string | null>>
    num_fee: number | null
  }[]
  refunds: { name: string; weapons: WeaponType[]; num_declared: number | null; num_counted: number; num_refund: number | null }[]
  no_entry: { name: string; country: string | null; weapons: WeaponType[] }[]
  excluded: { name: string; country: string | null; weapon: WeaponType }[]
  scratched: { name: string; country: string | null; weapon: WeaponType; took_part: boolean }[]
}

export interface RevenueReportRaw {
  ts_generated: string
  currency: string
  fees: {
    '1': number | null
    '2': number | null
    '3': number | null
    fallback_2: boolean
    fallback_3: boolean
  }
  entries: {
    id_registration: number
    txt_surname: string
    txt_first_name: string
    enum_gender: GenderType
    enum_age_category: AgeCategory | null
    arr_weapons: WeaponType[]
    num_fee: number | null
  }[]
}
