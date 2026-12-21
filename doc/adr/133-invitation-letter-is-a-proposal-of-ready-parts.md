# ADR-133: The Invitation Letter Is a Proposal of Ready Parts

**Status:** Accepted (the user signed the draft with plan `doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html` rev 2 on 2026-12-21: "Sign, proceed with the build". Built 2026-12-21, not released.)
**Date:** 2026-12-21
**Relates to:** [ADR-079](079-event-self-registration-identity.md) (the registration link, the entry list link, the short links and the QR codes of an event), [ADR-084](084-calendar-quarter-barrel-event-card.md) (the calendar card and its button „Komunikat organizatora”), [ADR-087](087-pzsz-senior-calendar-source.md) and [ADR-118](118-event-details-cert-to-prod-scraper-contract.md) (the link of an invitation letter in `tbl_event.url_invitation`), [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) (the two new forms of the Form registry).
**Source:** `frontend/src/lib/letterContent.ts`, `frontend/src/lib/letterDocx.ts`, `frontend/src/components/LetterPage.svelte`, `frontend/src/components/LetterParts.svelte`, `doc/plans/invitation-letter-template-research-and-mockups-2026-12-21.html`

The user signed the plan in chat on 2026-12-21. The decisions P1 to P12 have the answer "P6 B P7 B the rest as recommended".

## Context

The invitation letter („komunikat organizatora”) is the document of the organizer about one SPWS event. `tbl_event.url_invitation` keeps its link.

A read of PROD on 2026-12-21 found 50 events with a link, and each link answered. The research page counts 37 letters as text: 8 of SPWS events, 22 of EVF events, 6 of PZSz events and 1 of the FIE.

- Organizers publish in four formats: a web post, a PDF file, a poster picture and photographs of a paper page.
- Five of the 6 full letters of SPWS events use the same headings in the same sequence.
- No letter of an SPWS event has a QR code.
- The letter repeats event data by hand. The letter of one event gives a last day for entries that differs from the event data.

The user gave the rule of the design on 2026-12-21:

> the template should be a proposal they can reject and reuse their last year invitation. they should be able to take what they need from us and paste it to their own, last year, template, usually a word document.. make sure our value proposition is sustainable for organizers who are lazy and reluctant to do thing out of their way.. it has to be easy for them

The user also said that the last day for entries changes frequently. A page always gives the full name of an event, not its code.

## Decision

![Decision diagram of ADR-133: an SPWS event needs an invitation letter. The system makes the Letter page and the Parts page from the event data, with no work of a person. The organizer selects one way. Take nothing: the organizer does no work. Take parts: the organizer pastes single parts, for example the QR codes and the fee table, into the own letter. Take all: the organizer downloads the Word file and changes each word. Then one question: does the event have an own letter of the organizer? Yes: the calendar button opens the own letter, and the Letter page shows its button first. No: the calendar button opens the Letter page. The system stores no content of the organizer.](../assets/diagrams/invitation-letter-decision.svg)

### 1 · The organizer owes the system no work

Each thing that the system gives is optional. The organizer takes the Word file, takes single parts, or takes nothing. The organizer can change the way at each moment.

### 2 · Two pages from the event data alone

- The Letter page („Strona komunikatu”, `register.html?event=<code>&view=letter`) gives a fencer the facts of the event. The facts are the full name, the dates, the place with a map link and the fee. The page also has the registration button with the last day for entries, and the entry list.
- The Parts page („Elementy do komunikatu”, `register.html?event=<code>&view=parts`) gives the organizer each part with its own copy button and the QR codes as pictures. It also gives the Word file and a print view for a PDF file.

The two pages need no account, no private link and no input. They show only data that the calendar shows.

### 3 · One module makes the parts

`letterContent.ts` makes the list of parts from one row of `vw_calendar`. The Letter page, the Parts page and the Word file read the same list. A part with no data is not in the list.

### 4 · The own letter has priority

A link in `url_invitation` is the own letter of the organizer. The calendar button opens it, and the Letter page shows its button first. The system never replaces it. An SPWS event with no own letter gets the calendar button with the link of the Letter page, until the last day of the event.

### 5 · The system stores no content of the organizer

This release adds no table, no column and no stored file. The Word file has places for the logo of the organizer, the start times, the contact and the sponsors. The schedule is a proposal in the Word file and on the Parts page only. It gives epee on the first day, and foil and sabre on the second day, with no start times. The public Letter page shows no schedule.

### 6 · Each thing that changes stays behind a link

The last day for entries changes frequently. A QR code and a link do not change when the date changes. Thus the Parts page and the Word file say that the current date is behind the QR code.

A short link holds the PROD event ID, and each event has its own switch (FR-200). Only a PROD page of an event with our registration and the switch on uses the short links. Each other case keeps the stored links.

### 7 · The Word file comes from the browser

The library `docx` (MIT) makes the file in the browser of the organizer, at the tap on the Word button. No visitor of a different page downloads the library. The QR pictures are PNG files that the browser makes with no canvas.

### 8 · The full name of an event

One function gives the name. A stored name that differs from the code stays. A name that is empty or equal to the code gives „3 Puchar Polski Weteranów” or „Mistrzostwa Polski Weteranów” from the code.

## Alternatives considered

1. **A form where the organizer writes the letter in the system.** Refused for this release. It asks for work before a reward. An organizer with a Word document of the year before does not do that work. Open item O1 keeps it for a later plan.
2. **A Word template file in the repository.** Refused. A file does not hold the event data, and each new event needs a person who fills it.
3. **A web page saved with a `.doc` ending, with no library.** Refused (decision P2 A). Word opens such a file, but Word can lose the QR pictures.
4. **A short link `/kom/?evt=<ID>` for the Letter page.** Refused by the user (decision P7 B). The Letter page keeps the long link.
5. **A data migration for the 5 events with a name equal to the code.** Refused by the user (decision P6 B). An administrator types the 5 names in the Event form.
6. **A PDF library in the browser.** Refused (decision P9 A). The print view of the browser gives the PDF file.

## Consequences

- Each planned SPWS event has a correct public page with no work of a person.
- The system cannot show a schedule, a logo or a sponsor of the organizer on its own pages before the plan of open item O1.
- New files: `frontend/src/lib/letterContent.ts`, `frontend/src/lib/letterDocx.ts`, `frontend/src/components/LetterPage.svelte`, `frontend/src/components/LetterParts.svelte`, `frontend/src/ce/LetterElement.svelte`, `frontend/src/ce/LetterPartsElement.svelte`.
- Changed files: `frontend/register.html` (two more values of `view`), `frontend/src/lib/qrCode.ts` (`qrPngBytes`, the kind `map` of a file name), `frontend/src/components/EventManager.svelte` (the block „Komunikat organizatora”), `frontend/src/components/EventCard.svelte` and `CalendarView.svelte` (the calendar button), `frontend/src/lib/telemetry/registry.ts` (the forms `letter` and `letter-parts`).
- One new dependency of the frontend: `docx` 9.18.0. It is in its own file of the build (79 kB compressed), and the main file grows by 9 kB compressed.
- Tests: EVNAME.01–04, LCONT.01–11, LDOCX.01–05, LPARTS.01–09, LPAGE.01–08, EMLET.01–04, ECLET.01–02.
- The plan gave the tests of the token file the names ENVTOKEN.07–09. Those names existed. The tests have the names ENVTOKEN.12–14 ([ADR-036](036-prod-export-local-mirror.md), amendment of 2026-12-21).
- Defect found and not corrected here: on PROD, 5 of the 6 SPWS events of season 2026-2027 have a name equal to the code. The pages of this record show the full name. The calendar shows the stored name until an administrator types it.

## Open items

- **O1 · The organizer changes text, logos and sponsors on our page.** A second plan, after organizers use this release (decision P10 A). The counts of the forms `letter` and `letter-parts` show which parts organizers take. The picture card of the research page needs this plan too. Recommendation: plan it when the counts of one event exist.
