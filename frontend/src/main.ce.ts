// CE entry point — importing these components registers them as custom elements
import { startVersionGuard } from './lib/versionGuard'
import './ce/RanklistElement.svelte'
import './ce/CalendarElement.svelte'
import './ce/RegistrationElement.svelte'
import './ce/EntryListElement.svelte'
import './ce/FtlExportElement.svelte'
// FR-176: the organiser's revenue forecast (register.html?view=revenue).
import './ce/RevenueReportElement.svelte'
// FR-202, FR-203: the invitation letter as a Letter page (register.html?view=letter)
// and as ready parts for the organizer (register.html?view=parts).
import './ce/LetterElement.svelte'
import './ce/LetterPartsElement.svelte'
// ADR-090 amendment 2026-10-03 (FR-150): the calculator and the points table
// on the association's WordPress pages, framed under the SPWS bar.
import './ce/DocumentElement.svelte'

// ADR-127: one version guard for the page, also when it holds several elements.
startVersionGuard()
