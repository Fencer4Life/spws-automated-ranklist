// Harness for the before/after pixel sheet of the birth year review screen
// (FR-182, plan recompute-keeps-fenced-order-on-vcat-move-2026-12-02, step 12).
// It mounts the one component with invented fencers, and nothing else. The
// build copies this folder to frontend/sheet-harness/ (see ../README in the
// sheet page), so the relative imports below reach frontend/src/.
import { mount } from 'svelte'
import Review from '@component'
import { setLocale } from '../src/lib/locale.svelte'
import type { FencerListItem, FencerTournamentRow } from '../src/lib/types'

const query = new URLSearchParams(location.search)
setLocale(query.get('lang') === 'en' ? 'en' : 'pl')

// Invented people: the same four as the component's own tests.
const fencers: FencerListItem[] = [
  { id_fencer: 1, txt_surname: 'KOWALSKI', txt_first_name: 'Jan', int_birth_year: 1970, txt_club: 'WKS', enum_gender: 'M', bool_birth_year_estimated: false, txt_nationality: 'PL' },
  { id_fencer: 2, txt_surname: 'NOWAK', txt_first_name: 'Adam', int_birth_year: 1975, txt_club: null, enum_gender: 'M', bool_birth_year_estimated: true, txt_nationality: 'PL' },
  { id_fencer: 3, txt_surname: 'WIŚNIEWSKA', txt_first_name: 'Anna', int_birth_year: null, txt_club: 'AZS', enum_gender: 'F', bool_birth_year_estimated: false, txt_nationality: 'PL' },
  { id_fencer: 4, txt_surname: 'ZIELINSKA', txt_first_name: 'Maria', int_birth_year: 1968, txt_club: null, enum_gender: 'F', bool_birth_year_estimated: true, txt_nationality: 'PL' },
]

const history: FencerTournamentRow[] = [
  { id_result: 10, txt_tournament_code: 'PP1-V2-M-EPEE-2024-25', txt_tournament_name: 'Test', dt_tournament: '2025-01-15', enum_type: 'PPW', enum_weapon: 'EPEE', enum_gender: 'M', enum_age_category: 'V2', int_place: 3, num_final_score: 45.5, int_participant_count: 12, txt_season_code: 'SPWS-2024-2025', txt_location: 'Kraków' },
  { id_result: 11, txt_tournament_code: 'PP2-V2-M-EPEE-2024-25', txt_tournament_name: null, dt_tournament: '2025-03-10', enum_type: 'PPW', enum_weapon: 'EPEE', enum_gender: 'M', enum_age_category: 'V2', int_place: 1, num_final_score: 80.0, int_participant_count: 15, txt_season_code: 'SPWS-2024-2025', txt_location: 'Warszawa' },
]

mount(Review, {
  target: document.getElementById('app')!,
  props: {
    fencers,
    isAdmin: true,
    errorMsg: query.get('err'),
    // The "before" component has no such prop and ignores it.
    seasonEndYear: 2027,
    onfetchhistory: () => Promise.resolve(history),
    onupdatebirthyear: () => {},
    onupdategender: () => {},
  },
})
