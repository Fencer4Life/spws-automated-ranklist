// I140, Q6 B — mounts the administrator's event list with one invented event in
// each status, so the status dropdown of the event editor can be photographed
// outside the signed-in admin application. Copied into
// <checkout>/frontend/.sheet-harness/ by build_harness.sh and built there, once
// from the branch start and once from the branch. Data requests go to
// stub.local, answered by capture.cjs; nothing reaches a database.
// ?lang=en switches the labels to English (the default is Polish).
import { mount } from 'svelte'
import EventManager from '../src/components/EventManager.svelte'
import { initClient } from '../src/lib/api'
import { setLocale } from '../src/lib/locale.svelte'

initClient('http://stub.local', 'stub')
if (new URLSearchParams(location.search).get('lang') === 'en') setLocale('en')

const base = {
  id_season: 1, txt_season_code: 'SPWS-2026-2027', id_organizer: 1, txt_organizer_name: 'Klub (test)',
  txt_location: 'Łomianki', txt_country: 'Polska', txt_venue_address: 'Hala sportowa (test)',
  url_invitation: null, num_entry_fee: 200, num_entry_fee_2w: null, num_entry_fee_3w: null,
  txt_entry_fee_currency: 'PLN', dt_start: '2027-03-13', dt_end: '2027-03-14',
  arr_weapons: ['EPEE', 'FOIL', 'SABRE'], url_event: null, enum_status: 'PLANNED', num_tournaments: 0,
  bool_has_international: false, dt_registration_deadline: null, bool_use_spws_registration: false,
  url_registration: null, url_entry_list: null,
  url_event_2: null, url_event_3: null, url_event_4: null, url_event_5: null,
  txt_payee: null, txt_iban: null, txt_event_payee: null, txt_event_iban: null, txt_payment_source: 'NONE',
  id_prior_event: null,
}
// One row per case; capture.cjs opens the row with the same index.
export const CASES = [
  { status: 'PLANNED', dt_start: null, dt_end: null, name: 'PLANNED, no date' },
  { status: 'PLANNED', dt_start: '2027-03-13', dt_end: '2027-03-14', name: 'PLANNED, future date' },
  { status: 'IN_PROGRESS', dt_start: '2027-03-13', dt_end: '2027-03-14', name: 'IN_PROGRESS' },
  { status: 'SCORED', dt_start: '2027-03-13', dt_end: '2027-03-14', name: 'SCORED' },
  { status: 'COMPLETED', dt_start: '2027-03-13', dt_end: '2027-03-14', name: 'COMPLETED' },
  { status: 'CANCELLED', dt_start: '2027-03-13', dt_end: '2027-03-14', name: 'CANCELLED' },
  { status: 'CREATED', dt_start: null, dt_end: null, name: 'CREATED' },
]
const events = CASES.map((c, i) => ({
  ...base, id_event: i + 1, txt_code: `PPW${i + 1}-2026-2027`, txt_name: `Puchar Polski Weteranów ${i + 1} (test)`,
  enum_status: c.status, dt_start: c.dt_start, dt_end: c.dt_end,
}))

mount(EventManager, {
  target: document.getElementById('harness')!,
  props: {
    events,
    seasons: [{ id_season: 1, txt_code: 'SPWS-2026-2027', dt_start: '2026-09-01', dt_end: '2027-06-30', bool_active: true, enum_ranking_publication: 'FULL' }],
    organizers: [{ id_organizer: 1, txt_code: 'KLUB', txt_name: 'Klub (test)' }],
    tournaments: [],
    selectedSeasonId: 1,
    isAdmin: true,
  },
} as never)
