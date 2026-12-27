# ADR-133: The Invitation Letter Is a Proposal of Ready Parts

**Status:** Accepted (the user signed the draft with plan `doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html` rev 2 on 2026-12-21: "Sign, proceed with the build". Built and released 2026-12-21 (CERT and PROD, main `db4599fe`).) Amended 2026-12-21 (the user signed plan rev 3 with the draft amendment: "Sign, K1-K4 = A"). Amended again 2026-12-21 with plan rev 4 ("Sign, T1-T3 = A, F1-F6 = A"). The link rules of sections 6 and 10 are the user's words of 2026-12-21, with no plan page.
**Date:** 2026-12-21
**Relates to:** [ADR-079](079-event-self-registration-identity.md) (the registration link, the entry list link, the short links and the QR codes of an event), [ADR-084](084-calendar-quarter-barrel-event-card.md) (the calendar card and its button „Komunikat organizatora”), [ADR-087](087-pzsz-senior-calendar-source.md) and [ADR-118](118-event-details-cert-to-prod-scraper-contract.md) (the link of an invitation letter in `tbl_event.url_invitation`), [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) (the two new forms of the Form registry).
**Source:** `frontend/src/lib/letterContent.ts`, `frontend/src/lib/letterDocx.ts`, `frontend/src/components/LetterPage.svelte`, `frontend/src/components/LetterParts.svelte`, `supabase/migrations/20261228000001_event_letter_token.sql`, `doc/plans/invitation-letter-template-research-and-mockups-2026-12-21.html`

The user signed the plan in chat on 2026-12-21. The decisions P1 to P12 have the answer "P6 B P7 B the rest as recommended". The amendment of 2026-12-21 changes sections 2, 4 and 5, and it adds section 9.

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

![Decision diagram of ADR-133: an SPWS event needs an invitation letter. The system makes the Letter page and the Parts page from the event data, with no work of a person. The organizer selects one way. Take nothing: the organizer does no work. Take parts: the organizer pastes single parts, for example the QR codes and the fee table, into the own letter. Take all: the organizer downloads the Word file and changes each word. The Parts page opens only with the letter key, which an admin sends to the organizer. Then one question: does the event have an own letter of the organizer? Yes: the calendar button opens the own letter, and the Letter page shows its button first. No: the calendar shows no letter button, and it never opens a page of the system in the place of an own letter. The system stores no content of the organizer.](../assets/diagrams/invitation-letter-decision.svg)

### 1 · The organizer owes the system no work

Each thing that the system gives is optional. The organizer takes the Word file, takes single parts, or takes nothing. The organizer can change the way at each moment.

### 2 · Two pages from the event data alone

- The Letter page („Strona komunikatu”, `register.html?event=<code>&view=letter`) gives a fencer the facts of the event. The facts are the full name, the dates, the place with a map link and the fee. The page also has the registration button with the last day for entries, and the entry list.
- The Parts page („Elementy do komunikatu”, `register.html?event=<code>&view=parts&k=<key>`) gives the organizer each part with its own copy button and the QR codes as pictures. It also gives the Word file and a print view for a PDF file.

The two pages need no account and no input. They show only data that the calendar shows. The Letter page needs no key. The Parts page needs the letter key of the event (section 9).

### 3 · One module makes the parts

`letterContent.ts` makes the list of parts from one row of `vw_calendar`. The Letter page, the Parts page and the Word file read the same list. A part with no data is not in the list.

### 4 · The own letter has priority

A link in `url_invitation` is the own letter of the organizer. The calendar button opens it, and the Letter page shows its button first. The system never replaces it. An SPWS event with no own letter has no letter button in the calendar. The calendar never opens a page of the system in the place of an own letter.

An admin or an organizer can share the link of the Letter page. The Letter page has no link to the Parts page. Its head says „Informacje o zawodach”, because the organizer did not write the page (the user, 2026-12-21).

### 5 · The system stores no content of the organizer

The system stores no text, no logo and no file of the organizer. The one stored thing of this record is the letter key of section 9. The Word file has places for the logo of the organizer, the start times, the contact and the sponsors. The schedule is a proposal in the Word file and on the Parts page only.

An event of two days with three weapons gets three rows (amendment of plan rev 4). Epee is on the first day with no start time. Sabre is on the second day at 9:00, and foil is on the second day at 12:00. Each other event gets its rows with no start times. The public Letter page shows no schedule.

### 6 · Each thing that changes stays behind a link

The last day for entries changes frequently. A QR code and a link do not change when the date changes. Thus the Parts page and the Word file say that the current date is behind the QR code.

The Word file, the Parts page and the Letter page use the stored links of the event, in each environment. The user gave the reason on 2026-12-21: "In case weteraniszermieki.pl is down, we would count on github high availability reputation". The Word file shows no address as text.

Only the post for Facebook uses the short links (section 10). A short link holds the PROD event ID. Thus the post of a PROD page uses the short links, for an event with our registration. The switch of the event (FR-200) has no effect on the post. The user: "always use short urls on PROD, assume the switch is on". Each other case keeps the stored links.

### 7 · The Word file comes from the browser

The library `docx` (MIT) makes the file in the browser of the organizer, at the tap on the Word button. No visitor of a different page downloads the library. The QR pictures are PNG files that the browser makes with no canvas. They are on the last page of the file: one large code in each row, each with a large label (the user, 2026-12-21). The entries part of the file shows no address as text. It has two bullets, „link do rejestracji” and „link do listy zgłoszonych”, and each one is a link (the user, 2026-12-21).

### 8 · The full name of an event

One function gives the name. A stored name that differs from the code stays. A name that is empty or equal to the code gives „3 Puchar Polski Weteranów” or „Mistrzostwa Polski Weteranów” from the code.

### 9 · The Parts page is for the organizer only

The owner targets the ready parts at the organizer. A fencer must not reach them from the public site. Thus the Parts page opens only with the live letter key of the event in its link.

- `tbl_event_letter_token` holds one live key for each event. A replaced key gets a time stamp and stays in the table. A visitor has no access to the table.
- Only a signed-in administrator makes or replaces a key (`fn_issue_event_letter_token`). The block „Komunikat organizatora” of the Event form has the four controls of the revenue forecast block: „Utwórz link”, „Kopiuj”, „Otwórz”, „Nowy link”.
- Only the PROD panel shows the row of the Parts page, these controls and the message for the organizer. The deployed `register.html` reads only PROD, thus a key of the CERT database opens nothing. The CERT panel shows the row of the Letter page and the line „Link elementów i wiadomość dla organizatora: panel PROD” (merge review of PR 37, correction C1).
- A button that copies a picture writes to the clipboard in the tap itself. The picture is a promise inside the clipboard item. Safari and iOS refuse a write that comes after a wait (correction C2).
- The Parts page asks `fn_event_letter_key_ok`, which answers one Boolean. The page shows the parts only after the answer TRUE. Each other case shows one line: „Ten link jest nieaktualny. Poproś SPWS o nowy link.” That case shows no event name, no part and no button.
- The message for the organizer holds the link with the key. Its copy button is off until the key exists.
- `register.html` gives the Parts page the mark "do not index" for search engines.
- A key belongs to one environment and has no end date. „Nowy link” ends the old link.
- The attribute `demo` of the element shows an invented event with no key check and no request. The Health dashboard uses it.

The key closes the page. It does not make the event data secret: the calendar shows the same data. A person who gets the full link from the organizer can open the page until an administrator replaces the key.

### 10 · A ready post for Facebook

A post of social media takes only plain text, and one paste cannot carry a text and a picture. Thus the Parts page gives two things for a post.

- „Kopiuj FB post” copies a short plain text. Each fact is one line with one emoji. The facts are the full name, the weapons, the dates, the place and the fee. Then come the last day with the registration link, and the entry list link. Each link stands on its own line. A fact with no data has no line.
- The post leaves out the payment account, the rules and the proposed schedule. They are behind the link.
- „Kopiuj obraz QR” and „Pobierz PNG” give one picture. It holds the event name, the QR code of the entries and the QR code of the entry list, each with its label. An event with no entry list link gets one QR code.
- The head of `register.html` holds preview data (`og:title`, `og:description`, `og:image`). The data is the same for each event. A preview card with the data of one event needs a page that the server makes (open item O2).

## Alternatives considered

1. **A form where the organizer writes the letter in the system.** Refused for this release. It asks for work before a reward. An organizer with a Word document of the year before does not do that work. Open item O1 keeps it for a later plan.
2. **A Word template file in the repository.** Refused. A file does not hold the event data, and each new event needs a person who fills it.
3. **A web page saved with a `.doc` ending, with no library.** Refused (decision P2 A). Word opens such a file, but Word can lose the QR pictures.
4. **A short link `/kom/?evt=<ID>` for the Letter page.** Refused by the user (decision P7 B). The Letter page keeps the long link.
5. **A data migration for the 5 events with a name equal to the code.** Refused by the user (decision P6 B). An administrator types the 5 names in the Event form.
6. **A PDF library in the browser.** Refused (decision P9 A). The print view of the browser gives the PDF file.
7. **A calendar button „Komunikat organizatora” that opens the Letter page of an SPWS event with no own letter.** Built with plan rev 2 (decision P4 A), then removed by the user (decision E1 A of plan rev 3). The label gives a page of the system the voice of the organizer. The calendar card shows the same facts.
8. **A footer link from the Letter page to the Parts page.** Built with plan rev 2, then removed by the user (decision E2 A). Each fencer who opens the Letter page gets the page of the organizer.
9. **The Parts page with no key, and only the mark "do not index".** Refused by the user (decision E4 B). A person with the address opens the page.
10. **The revenue forecast key (`tbl_event_report_token`) for the Parts page too.** Refused (decision K1 A). That link opens the money page. An event with the registration of the organizer gets no such key. One replaced key ends two links.

## Consequences

- Each planned SPWS event has a correct public page with no work of a person.
- The system cannot show a schedule, a logo or a sponsor of the organizer on its own pages before the plan of open item O1.
- New database objects (amendment): the table `tbl_event_letter_token` and the functions `fn_issue_event_letter_token` and `fn_event_letter_key_ok`. The second function is on the two lists of functions that a visitor can run.
- New files: `supabase/migrations/20261228000001_event_letter_token.sql`, `frontend/src/lib/letterContent.ts`, `frontend/src/lib/letterDocx.ts`, `frontend/src/components/LetterPage.svelte`, `frontend/src/components/LetterParts.svelte`, `frontend/src/ce/LetterElement.svelte`, `frontend/src/ce/LetterPartsElement.svelte`.
- Changed files: `frontend/register.html` (two more values of `view`), `frontend/src/lib/qrCode.ts` (`qrPngBytes`, the kind `map` of a file name), `frontend/src/components/EventManager.svelte` (the block „Komunikat organizatora” with the controls of the key), `frontend/src/lib/api.ts` (three functions of the key), `frontend/src/lib/telemetry/registry.ts` (the forms `letter` and `letter-parts`). The calendar files `EventCard.svelte` and `CalendarView.svelte` do not change.
- The telemetry name `letter-parts-link` left the code before its first release. The Form registry keeps it in the list `retired` of the form `letter`.
- One new dependency of the frontend: `docx` 9.18.0. It is in its own file of the build (79 kB compressed), and the main file grows by 9 kB compressed.
- Tests of plan rev 4: LCONT.06 (changed), LCONT.13, LDOCX.06, LPOST.01–08. Test of the QR page: LDOCX.07. Test of the two bullet links in the entries part of the Word file: LDOCX.08. Tests of the link rules: LCONT.07, LPARTS.06, LPOST.04 and LPOST.09. Test of the head of the Letter page: LPAGE.11. Test of the PROD panel rule: EMLET.09. Test of the picture copy in the tap: LPARTS.18. Test of the copy button of a link: LPARTS.17, with the telemetry name `parts-link-copy`. New telemetry names of the form `letter-parts`: `parts-copy-post`, `parts-post-qr-copy`, `parts-post-qr-png`.
- Tests: EVNAME.01–04, LCONT.01–11, LDOCX.01–05, LPARTS.01–16, LPAGE.01–09, EMLET.01–08, ECLET.03, LKAPI.01–03, LKEY.01–10 (pgTAP) and SEEDKEY.01 (the PROD seed file holds no key table). ECLET.01–02 went away with the calendar button.
- The plan gave the tests of the token file the names ENVTOKEN.07–09. Those names existed. The tests have the names ENVTOKEN.12–14 ([ADR-036](036-prod-export-local-mirror.md), amendment of 2026-12-21).
- Defect found and not corrected here: on PROD, 5 of the 6 SPWS events of season 2026-2027 have a name equal to the code. The pages of this record show the full name. The calendar shows the stored name until an administrator types it.

## Amendment of 2026-12-21 · the Parts page gets a key, the calendar gets no new button

After the build of plan rev 2 the user asked about the calendar button and wrote:

> I do not want all fencers to see the communication, which we target to the organizer only..

The user then answered four options: "remove the calendar button and the footer link / E4 B / all othe E as recommended.. adjust the plan". Plan rev 3 holds the decisions E1 to E4 and K1 to K4. The review session reviewed rev 3 (two corrections, three notes), and the user signed it: "Sign, K1-K4 = A".

The amendment changes sections 2, 4 and 5 of the decision, adds section 9, and adds alternatives 7 to 10. The decision diagram is redrawn. The first text of section 5 said that the release adds no table. That does not hold: the release adds one table and two functions.

## Amendment of 2026-12-21 · the schedule gets two start times, and the Parts page gets a post for Facebook

The user looked at the Word file and wrote: "lets separate foil and sabre. make sabre start at 9 AM foil start at 12". The user also asked: "how do we support facebook post friendly copy paste?". The user named the button „Kopiuj FB post” and asked for the QR codes in the post. Plan rev 4 holds the decisions T1 to T3 and F1 to F6, and the user signed it: "Sign, T1-T3 = A, F1-F6 = A".

The amendment changes the schedule sentence of section 5 and adds section 10. The decision diagram does not change: the three ways of the organizer and the question about the own letter stay as they are.

## Open items

- **O1 · The organizer changes text, logos and sponsors on our page.** A second plan, after organizers use this release (decision P10 A). The counts of the forms `letter` and `letter-parts` show which parts organizers take. The picture card of the research page needs this plan too. Recommendation: plan it when the counts of one event exist.
- **O2 · A preview card with the data of one event.** A link in a post shows the same card for each event. `register.html` is one page for each event, and the reader of Facebook runs no script. A card with the name and the dates of one event needs a page that the server makes for each event. Recommendation: plan it with open item O1, where the picture card is.
