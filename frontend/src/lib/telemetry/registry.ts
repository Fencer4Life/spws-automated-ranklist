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
  /**
   * A window: the form and the control that open it. The tab of the window stands
   * after the tab of that form, the tab tells the opens for each 100 views of that
   * form, and the heat map clicks the control to open the window (rule R9; plan
   * doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html, signed 9 Dec 2026).
   */
  opener?: { form: string; name: string }
}

const SHELL = ['App.svelte', 'components/ViewSwitch.svelte', 'components/LangToggle.svelte', 'components/Sidebar.svelte', 'components/SiteBar.svelte']

export const FORMS: FormEntry[] = [
  {
    id: 'ranklist',
    label: ['Ranklist', 'form'],
    kind: 'form',
    root: 'App.svelte',
    components: [...SHELL, 'components/FilterBar.svelte', 'components/RanklistTable.svelte', 'components/OdsButton.svelte'],
    // export-ods is the export of the drilldown modal, a form of its own.
    exclude: ['export-ods'],
    places: ['page'],
    example: 'demo',
    // The three controls of the drilldown modal count on the form drilldown since
    // 9 Dec 2026. Their counts before that day stay on this tab (decision D6 A).
    retired: ['drilldown-close', 'drilldown-export-ods', 'drilldown-tournament-link'],
  },
  {
    id: 'drilldown',
    label: ['Drilldown', 'modal'],
    kind: 'informational',
    root: 'components/DrilldownModal.svelte',
    components: ['components/DrilldownModal.svelte', 'components/ViewSwitch.svelte', 'components/LangToggle.svelte', 'components/OdsButton.svelte'],
    // export-ods-list is the export of the ranklist.
    exclude: ['export-ods-list'],
    extra: ['read-half', 'read-end'],
    places: ['ranklist'],
    example: 'demo',
    opener: { form: 'ranklist', name: 'row-open-drilldown' },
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
    components: ['components/RegistrationForm.svelte', 'components/NameSuggest.svelte', 'components/ClubSuggest.svelte', 'components/YearPicker.svelte', 'components/CountryPicker.svelte', 'components/LangToggle.svelte'],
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
  // FR-202, FR-203 — the invitation letter as a proposal (ADR-133). The names: plan
  // doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, section 08, which
  // the user accepted on 21 Dec 2026 (P12 A).
  {
    id: 'letter',
    label: ['Letter', 'page'],
    kind: 'form',
    root: 'components/LetterPage.svelte',
    components: ['components/LetterPage.svelte', 'components/LangToggle.svelte'],
    places: ['page'],
    example: 'demo',
    // Plan rev 3, E2 A (the user, 21 Dec 2026): the Letter page has no link to the
    // Parts page. The name left the code before its first release.
    retired: ['letter-parts-link'],
  },
  {
    id: 'letter-parts',
    label: ['Letter', 'parts'],
    kind: 'form',
    root: 'components/LetterParts.svelte',
    components: ['components/LetterParts.svelte', 'components/LangToggle.svelte'],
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
  'ce/LetterElement.svelte', 'ce/LetterPartsElement.svelte',
  'ce/RanklistElement.svelte', 'ce/RegistrationElement.svelte', 'ce/RevenueReportElement.svelte',
  'components/CalendarBarrel.svelte', 'components/CalendarView.svelte', 'components/ClubSuggest.svelte',
  'components/CountryFlag.svelte', 'components/CountryPicker.svelte', 'components/DrilldownModal.svelte', 'components/EntryList.svelte',
  'components/EventCard.svelte', 'components/FilterBar.svelte', 'components/FtlExport.svelte',
  'components/LangToggle.svelte', 'components/LetterPage.svelte', 'components/LetterParts.svelte',
  'components/NameSuggest.svelte', 'components/OdsButton.svelte',
  'components/RanklistTable.svelte', 'components/RegistrationForm.svelte', 'components/RegistrationModal.svelte',
  'components/RevenueReport.svelte', 'components/SeasonRulesModal.svelte', 'components/Sidebar.svelte',
  'components/SiteBar.svelte', 'components/SkeletonLoader.svelte', 'components/ViewSwitch.svelte',
  'components/YearPicker.svelte',
]

/** Rule R7: an admin component has no telemetry. */
export const ADMIN_COMPONENTS: string[] = [
  'components/AdminFloatingToolbar.svelte', 'components/AdminMfaChallengeModal.svelte', 'components/AdminMfaEnrollModal.svelte',
  'components/AdminSignInModal.svelte', 'components/BirthYearReview.svelte', 'components/CreateFencerFromAliasModal.svelte',
  'components/DashboardLoader.svelte', 'components/DisambiguationModal.svelte',
  'components/EntryEdit.svelte',
  'components/EventImportModal.svelte', 'components/EventManager.svelte', 'components/FencerAliasManager.svelte',
  'components/FencerActionConfirm.svelte', 'components/FencerFormFields.svelte', 'components/FencerSearchModal.svelte',
  'components/FencerView.svelte',
  'components/IdentityManager.svelte',
  'components/IdentityProposals.svelte',
  'components/ScoreChart.svelte', 'components/ScoringConfigEditor.svelte', 'components/SeasonManager.svelte',
  'components/SeasonManagerWizard.svelte', 'components/TournamentImportModal.svelte',
  // The Health dashboard (ADR-126). App.svelte loads it with a dynamic import.
  'components/health/ColumnChart.svelte', 'components/health/DatabaseTab.svelte', 'components/health/ElementTable.svelte',
  'components/health/FilterRow.svelte', 'components/health/FormTab.svelte', 'components/health/HealthDashboard.svelte',
  'components/health/HeatMap.svelte', 'components/health/LineChart.svelte', 'components/health/SystemTab.svelte',
  'components/health/TabStrip.svelte',
]

/**
 * Rule R9: a window of a public component that is not the root of a form, but a
 * frame around one. The component and the form whose root it holds (TMGATE.09).
 */
export const WINDOW_FORMS: Record<string, string> = {
  'components/RegistrationModal.svelte': 'registration',
}

/** The custom elements and the form that each one shows (rule R1, TMGATE.01). */
export const ELEMENT_FORMS: Record<string, string[]> = {
  'spws-ranklist': ['ranklist', 'drilldown', 'rules'],
  'spws-calendar': ['calendar'],
  'spws-registration': ['registration'],
  'spws-entry-list': ['entrylist'],
  'spws-ftl-export': ['ftl'],
  'spws-revenue-report': ['revenue'],
  'spws-event-letter': ['letter'],
  'spws-letter-parts': ['letter-parts'],
  'spws-document': ['calculator', 'table'],
}
