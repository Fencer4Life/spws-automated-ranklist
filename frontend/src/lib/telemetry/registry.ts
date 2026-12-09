// The Form registry (rule R1): the one file that lists each form of the public
// site. The Health dashboard draws one tab for each entry, and the gate
// TMGATE.01–08 reads it. ADR-126 (signed 2026-12-08). The entries and the names
// are the page doc/plans/telemetry-names-proposal-2026-12-08.html, rev 3, which
// the user signed on 8 Dec 2026.
//
// This file imports only pages.ts, a data file: the names generator runs it with
// plain Node.
//
// How a form gets its telemetry (the three cases of the plan, section 6):
//   a new control    add data-tm to it, run `node scripts/telemetry/names.ts`
//   a redesign       keep each name; a name that must change goes into `renames`
//   a new form       add an entry here, the attachment on its root, the names

import { PAGES, pageNames } from './pages.ts'

export type FormKind = 'form' | 'informational'

export interface FormEntry {
  /** The id of the form in each count, and of its tab. */
  id: string
  /** The tab label, in two lines (mock rev 5). */
  label: [string, string]
  kind: FormKind
  /** The file whose root has {@attach telemetry(...)}, or the plain page. */
  root: string
  /** The components whose controls count on this form. */
  components: string[]
  /** Names of those components that this form does not show. */
  exclude?: string[]
  /** Names that have no data-tm in a component: steps, read rows, page names. */
  extra?: string[]
  /** Where the form opens (decision F1 A). */
  places: string[]
  /** The example data of the heat map (rule R8): the attribute demo, or the page. */
  example: 'demo' | 'page'
  /** Rule R6: an old name and the name that replaced it. */
  renames?: Record<string, string>
  /** Rule R6: the name of a control that is gone. Its history stays on the dashboard. */
  retired?: string[]
}

const SHELL = ['App.svelte', 'components/ViewSwitch.svelte', 'components/LangToggle.svelte', 'components/Sidebar.svelte', 'components/SiteBar.svelte']

export const FORMS: FormEntry[] = [
  {
    id: 'ranklist',
    label: ['Ranklist', 'form'],
    kind: 'form',
    root: 'App.svelte',
    components: [...SHELL, 'components/FilterBar.svelte', 'components/RanklistTable.svelte', 'components/DrilldownModal.svelte', 'components/OdsButton.svelte'],
    places: ['page'],
    example: 'demo',
  },
  {
    id: 'calendar',
    label: ['Calendar', 'form'],
    kind: 'form',
    root: 'App.svelte',
    components: [...SHELL, 'components/CalendarView.svelte', 'components/CalendarBarrel.svelte', 'components/EventCard.svelte'],
    // season-rules is a control of the ranklist; revenue-link shows only to an admin.
    exclude: ['season-rules', 'revenue-link'],
    places: ['page'],
    example: 'demo',
  },
  {
    id: 'registration',
    label: ['Registration', 'form'],
    kind: 'form',
    root: 'components/RegistrationForm.svelte',
    components: ['components/RegistrationForm.svelte', 'components/NameSuggest.svelte', 'components/YearPicker.svelte', 'components/CountryPicker.svelte', 'components/LangToggle.svelte'],
    // The steps of the type Step (RegistrationForm.svelte); `loading` gets no count.
    extra: ['not-found', 'external', 'expired', 'closed', 'identity', 'identity-check', 'consent', 'payment', 'entry-list'],
    places: ['calendar', 'page'],
    example: 'demo',
  },
  {
    id: 'entrylist',
    label: ['Entry', 'list'],
    kind: 'form',
    root: 'components/EntryList.svelte',
    components: ['components/EntryList.svelte', 'components/LangToggle.svelte'],
    places: ['calendar', 'form', 'page'],
    example: 'demo',
  },
  {
    id: 'ftl',
    label: ['FTL', 'export'],
    kind: 'form',
    root: 'components/FtlExport.svelte',
    components: ['components/FtlExport.svelte'],
    places: ['page'],
    example: 'demo',
  },
  {
    id: 'revenue',
    label: ['Revenue', 'report'],
    kind: 'form',
    root: 'components/RevenueReport.svelte',
    components: ['components/RevenueReport.svelte', 'components/LangToggle.svelte'],
    places: ['page'],
    example: 'demo',
  },
  {
    id: 'calculator',
    label: ['Points', 'calculator'],
    kind: 'informational',
    root: 'kalkulator-punktow.html',
    components: [],
    extra: pageNames(PAGES.calculator),
    places: ['page'],
    example: 'page',
  },
  {
    id: 'table',
    label: ['Points', 'table'],
    kind: 'informational',
    root: 'tabela-punktacji.html',
    components: [],
    extra: pageNames(PAGES.table),
    places: ['page'],
    example: 'page',
  },
  {
    id: 'rules',
    label: ['Season', 'rules'],
    kind: 'informational',
    root: 'components/SeasonRulesModal.svelte',
    components: ['components/SeasonRulesModal.svelte', 'components/LangToggle.svelte'],
    extra: ['read-half', 'read-end'],
    places: ['page'],
    example: 'demo',
  },
]

/** Rule R7: a public component has telemetry names. */
export const PUBLIC_COMPONENTS: string[] = [
  'App.svelte',
  'ce/CalendarElement.svelte', 'ce/DocumentElement.svelte', 'ce/EntryListElement.svelte', 'ce/FtlExportElement.svelte',
  'ce/RanklistElement.svelte', 'ce/RegistrationElement.svelte', 'ce/RevenueReportElement.svelte',
  'components/CalendarBarrel.svelte', 'components/CalendarView.svelte', 'components/CountryFlag.svelte',
  'components/CountryPicker.svelte', 'components/DrilldownModal.svelte', 'components/EntryList.svelte',
  'components/EventCard.svelte', 'components/FilterBar.svelte', 'components/FtlExport.svelte',
  'components/LangToggle.svelte', 'components/NameSuggest.svelte', 'components/OdsButton.svelte',
  'components/RanklistTable.svelte', 'components/RegistrationForm.svelte', 'components/RegistrationModal.svelte',
  'components/RevenueReport.svelte', 'components/SeasonRulesModal.svelte', 'components/Sidebar.svelte',
  'components/SiteBar.svelte', 'components/SkeletonLoader.svelte', 'components/ViewSwitch.svelte',
  'components/YearPicker.svelte',
]

/** Rule R7: an admin component has no telemetry. */
export const ADMIN_COMPONENTS: string[] = [
  'components/AdminFloatingToolbar.svelte', 'components/AdminMfaChallengeModal.svelte', 'components/AdminMfaEnrollModal.svelte',
  'components/AdminSignInModal.svelte', 'components/BirthYearReview.svelte', 'components/CreateFencerFromAliasModal.svelte',
  'components/CreateFencerModal.svelte', 'components/DisambiguationModal.svelte', 'components/EntryEdit.svelte',
  'components/EventImportModal.svelte', 'components/EventManager.svelte', 'components/FencerAliasManager.svelte',
  'components/FencerSearchModal.svelte', 'components/IdentityManager.svelte', 'components/IdentityProposals.svelte',
  'components/ScoreChart.svelte', 'components/ScoringConfigEditor.svelte', 'components/SeasonManager.svelte',
  'components/SeasonManagerWizard.svelte', 'components/TournamentImportModal.svelte',
  // The Health dashboard (ADR-126). App.svelte loads it with a dynamic import.
  'components/health/ColumnChart.svelte', 'components/health/DatabaseTab.svelte', 'components/health/ElementTable.svelte',
  'components/health/FilterRow.svelte', 'components/health/FormTab.svelte', 'components/health/HealthDashboard.svelte',
  'components/health/HeatMap.svelte', 'components/health/LineChart.svelte', 'components/health/SystemTab.svelte',
  'components/health/TabStrip.svelte',
]

/** The custom elements and the form that each one shows (rule R1, TMGATE.01). */
export const ELEMENT_FORMS: Record<string, string[]> = {
  'spws-ranklist': ['ranklist', 'rules'],
  'spws-calendar': ['calendar'],
  'spws-registration': ['registration'],
  'spws-entry-list': ['entrylist'],
  'spws-ftl-export': ['ftl'],
  'spws-revenue-report': ['revenue'],
  'spws-document': ['calculator', 'table'],
}
