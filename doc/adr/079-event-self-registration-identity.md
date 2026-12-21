# ADR-079: Event Self-Registration & Identity Resolution

**Status:** Accepted (signed off 2026-10-31, `doc/plans/branch-names-and-merge-messages-2026-10-31.html` §11: Phase 1 DB schema + Phase 2 public registration UI **implemented** 2026-07-05 — spec §5.2, RTM FR-120–FR-130 — and every amendment below are in force). **Deferred:** Phases 4/5, the optional magic-link email of §2 — not started, blocked on Resend/eu.org, and **no longer blocking registration** (see the 2026-08-17 amendment). **Amended 2026-07-05 (§7):** registration URL auto-fill + in-app modal presentation. **Amended 2026-08-17:** unmatched fencers register with `id_fencer` NULL; `register.html` is PROD-only; open item 1 (unmatched dedupe) resolved same day by migration `20260817000001`. **Amended 2026-09-02:** the payment account moves out of the frontend bundle into the database — an organizer default overridable per event, a vetted IBAN, and a registration toggle that is refused without an account. Open item 7 records the deferred half: no admin screen sets an organizer's default, so only SPWS has one. **Amended 2026-08-28:** declared names are stored whitespace-normalised; the matched and unmatched branches absorb each other's twin; and a fencer may correct a submitted declaration through a new public edit path, `fn_update_registration`, authorised by a short-lived handle. Open items 2 (club) and 3 (post-deadline) remain open, joined by a rate limit for §4 defence (d). **Amended 2026-09-13:** open item 2 (club) resolved by migration `20260913000001` — `tbl_registration.txt_club` now round-trips through both write RPCs and the token-gated FTL export; `CONSENT_VERSION` bumped to `v1.1`. **Amended 2026-10-03:** a linked registration carries its fencer's roster name. **Amended 2026-11-21:** an unlinked registration's name is stored in one form (surname in capitals, given name in the organizer's files' title case); a title is kept in front of the surname and ignored by every name comparison; the form asks once when the name fields look reversed; the newcomer's name check offers „Popraw”. **Amended 2026-11-21 (release 2):** a declared birth year lies inside its season's range, this year − 120 to the season's later year − 30, computed on every use; the form offers it as a decade grid and the table refuses any other year on every write path. **Amended 2026-11-21 (release 3):** the entrant declares a country from a pick-list of the 207 fencing codes, Polska chosen at the start; the entry stores the code, which refers to `tbl_fencing_country`; the entry list shows its flag and offers a „Kraj” filter; consent text `v1.2`. **Amended 2026-11-22 (FR-171):** the monthly read of the EVF ranking also keeps each ranked fencer's EVF id, names, gender, category and country (`tbl_evf_ranking_fencer`), and a tool fills the country of an event's entries that have none from it, by name with gender and category agreeing; it links nothing. **Amended 2026-11-21 (release 4):** a signed-in administrator edits an entry from the list, and a linked entry's changed birth year, gender and country reach the roster in the same transaction. **Amended 2026-11-22 (FR-174, signed off 2026-11-22):** the read of the EVF ranking also keeps each ranked fencer's place and points per weapon, and runs when the calendar says a read is due instead of monthly. **Amended 2026-11-22 (FR-175, signed off 2026-11-22):** an administrator can switch on, per event, the ranking place on the entry list, shown under „#” once a weapon, a category and a gender are chosen, the list then in seed order. **Amended 2026-11-22 (FR-176, signed off 2026-11-22):** an organiser reads the event's declared revenue from a link with a per-event key; the fee rule lives in the database; a multi-weapon fee is shared equally. **Amended 2026-11-30 (FR-179, signed off 2026-11-30):** after each read of the EVF ranking, each environment fills the country of the entries of each current EVF event that uses our registration, by FR-171's rule, and reports each entry on Telegram. **Amended 2026-12-02 (FR-182, signed off 2026-12-02):** the registration rule of the birth year also guards the fencers table, and the review screen of the administrator applies it ([ADR-123](123-results-keep-source-place.md) §1). **Amendment of 2026-12-20 (FR-200, FR-201, signed and released 2026-12-21, main 2bd26184, Short pages published by hand 2026-12-21):** four WordPress Short pages (`/reg/`, `/lst/`, `/xml/`, `/rev/`) take the PROD event ID or the same token in 22 characters. The admin's browser makes the QR codes. A switch of each event selects the short or the long links in the PROD Event form, and both kinds always work.
**Date:** 2026-07-04
**Source:** Event Registration & Clean-Roster Seeding subsystem (spec §5.2); ADR-078, ADR-080
**Amended by:** [ADR-084](084-calendar-quarter-barrel-event-card.md) §7 (decouples the entry-list gate from the registration cutoff); [ADR-123](123-results-keep-source-place.md) §1 (2026-12-02 — the registration rule of the birth year also guards the fencers table).
**Current behavior:** [Registration lifecycle](../handbook/reference/registration-lifecycle.html) — the handbook walkthrough of this decision as built, following one registration from the administrator enabling it to the row being purged after ingestion, with the failure at each stage and the screens as they appear. Read that for *what the system does*; read this ADR for *why it does it*.

## Amendment (2026-12-20, FR-200 and FR-201 — short links and QR codes)

**Status:** Accepted. The user signed this amendment on 21 Dec 2026 ("Approve and sign"), with the sheet `doc/plans/shorter-links-sheet-2026-12-20.html` rev 2. The plan is `doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html`. The user signed rev 4 on 20 Dec 2026 ("Sign rev 4") and rev 5, the switch of the event, the same day ("Sign rev 5, E = A"). The review session released the test-first build of branch `claude/shorter-links-and-qr-codes` to CERT and PROD on 21 Dec 2026 (main `2bd26184`, CI run 50748072711, Release run 50748458449). The user published the four Short pages by hand on 21 Dec 2026, because the publish script cannot pass the protection page (I4).

**Relates to:** [ADR-109](109-environments-split-by-host.md) §3 (`register.html` stays PROD on the file host: unchanged, each old link works), [ADR-095](095-ftl-export-token-lifecycle.md) (the XML token: the same token, a second spelling in the link, and the same revocation), [ADR-090](090-prod-surface-as-wordpress-menu-item.md) (four new WordPress pages, with the theme removed as on its pages), [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) (the Event form is not a public form: no `data-tm` name). Clean: ADR-028, 030, 039, 080, 081, 083–087, 092, 102, 118, 128 name the stored links or `register.html`, and this amendment changes neither.

**Context.** The two links of an event were 88 and 98 characters long, for example `https://fencer4life.github.io/spws-automated-ranklist/register.html?event=PPW3-2026-2027`. The part `fencer4life.github.io/spws-automated-ranklist/` comes from the name of the GitHub repository. The XML download link had 94 characters and the revenue forecast link 140.

The user asked for these changes on 20 Dec 2026:

- "the registration links shorter" and "free and safe QRs".
- The XML link "in scope for shortening aswell".
- "lets shorten more", with the names `/reg/?evt=` and `/lst/?evt=`.
- "lets add another toggle on the event level": off gives the long links as before, and on gives the short links.
- The long and the short links work at the same time and open the same pages.

A read of CERT and PROD on 20 Dec 2026 found 45 of the 109 events with a different `id_event` on CERT and on PROD. For 31 of them, the PROD ID belongs to a different event on CERT.

**Decision.**

- *Short pages on the association's site (D1, D2).* Four WordPress pages send the browser on: `/reg/?evt=<ID>` (the form, 41 characters), `/lst/?evt=<ID>` (the entry list, 41), `/xml/?k=<token>` (the XML download, 59) and `/rev/?evt=<ID>&k=<token>` (the revenue forecast, 66). Each page loads one small script from the file host, `assets/short-link.js`, never the bundle (SLINK.10, SLINK.11).
- *The PROD event ID (D8, D9).* `evt` is the PROD `id_event`. The Short page accepts digits only, reads the event code of that ID from `vw_calendar` with the anon key, and opens `register.html?event=<code>`. Only the PROD Event form shows the short links. The CERT form says „Krótki link i kod QR: panel PROD”, and its revenue block keeps the long link.
- *The same token, written shorter (X2).* A token in a link is its 16 bytes in 22 characters of base64url. The Short page writes it back as the UUID. Only the database checks a token, as before.
- *No address from the link.* A Short page takes no address from the link. A value of a wrong form opens nothing, and the page shows one line and a link to the calendar (SLINK.06, SLINK.08, XLINK.03).
- *QR codes in the admin's browser (D5, D6, D7, X3).* The Event form makes a static QR code of each of the two short links with `qrcode-generator` (MIT, no dependencies), at error correction level M. It offers „Pobierz PNG”, with the event code, the event name and the link under the QR code, and „Pobierz SVG”. No outside service, no account and no count of scans. A link with a token gets no QR code. The QR module loads at the first click on „Kod QR”, so a visitor never downloads it (build note B1).
- *The switch of the event (rev 5, E1–E5).* The PROD Event form has the switch „Krótkie linki i kody QR (weteraniszermierki.pl)” under „Pokaż miejsce w rankingu”, off for each event at the start. Off: the form gives the long links, as before. On: the form gives the short links, the QR codes and the short revenue link. The switch can change only with our registration on, and goes off with it. Each environment keeps its own value, as the switch of FR-175: the CERT→PROD mirror never writes it, and the CERT form does not show it. The Short pages do not read it, so the long and the short links of an event always both work and open the same pages.
- *The stored links stay (D4).* `url_registration`, `url_entry_list`, `register.html` and each old long link do not change.

The decision in one picture: when the form gives a short link, which link gets which short form, and what each Short page does.

![Decision diagram of the ADR-079 amendment of 20 Dec 2026. A link of an event goes out. First question: is the switch of the event on? No: the form gives the long links, as before. Yes: second question, does the link hold a token? No, it is the form or the entry list: the short link is on the association's site and holds the PROD event ID; the admin makes a QR code in the browser, with no outside service; only the PROD event form shows it. Yes, it is the XML files or the revenue forecast: the short link holds the same token in 22 characters; there is no QR code. In each case a short page checks the form of the value and sends the browser on to the page of today; it takes no address from the link; only the database checks a token; each old long link keeps working.](../assets/diagrams/short-links-decision.svg)

The plan's flow diagram: which part gives its output to which part.

![Flow diagram: when the switch of the event is on, the PROD event ID in the event form goes to the short link builder, which gives two short links to the event form. The event form gives a short link to the QR maker, which gives a QR file in PNG and SVG. The QR file goes on a poster or into a message. A fencer scans it with a phone; the short page reads the event code of the ID from the PROD database and sends the browser on to the registration page. Old long links go to the registration page as today.](../assets/diagrams/short-links-flow.svg)

The plan has three sequence diagrams. A fencer opens a short link. The admin uses the switch of the event. An organizer opens the short XML download link.

![Sequence diagram: a fencer opens the short link. The short page checks that the event ID has digits only, reads the event code of that ID from the PROD database and sends the browser on to the registration page, which reads the event. With no event of that ID, or a value that is not digits, the page shows one line and a link to the calendar.](../assets/diagrams/short-links-open-sequence.svg)

![Sequence diagram: the admin opens the event on the PROD admin page. The event form reads the switch of the event from the database. If the switch is on, the form gets the two short links from the short link builder, shows them with Kopiuj and Kod QR, gets the QR code as SVG from the QR maker after a click on Kod QR, and draws the PNG file with the link text under it. If the switch is off, the form shows the long links, as before. When the admin ticks the switch and clicks Zapisz, the form writes the switch of the event; CERT never copies it.](../assets/diagrams/short-links-qr-sequence.svg)

![Sequence diagram: an organizer opens the short XML download link. The short page checks the form of the token, writes the same 16 bytes as a UUID and sends the browser on to the XML page, which asks the database for the events of the token. The database gives the events only if the token is valid. A token of a wrong form gets one line and no send-on.](../assets/diagrams/short-links-xml-sequence.svg)

**Alternatives considered.**

- *An outside link shortener or a "dynamic" QR site*: rejected. A different party holds the link. That party can count each scan, change the target or stop the link.
- *Our own domain for GitHub Pages*: rejected, because it moves the whole Pages site, CERT github.io too.
- *The event code in the link* (`?event=PPW3-2026-2027`, 58 characters): possible and readable, but the user asked for the ID. The event name under the QR code gives back the readability.
- *A shorter random token*: rejected, because fewer bits make a token easier to guess.
- *The CERT form reads the PROD ID with the PROD anon key*: rejected, because it adds one more use of that key. The switch „Rejestracja SPWS” is per environment too.

**Consequences.**

- New column: `tbl_event.bool_short_links`, in migrations `20261227000001` and `20261227000002`. The comment is in the second migration, so that the first holds its lock alone.
- New code: `fetchEventShortLinks`, `updateEventShortLinks`, `frontend/src/lib/shortLink.ts`, `frontend/src/lib/qrCode.ts` and `frontend/src/short-link.ts` (a third input of `vite.config.ce.ts`).
- New reference copies: `doc/wordpress/reg.html`, `lst.html`, `xml.html` and `rev.html`.
- New dependencies: `qrcode-generator` 2.0.4, and `jsqr` 1.4.0 for the tests only.
- The Event form has the block „Krótkie linki i kody QR”.
- Vitest: SLINK.01–09, SLINK.11–15, SLINK.17, XLINK.01–06 and QRC.01–06 (`shortLink.test.ts`, `shortLink.bundle.test.ts`, `qrCode.test.ts`, `EventManager.test.ts`, `api.registration.test.ts`).
- pytest: SLINK.10 (`test_wp_pages.py`). pgTAP: SLINK.16 (`170_event_short_links.sql`).
- Published: the user made and published the four Short pages by hand in wp-admin on 21 Dec 2026, in the classic editor, tab „Kod”. Each page holds the text of its reference copy in `doc/wordpress/`. The four page names were free (check O1). The user opened `/reg/?evt=87`, and the browser moved on to `register.html?event=PPW3-2026-2027`.
- Open: the protection page of the WordPress server answers each automated request, the publish script too (I4). Until I4 is solved, a change of a Short page goes by hand, in the tab „Kod” only. The tab „Wizualny” adds `<br />` and `<p>` to the code and breaks the page.
- Not changed: `main.ce.js` was above its size budget before this amendment (1,457 kB at HEAD against 1,300 kB). This amendment adds 5.5 kB.

## Amendment (2026-12-19, FR-197 — the actual revenue report, „Przychód rzeczywisty”)

**Status:** Accepted. The user signed this amendment on 19 Dec 2026 ("Approve, S1–S3 = A, sign"). Plan `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html`, release 3 (rev 2, signed 2026-12-19) and rev 4 (signed 2026-12-19). Picture sheet `doc/plans/actual-revenue-report-sheet-2026-12-19.html`, approved with S1–S3 = A.

**Context.** The revenue forecast of 2026-11-22 counts the fees that the entries declare. After the event, the organiser asks what the fees are for the people who actually fenced. The participation list of an event (ADR-131, FR-196) gives one pair for each fencer and weapon, with a mark.

**Decision.**

- *The twin of the forecast.* `fn_event_actual_revenue_report(event, key)` checks the live key of the event as `fn_event_revenue_report` does: NULL for any other key. It counts the fees from the participation list, not from the entries. A fencer is one key of the list (the folded name and the country). A counted pair has a place, DNF or DNQ. A fencer pays `fn_registration_fee` for the number of counted pairs. An event with no list answers `has_list = false`.
- *Four lists.* „Do zwrotu wpisowego” has each entry with a weapon that has no counted pair and no EXCLUDED pair. It gives the declared fee, the fee of the kept weapons and the difference.
  The list „Startowali bez zgłoszenia” has each fencer with a counted pair whose folded name no entry has. The list „Wykluczeni w źródle wyników” has each EXCLUDED pair, with no amount.
  The list „Wycofani w Fencing Time (Scratched)” has each pair with that status of Fencing Time. It says if the pair took part in the weapon, and it has no amount.

- *One person (fix I12).* An entry and a pair are one person when `fn_participant_name_key` gives the same key and the age categories agree. The key removes a title, folds the text and sorts the words. The category of the entry comes from its birth year, and the category of the pair from the own age mark of the source. The country is not in the rule, because the entry and the source can name different countries for one person (fix I12, plan `doc/plans/actual-revenue-name-match-fix-plan-2026-12-19.html` rev 3, signed 19 Dec 2026, "Sign rev 3"). Released on 2026-12-19 (main ac5f32ed).
- *What a key holder reads.* The fees, and the name, country, gender, age category and weapons of each person of the list. The public results of the event already show these. Never a birth year, club, e-mail hash, edit token or fencer id (ACTREV.12).
- *The page.* A page with a list opens on the actual report and has the switch „Prognoza przychodu” · „Przychód rzeczywisty”. A page with no list stays as before. The page says „Wyniki nieostateczne” when the event is not COMPLETED, and „Kwoty wynikają z cennika zawodów. System nie zapisuje wpłat.”. The tables use one row type for both reports (`frontend/src/lib/revenueReport.ts`). A fencer with no gender in the source has the columns „Bez płci w źródle”. The `.ods` file gets three more tabs: the actual tables with live formulas, the fencers who took part and the four lists.
- *The marks of the entry list (idea O4).* For a signed-in administrator, each weapon of an entry of a started event has the mark „startował(a)” or „brak w wynikach” (`fn_entry_participation_marks`). A pair that is not DNS gives „startował(a)”. An EXCLUDED pair also gives „startował(a)”, because the person fenced (S2 A). A visitor reads no mark.

**Alternatives considered.** *Count the entries again with the marks*: rejected, because a person who fenced with no entry would not pay. *Refund an excluded weapon*: rejected by the user, „do not count such positions neither for Revenue nor for Refund”.

**Consequences.** A visitor can call one more function, which checks the key inside (52.7 allowlist, 42 names). The release 2 test PLIST.30 names it as its one exception. pgTAP `166_event_actual_revenue_report.sql` has ACTREV.01–14, 27 and 29–32. Vitest has ACTREV.15–26 and 28. Migration `20261224000001_event_actual_revenue_report.sql`.

## Amendment (2026-12-19, FR-198 — the ingest writes the fencer into the entry)

An entry that the form writes for an unknown person has no fencer (`id_fencer` NULL, amendment of 2026-08-17). Before this amendment, only an administrator linked such an entry. The ingest never wrote `tbl_registration`.

After the results of the event are in, the ingest links an open entry to its fencer. The function `fn_link_event_registrations(id_event)` links an entry when exactly one starter of the event agrees on four fields. The fields are the surname without a title, the first name, the gender and the birth year, and the names are folded.

A starter is a fencer with a result in the event and with no entry of the event. A pair that is not unique in both directions stays open. A linked entry never changes. The trigger `trg_registration_roster_name` then gives the entry the name of the roster, as for a link that an administrator makes.

The read-only invariant on `tbl_fencer` stands: the link writes `tbl_registration` only. A birth year that an administrator corrects in the entry list reaches the fencer through `fn_update_registration_as_admin`, as before (ENTLINK.06).

The ingest writes the link through the plan operation `link_event_registrations`. The ADR-108 amendment of the same date gives the replay on PROD. Tests: pgTAP ENTLINK.01–06 and ENTLINK.09 (`supabase/tests/164_link_event_registrations.sql`), pytest ENTLINK.07–08, ENTLINK.10 and ENTLINK.12 (`python/tests/test_link_event_registrations.py`). Migration `20261222000001_ingest_links_entry_to_fencer.sql`.

Plan `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` rev 3, release 4, decision Q3 A (signed by the user in chat on 19 Dec 2026, "Sign rev 3"). The user signed this amendment on 19 Dec 2026 ("Sign, D1 = A"). Build report `doc/plans/ingest-links-entry-to-fencer-build-report-2026-12-19.html`.

## Amendment (2026-12-19, FR-195 — the administrator has the entry list at each date)

The amendment of 2026-08-09 gave the entry list to each visitor until the event starts. That stays for a visitor. A signed-in administrator now has the entry list at each date: before the start day, from the start day, and on a cancelled event. The user, 19 Dec 2026: "Each SPWS, EVF event that has an entry list link, at each date. The admin has the list on the event day too."

From the start day the list has „Edytuj" and no „Usuń", and a line says „Zawody się rozpoczęły. Zgłoszenia można poprawiać, nie można ich usuwać." The edit of the amendment of 2026-11-21 (release 4) works as before: a linked entry's birth year reaches the fencer. The user retracted the view-only rule on 19 Dec 2026: "I like the idea of being able to correct the declared BY". „Usuń" goes away because the entry is the record that the Actual Revenue report compares.

A visitor who opens `register.html?event=…&view=list` of a started event reads the line „Lista zgłoszeń jest zamknięta od dnia zawodów." and no row. The rule is `registrationState(event, today, { admin })` and `eventHasStarted` in `frontend/src/lib/calendarMonths.ts`. Tests: PASTEL.08–15 (Vitest). The database side is the ADR-083 amendment of the same date.

The user signed this amendment on 19 Dec 2026 ("R1 = A, sign all four amendments, sheet approved"). Plan `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` (rev 2), release 1; records page `doc/plans/entry-list-after-start-records-2026-12-19.html`.

## Amendment (2026-12-02, FR-182 — the registration rule of the birth year also guards the fencers table)

Plan `doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html` (rev 3, Q5 and Q7 A, signed by the user in chat on 2026-12-02). The text is [ADR-123](123-results-keep-source-place.md) §1.

**Why.** On 2026-11-22 a signed-in administrator saved a birth year of `-1972` for one fencer, and `tbl_fencer` accepted it. The amendment of 2026-11-21 (release 2) guards the registration table only. The roster is the source of the V-cat, so its guard matters more.

**What changes.**

1. The fencers table refuses a birth year outside the registration range, on an insert and on an update that changes the year: the same edges, from the same function `fn_registration_birth_year_bounds`. Triggers `trg_fencer_birth_year_range_insert` and `trg_fencer_birth_year_range_update` (migration `20261202000001`). The season is the newest season, never younger than the season of any event. NULL stays allowed. The error is `FENCER_BIRTH_YEAR_OUT_OF_RANGE`.
2. The review screen of the administrator (`BirthYearReview.svelte`) uses `birthYearRange`, `inRange`, `cleanYearInput` and `isYearRefusal` of the registration form: digits only, Save off outside the range, a line that names the range.

**What stays.** The registration rule, its edges and `trg_registration_birth_year_range`. Tests: pgTAP BYRANGE.01–05 (`149_fencer_birth_year_range.sql`), Vitest BYRANGE.UI.01–03.

## Amendment (2026-11-30, FR-179 — after each EVF read, an EVF event's entries take their country)

**Status:** Accepted (the user signed this text in chat on 2026-11-30, „Sign all four”). The user signed the decisions in the plan `doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html` (rev 2, signed in chat 2026-11-30: Q5 A, P4 A).

**Context.** The country fill of FR-171 runs by hand, for one event, with `--apply`. Since FR-174 the EVF read runs when a read is due, for example the day before an EVF event with our registration. An entry made after a fill by hand had no country until the next fill by hand. For Łomianki (PEW5efs-2026-2027) the entries come until the deadline of 7 Dec 2026. The tool's `run` prints the id and the name of each entry: correct at a terminal, but not in a public job log (I155).

**Decision.**

1. **When (Q5 A).** After the roster rule of FR-172, each environment's read runs the country fill for each current EVF event. A current EVF event is an event that EVF organises, that uses our registration and that is not CANCELLED. Its end date is today or later (`fill_registration_country.EVENTS_SQL`, `fill_events`). The rule of FR-171 does not change. An entry that has a country keeps it (FR-171 D2, D4).
2. **What it reports (P4 A).** The one Telegram message of the environment gets three kinds of line. Each line gives the id and the name of the entry, as the FR-172 line does. The first kind is an entry that got a country. The second is an entry with no country that the rule could not fill, with the reason. The third is an entry whose country differs from EVF's country. Example: `PROD PEW5efs-2026-2027: 412 SURNAME Given → GER`. The standard output of the job gets counts only.
3. **A refusal.** If the environment refuses a statement of the fill, the read stops. It sends an alert, as the other steps do.
4. **LOCAL.** `--local` runs the same fill on LOCAL and prints its lines, as a rehearsal.

**Alternatives considered.**

1. An alert only, with the fill by hand as before (Q5 B) — rejected. A person must remember the step, a few days before an event.
2. A change of a country that differs from EVF's country — rejected (FR-171 D2, D4). The entrant's own declaration stays, and the line tells the administrator.

**Consequences.** Changed: `python/tools/fill_registration_country.py` (`decide` reports a country that differs, and the new `fill`, `fill_events` and `describe` print nothing). Also changed: `python/tools/extract_evf_given_names.py` (`run`, `run_local`, the report's `countries`) and `.github/workflows/evf-ranking-sync.yml` (its name and its two step names). CERT holds no PEW5efs entries, so the step writes nothing there today. Tests for FR-179: EVFFILL.01–08 (`test_fill_registration_country.py`, `test_given_names_sync.py`), and RFNAME.24 and 26, EVFCTRY.04, EVFSEED.21 and RNAT.14 amended for the new statement. Open: I158 — with a missing Telegram secret, `_telegram` (`python/scrapers/_supabase.py`) prints the full message with the names (the plan page asks the user).

## Amendment (2026-11-22, FR-176 — the event revenue forecast)

**Status:** Accepted (signed off by the user 2026-11-22, „Approve, release”, with the picture sheet `doc/plans/event-revenue-forecast-sheet-2026-11-22.html`). Plan `doc/plans/event-revenue-forecast-2026-11-22.html` (rev 3, signed in chat 2026-11-22, Q1 = A); business decisions R1–R10 in `doc/plans/event-revenue-forecast-brainstorm-2026-11-22.html` (rev 1, all A). Picture sheet `doc/plans/event-revenue-forecast-sheet-2026-11-22.html`.

**Context.** An organiser who uses our registration asks before the event how much the entries bring. The registration form already quotes each entrant a fee by its number of weapons, but that rule lived only in the browser (`RegistrationForm.svelte`), and nothing added the fees up. The entries record what was declared, not what was paid: payments are made to the organiser's account and never reach the database.

**Decision.**

- *Declared, not paid (R1).* The report counts the fees the entries declared. Every surface says so: „na podstawie zgłoszeń, nie wpłat”. It never claims a payment.
- *One fee rule, in the database (R1, R2).* `fn_registration_fee(weapons, fee, fee_2w, fee_3w)` gives the tier price when the event sets one, else the one-weapon fee times the weapons, else nothing; 0 or more than 3 weapons give nothing. The report applies it to every entry; the answer says which tiers were filled by the rule, and the page and the file say so in a note with the count of entries priced that way.
- *Equal shares (R3).* The fee of an entry in several weapons is split equally between its weapons for the weapon × gender table; nothing is rounded until it is shown, so the cells add up to the total exactly. Money is shown in whole amounts, because fees are whole; only such a share shows its fraction, up to two places („37,5 EUR”), so what is shown still adds up (change of 2026-11-22, `doc/plans/event-revenue-forecast-no-decimals-2026-11-22.html`).
- *What a key holder reads (R4–R6).* `fn_event_revenue_report(event, key)` answers only the holder of the event's live key (ADR-095 amendment of the same date) and NULL to any other key. With the key it returns the currency (PLN when the event states none), the three tier fees and, per entry, the registration id, the name as the entry list shows it, gender, the category the public list computes, the weapons and the fee: never a birth year, club, e-mail hash, edit token, country or fencer id (REVFC.08). Everything else on the page — totals by tier and by weapon and gender — is computed from that answer by one pure module (`frontend/src/lib/revenueReport.ts`) that the page and the spreadsheet both read.
- *The page and the file are one design (Q1 = A, R7–R9).* `register.html?event=…&view=revenue&k=<key>` mounts `<spws-revenue-report>`: a light document with the entry list's PL/EN switch. It offers a printable `.ods` written by `frontend/src/lib/revenueReportOds.ts` with `fflate`, with two tabs: the forecast on one A4 page, and the entries (the same table the page shows, its header repeated on every printed page). Every total in the file is a live formula that also stores its value, so an organiser who changes a fee sees every total follow. Printing the page gives basically what printing the file gives: A4 with 15 mm margins, the summary alone on page 1, the entries from page 2 with their header on every page and the file's column widths and total row, and the file's footer (event · title and „stan na …” · page X of Y) where the browser prints page-margin boxes (Chrome, Edge). A third tab, a roster to tick, was built and removed the same day on the user's word: the entries tab is that roster (change plan `doc/plans/event-revenue-forecast-entries-tab-2026-11-22.html`, rev 2).

**Alternatives considered.** *SheetJS*, already a dependency, writes values only: the totals would not follow a changed fee, and the file could not carry the print design. *A no-show scenario* (an expected percentage of absentees) was rejected: it would be an invented number in a report whose whole point is to be a count. *Payments* cannot be reported: they are not in the database.

**Consequences.** One fee rule serves the report; the form's quote in the browser stays as it is (the plan changes only what it names), so the two must agree, which test 141's REVFC.04 pins for the database side. A database without the function (PROD before its migration) answers an error that the page reads as „link not active”. pgTAP `141_event_revenue_report.sql` (REVFC.01–10), Vitest REVFC.11–31, the LibreOffice proof `doc/plans/event-revenue-forecast-sheet/tools/ods_check.sh`.

## Amendment (2026-11-22, FR-175 — the entry list can show the ranking place, switched per event)

**Status:** Accepted (signed off by the user 2026-11-22, with the picture sheet `doc/plans/entry-list-ranking-place-sheet-2026-11-22.html`). Plan `doc/plans/seeding-by-organiser-ranking-2026-11-22.html` (rev 1, release 2, signed in chat 2026-11-22); business decisions T1–T10 in `doc/plans/evf-seeding-for-evf-events-brainstorm-2026-11-22.html` (rev 3).

**Context.** Since FR-174 every start has a place in its organiser's ranking (`fn_event_seed_ranks`), and the seed files are ordered by it. Fencers asked to see that order before the event. A place belongs to one ranking list (one weapon, one gender, one category); an entry list showing every entry at once mixes many lists, and a number beside each weapon chip would mean nothing without saying which list.

**Decision.**

1. An administrator switches it on per event: `tbl_event.bool_show_seed`, off by default, a box in the event form's „Rejestracja SPWS” section, disabled while our registration is off; switching our registration off switches it off too. It is per environment: the CERT→PROD mirror never writes it (`fn_mirror_events_to_prod` names its columns one by one), and it is not in `vw_calendar`.
2. A visitor reads the places only through `fn_registration_entry_ranks(event)`: each start's place, seed order, the ranking's name and, for EVF's, when it was read; no rows for an event whose switch or our registration is off; never a birth year, points or a fencer id. It is on the visitor allowlist (test 52.7).
3. The list shows the place only once a weapon, a category and a gender are all chosen, and only when that list has a place for at least one listed entry: first in the line, under „#”. The list is then in seed order (a shared place in the seed order the files use), the entries without a place after it alphabetically, each with a dash. Clearing any of the three filters returns the list to the alphabet. A line under the list names the ranking and, for EVF's, the date it was read. The tiles count as before.
4. A place on another category's list is not shown: an entry the list shows under its declared category takes no place from the list of the roster's category (I30).

**Alternatives considered.**

1. The place beside each weapon chip without any filter — rejected by the user: without one list chosen the number confuses.
2. The header „EVF Rank” or „SPWS Rank” — rejected by the user as too long; „#” with the line under the list names the ranking.
3. The switch synced from CERT like the event's other details — rejected: it is an operational choice made where the event runs, as `bool_use_spws_registration` is after creation.

**Consequences.** New: migration `20261122000007_entry_list_ranks.sql` (the column, last, as the one statement holding the table lock; the function in PL/pgSQL so it is created before the column), pgTAP 140 (ELRANK.01–06), `fetchEntryRanks`, `fetchEventShowSeed`, `updateEventShowSeed` (`api.ts`), the `EntryRank` type, the box in `EventManager.svelte` and its handler in `App.svelte`, the „#” column and line in `EntryList.svelte`. Tests: ELRANK.07–08 (`api.registration.test.ts`), ELRANK.09–10 (`EventManager.test.ts`), ELRANK.11–20 (`EntryList.test.ts`); four test files' API mocks answer „no ranks”. The CERT→PROD reconcile report lists a switch set differently on the two environments under „Divergences NOT synced”, as it does `bool_use_spws_registration`. FR-175.

## Amendment (2026-11-22, FR-174 — the EVF read keeps places, and reads when the calendar says so)

**Status:** Accepted (signed off by the user 2026-11-22, with the picture sheet `doc/plans/seed-source-line-pixel-sheet-2026-11-22.html`). Plan `doc/plans/seeding-by-organiser-ranking-2026-11-22.html` (rev 1, signed in chat 2026-11-22); business decisions T1–T10 in `doc/plans/evf-seeding-for-evf-events-brainstorm-2026-11-22.html` (rev 3).

**Context.** An event EVF organises is seeded by the EVF ranking ([ADR-080](080-clean-roster-ftl-seeding.md) amendment of the same day). The read of the EVF ranking (FR-171) kept each ranked fencer but „never points, place or birth date”, and ran on the 3rd of each month, so a seed could be up to a month behind EVF. The read takes about a minute, which the user judged too long to run while an organiser waits for files. The 19 EVF events of 2026/27 end on 17 different days.

**Decision.**

1. The read also keeps each ranked fencer's place and points per weapon in `tbl_evf_ranking_place`, replaced in full by `fn_replace_evf_ranking_places`, which refuses a payload of fewer than 24 lists and then changes nothing. The read itself checks the 24 lists first and writes nothing at all from an incomplete read. Never a birth date (EVF publishes none).
2. `evf-ranking-sync.yml` wakes every day at 05:41 UTC. A scheduled run asks each database `fn_evf_ranking_read_due()` and reads only when it names a reason: seven days after an EVF event (time for EVF to update its ranking), the day before an EVF event that uses our registration, or 31 days after the last read (so July and August keep a monthly read). Not due: it stops before EVF is asked anything, without a message. A failed read leaves the last read where it was, so the read is due again the next morning; a changed event date needs nobody. A run started by hand always reads.
3. Nobody triggers a read from a page: not the organiser's download page, not the entry list.

**Alternatives considered.**

1. Reading on demand when files are generated (rev 1 of the brainstorm) — rejected by the user: a minute's wait at the venue.
2. A fixed weekly read — rejected: about 52 reads a year for 18 read days.
3. Keeping the monthly schedule beside the new rule — rejected: two schedules for one job; the 31-day line covers what it did.

**Consequences.** FR-171's „never points, place or birth date” becomes „never a birth date”. About 18 reads a season instead of 12, each reported on Telegram with its reason. Changed: `python/tools/extract_evf_given_names.py` (`ranking_places`, `build_places_sql`, `run_if_due`, `--if-due`), `.github/workflows/evf-ranking-sync.yml`, the workflow catalog page. Tests: EVFSEED.01–07 and 16 (pgTAP 139), EVFSEED.17–22 (`test_given_names_sync.py`; RFNAME.24/26/27, EVFCTRY.04 and RNAT.14 amended for the places step). FR-174.

## Amendment (2026-11-22, FR-173 — a name list under SURNAME; the birth year stays the entrant's own)

**Status:** Accepted (signed off by the user 2026-11-22, with the picture sheet). Plan `doc/plans/registration-name-list-under-surname-2026-11-22.html` (rev 1, signed in chat 2026-11-22, P1–P4 A); the business decisions D1–D12 are in `doc/plans/registration-autocomplete-brainstorm-2026-11-22.html` (rev 2).

**Context.** Measured read-only on PROD on 22 Nov 2026: our fencer table holds 373 fencers, the EVF ranking (FR-171) 2,680, 123 of them on both. Of the 196 entries made so far, 127 were linked by an exact name and year; 6 had the name of a fencer we hold but another year; 42 were people known only to the EVF ranking (49 entries come from abroad); 3 had their two names exchanged; 18 were on neither list. A list offered while the surname is typed would have offered the right person to 178 of them. The name matching under all of this had a damaged letter table (I27, repaired the same day by migration `20261122000004`), so a name typed without its accents was not found.

**Decision.**

1. **The list (D1, D3, D8).** From the second typed letter, 200 ms after the last keystroke, the form asks `fn_registration_name_suggestions` (migration `20261122000005`) for at most eight people whose „surname given name” or „given name surname” starts with what was typed, Polish letters and case folded (`fn_fold_name`). It draws on `tbl_fencer`, then the EVF ranking (a person on both comes once, from our table), then earlier entries of people on neither. Each row shows the name, the age category in the event's season, the country and where the person comes from. The filter runs in the database: a visitor never receives the whole list, and `tbl_evf_ranking_fencer` keeps no grant to a visitor.
2. **The birth year stays the entrant's own (D2, the user's rule).** The list never shows a birth year and a pick never fills one. The year a person gives is the only check that stands between an entry and somebody else changing it, a known trade-off the user keeps. The function returns no birth year and no id (RFAC.10).
3. **A pick (D4–D6, D12).** A pick fills surname, given name (in the name form of the 2026-11-21 amendment), gender, country when it is a fencing code, and the club when the box is empty; it ticks no weapon. The cursor moves to the year box, whose grid opens on the decade of the person's age category; every other decade stays one tap away.
4. **„Dalej” is unchanged (P1).** The exact match, the reversed-name and year questions, the consent and the save run as before on the name and the year the entrant gives. A pick links nobody by itself.
5. **A person already entered (D7, the user's rule).** The row carries „już na liście”; the pick opens nothing. The earlier entry is reached on „Dalej” by name and year, as before.
6. **How the name arrived (D10, P2).** `tbl_registration.txt_name_source` holds TYPED, ROSTER, EVF or ENTRY. After a new entry is saved, the form records the source with `fn_set_registration_name_source`, authorised by that entry's edit token, when both names are still the ones the pick wrote; a failure leaves TYPED and never stops the entry. The administrator's „Edytuj” shows it as one read-only line. The PROD → CERT copy of an event's entries (`python/pipeline/promotion/refresh.py`, `fn_replace_event_registrations`) carries it, so CERT and a LOCAL mirror show the same (I28, found while building; RFAC.34–35).
7. **The browser's own list (D9)** is switched off on the surname box only; the given-name box keeps `autocomplete="given-name"` (RFNAME.15 amended).
8. **Not in this work (D11).** The administrator's „Edytuj” offers no list: a linked entry's name is locked there on purpose.

**Alternatives considered.**

1. **The whole list sent to the page once** (D3 B). Instant, but every visitor's browser would hold about 2,930 names with countries and categories. Rejected.
2. **The pick fills the birth year** (the brainstorm's rev 1). Rejected by the user: the year is the only check on an entry, so it must come from the person entering.
3. **The year question narrowed to the picked fencer** (P1 B). Deferred: it changes the question ladder, which exists so that software never chooses between namesakes; its own plan if wanted.
4. **The source written by the saving function** (P2 B). Rejected: a 13th argument and a full rewrite of `fn_create_registration`, the function every entry depends on, for one optional column.

**Consequences.** New: migration `20261122000005_registration_name_suggestions.sql`; `frontend/src/components/NameSuggest.svelte`; `supabase/tests/138_registration_name_suggestions.sql` (RFAC.01–12); `frontend/tests/NameSuggest.test.ts`, `frontend/tests/YearPicker.test.ts`. Changed: `RegistrationForm.svelte` (the surname box, the pick, the source after the save), `YearPicker.svelte` (`hintDecade`, `focusBox`), `EntryEdit.svelte` (the source line), `fn_replace_event_registrations` and `refresh.py` (the copy keeps the source), `api.ts`, `types.ts`, `birthYearRange.ts` (`vcatDecade`), both locale files, the anon allowlist (52.7, `check-security-posture.sh`). FR-171's „read by the jobs only” no longer holds: the EVF table has one visitor-facing reader, which returns no birth date (EVF publishes none) and at most eight rows. The picture sheet `doc/plans/registration-name-list-sheet-2026-11-22.html` shows the form unchanged until two letters are typed.

## Amendment (2026-11-22, FR-171 — an entry without a country takes it from the EVF ranking)

**Status:** Accepted (signed off by the user 2026-11-22).

**Context.** Entries made before release 3 have no country, and a foreign entrant who leaves „Polska” untouched is recorded as POL. On 21 Nov 2026 Łomianki (PEW5efs-2026-2027) held 105 PROD entries, one with a country. The public EVF ranking publishes each ranked fencer's country on every row, as a fencing code except EVF's own `OTH`, and no birth date on any row; its rows carry no gender or category either, which are the list's own. The monthly read kept given names only (FR-167). Plan: `doc/plans/evf-ranking-country-lomianki-2026-11-21.html` (rev 1, D1–D6 A). FR-171.

**Decision.**

1. **The read keeps the ranked fencers (D1 A).** The monthly job, renamed `evf-ranking-sync.yml`, sends each environment the insert-only given names as before, then each ranked fencer's EVF id (a UUID), surname, given name, gender and category (from the list read) and country, into `tbl_evf_ranking_fencer` (migration `20261122000001`), inserted or updated by EVF id and never deleted. Never points, place or birth date. The table starts empty and only the job fills it, so no ranked fencer's name is committed; row security is on and no visitor or signed-in user may read it.
2. **The fill rule (D5 A).** `python/tools/fill_registration_country.py` gives an entry a country only when exactly one ranked fencer has its name (titles, case and diacritics folded), of the same gender, whose EVF category is the one the declared year gives in the event's season or the season before. Setting a country links nothing; identity still rests on the birth year.
3. **What is never written (D2 A, D4 A).** A code outside `tbl_fencing_country` (EVF's `OTH`) and any entry that already has a country; a roster nationality that differs is not a reason to skip (D3 A), and the roster is not touched (ADR-106).
4. **How it writes.** Without `--apply` it only reads and prints, per entry, what it would do. With `--apply` one statement sets the countries on the entries that still have none and returns each changed row, so a second run sets nothing. PROD first; CERT takes the countries at its next PROD → CERT copy (D6 A, RFCTRY.21).

**Consequences.** On LOCAL, with Łomianki's 105 PROD entries copied in and a live read of 2,680 ranked fencers, the dry run proposed 80 countries, the same 80 entries and codes as the plan's list, and a second run after `--apply` proposed none. The rehearsal found that EVF ids are UUIDs and that rows carry no gender or category, both now pinned by tests. Tests: pytest EVFCTRY.02–08 (`test_given_names_sync.py`, `test_fill_registration_country.py`), pgTAP EVFCTRY.01 (`134_evf_ranking_fencer.sql`); RFNAME.24 and RFNAME.27 amended for the second statement and the renamed workflow.

## Amendment (2026-11-21, release 4 — a signed-in administrator edits an entry; a linked entry's correction reaches the roster)

**Context.** On 21 Nov 2026 two entries' impossible birth years (47 and −1972) were corrected on PROD by hand, through the database. FR-166 had given the administrator „Usuń” but nothing to correct an entry. Six of PROD's 127 linked entries declare a year other than the roster's, and nothing showed it. On 22 Nov the user asked that a correction of a linked entry also reach the fencers table. Plan: `doc/plans/registration-form-names-year-country-2026-11-21.html` (rev 10, release 4); sheet: `doc/plans/registration-admin-edit-release-4-pixel-sheet-2026-11-21.html` (§05, R1–R3 A; I25 A). FR-170.

**Decision.**

1. **„Edytuj” beside „Usuń”.** On the entry list reached from the admin calendar (the route of FR-166), each row carries „Edytuj” beside „Usuń”. A visitor sees neither, and a visitor's list reads no entry details.
2. **Every declared field.** The dialog (`EntryEdit.svelte`) edits surname, given name, gender, birth year, weapons, club and country (D2 A). A linked entry's name is locked, because the database keeps the roster's name for it (2026-10-03 amendment).
3. **The roster's year is shown.** For a linked entry the dialog shows the roster's birth year beside the declared one, and the signed-in list marks an entry where they differ with ≠ (D5 A).
4. **A linked entry's correction reaches the roster.** For a linked entry only (R1), what the save changed reaches the roster in the same transaction (R2): the birth year, marked as confirmed (`fn_update_fencer_birth_year`); the gender (`fn_update_fencer_gender`); and the country, as the event season's `ADMIN` row in `tbl_fencer_nationality`, never `tbl_fencer.txt_nationality` (R3). The club stays the entry's own (migration `20260913000001`). A field the save left as it was is not copied. Before „Zapisz” the dialog shows the roster's new year and any category change. A birth-year change queues the fencer's events for recompute ([ADR-072](072-cdc-recompute-debounce.md)), and the audit trigger logs the roster change. §1's read-only invariant was already replaced by [ADR-093](093-registration-as-birth-year-source.md), which lets a public registration only propose a change to a confirmed year and leaves applying it to an administrator (`fn_apply_identity_override`). This is a second administrator's path, a correction typed in the entry dialog; the public paths are unchanged.
5. **One function writes both.** `fn_update_registration_as_admin` (SECURITY DEFINER, migration `20261122000003`) replaces the admin application's direct `UPDATE` of `tbl_registration`, for signed-in users only: anon has no `EXECUTE`, and the body checks the role. The table's own rules still decide: the name form, the roster's name, the season's year range and the country code. A refused write anywhere refuses the whole save.
6. **A refused save keeps the dialog open** with the reason: the year's range line, „Takie zgłoszenie już istnieje.” for a rename into another newcomer's identity, or a general failure otherwise. An edit never links or unlinks, and never touches the consent record or the fencer's edit link.
7. **On a phone** a name too long for its row ends in „…”, and a signed-in row puts its actions on a line of their own (I25 A).

**Consequences.** An entry, and with it the fencer's roster record, is corrected from the list in one dialog, without a visit to the database. New: migration `20261122000003`; `EntryEdit.svelte`; `fetchAdminEntryDetails`, `updateRegistrationAsAdmin` and `fetchEventSeasonEndYear` in `frontend/src/lib/api.ts`. Tests: Vitest RFADM.01–08, 13–15 and 23–25 (`EntryEdit.test.ts`, `EntryList.test.ts`, `api.registration.test.ts`); pgTAP RFADM.09–12 (`133_registration_admin_edit.sql`) and 16–22 (`135_registration_admin_edit_roster.sql`). Relates to ADR-093 (who may move a confirmed year), ADR-072 (recompute on a birth-year change) and [ADR-033](033-fencer-gender-identity-enhancements.md) (the roster's gender is authoritative; an administrator's correction is not an import).

## Amendment (2026-11-21, release 3 — the entrant declares a country; the list shows its flag)

**Context.** Foreign veterans register for SPWS events, and the organizer's start files wrote every entrant as POL. The form had no country, so a German entrant reached the fencing software as Polish and had to be corrected by hand. Plan: `doc/plans/registration-form-names-year-country-2026-11-21.html` (rev 10, release 3); sheet: `doc/plans/registration-country-release-3-pixel-sheet-2026-11-21.html`. FR-169.

**Decision.**

1. **A pick-list, not free text.** The form asks for a country from the 207 fencing codes, Polska chosen at the start (`CountryPicker.svelte`, `frontend/src/lib/fencingCountries.ts`). It searches the Polish and English names, the code and a few common other names (Anglia, England, Great Britain, Holandia, Holland, Czech Republic); nothing else can be stored.
2. **The code is stored and checked.** The entry stores the three-letter code in `tbl_registration.txt_country`, which refers to `tbl_fencing_country` (each code with its flag's two-letter code, or none for AIN and TPE); an entry may have none. Every write path carries it: `fn_create_registration`, `fn_update_registration`, `fn_replace_event_registrations` and the PROD → CERT copy (migrations `20261121000004`, `20261121000005`). The code table is read by no visitor; the form carries the same list, and a test compares the two.
3. **The list shows the flag alone** at the end of the line, 18 px, labelled with the country's name; a code without a drawn flag shows its letters in small type; no country, nothing. The flag column and the filter appear only when an entry has a country, so a list without any is unchanged to the pixel.
4. **„Kraj” filter.** It lists the codes present, codes alone, and works together with the weapon, category and gender filters (FR-165).
5. **Consent `v1.2`.** The country is processed under the contract (Art. 6(1)(b)) and is shown on the public entry list; the consent screen says both.

**Consequences.** Every stored entry keeps no country and shows as before; the organizer's files take `Nation` from the entry ([ADR-080](080-clean-roster-ftl-seeding.md) amendment of the same day). Tests: Vitest RFCTRY.01–17, 24–27 (`fencingCountries.test.ts`, `CountryPicker.test.ts`, `RegistrationForm.test.ts`, `EntryList.test.ts`, `api.registration.test.ts`, `ftlSeedExport.test.ts`), pgTAP RFCTRY.18–23 (`132_registration_country.sql`), pytest RFCTRY.21, 24–26.

## Amendment (2026-11-21, release 2 — a declared birth year lies inside its season's range)

**Context.** On 21 Nov 2026 PROD held two impossible declared years, 47 (the entrant typed her age) and −1972 (a minus sign the number box accepted), both shown as V4; they were corrected by hand the same day. The box accepted any integer, and nothing below the form refused one. Plan: `doc/plans/registration-form-names-year-country-2026-11-21.html` (rev 10, release 2); sheet: `doc/plans/registration-birth-year-release-2-pixel-sheet-2026-11-21.html`. FR-168.

**Decision.**

1. **The range.** A declared birth year lies between this year minus 120 and the event's season's later year minus 30, the V0 rule itself (`fn_age_category` gives no category under 30): 1906–1997 for 2026/27 in 2026.
2. **Computed, never fixed.** Both edges are computed on every use: the form from the season and the clock (`frontend/src/lib/birthYearRange.ts`), the table from `fn_registration_birth_year_bounds(season end year, today)`. 2031/32 in 2031 gives 1911–2002; the tests pin both.
3. **The form offers only those years.** Focusing or clicking the box opens a decade grid on the decade of the year in the box, else of a 50-year-old; it pages by decade as far as the range reaches, greys out years outside it, shows the range and the chosen year's category, and keeps focus in the box while pressed (`YearPicker.svelte`). Typing still works, digits only, four at most, and closes the grid; a year outside the range shows a line under the box naming the range, and „Dalej” stays off.
4. **The table refuses any other year** on every write path — the visitor's create and edit, an administrator's direct update and the PROD → CERT copy (`trg_registration_birth_year_range`, migration `20261121000003`) — naming the range in its refusal (`REG_BIRTH_YEAR_OUT_OF_RANGE`), which the form shows as the same line.

**Consequences.** An impossible year can no longer reach the entry list or the organizer's files. Stored rows are not re-judged; on release none on PROD (195) or CERT (90) is outside the range. A mistyped year inside the range still creates a second unlinked entry. Two older tests change their fixtures: 75.15 declares 1910 instead of 1902, and 76.9 writes its below-V0 row with the rule switched off, because the export must still leave such a stored row out. Tests: Vitest RFYEAR.01–06 (`birthYearRange.test.ts`, `RegistrationForm.test.ts`), pgTAP RFYEAR.07–10 (`131_registration_birth_year.sql`), each range pinned for 2026/27 and five years on.

## Amendment (2026-11-21 — a declared name is stored in one form, a title is kept apart, reversed fields are asked about)

**Context.** On 21 Nov 2026 PROD held 193 entries. Eleven newcomers' given names were not in the form the organizer's files use, two carried a title the Austrian and Hungarian way (written with the surname), and four newcomers had typed their given name into the surname box. The 2026-10-03 amendment kept an unlinked registration's name „as typed”. Plan: `doc/plans/registration-form-names-year-country-2026-11-21.html` (rev 10, release 1); sheet: `doc/plans/registration-names-release-1-pixel-sheet-2026-11-21.html`. FR-167.

**Decision.**

1. **One name form for a newcomer.** The surname is stored in capitals, the given name in title case by the rule the organizer's files use (`pythonTitle` / `fn_python_title`), spaces trimmed and collapsed. The letters remain the fencer's; only case and spacing are written. This replaces „as typed” in the 2026-10-03 amendment for unlinked registrations; a linked registration still takes the roster's name. The form writes the form when a box is left and on „Dalej” (`frontend/src/lib/registrationName.ts`); `trg_trim_registration_names` writes it on every write of an unlinked row (`fn_registration_canonical_names`, migration `20261121000001`), and `fn_registration_realign_names` rewrote the rows already stored once.
2. **Titles.** A title — dr, ddr, prof, ing, mag, mgr, dipl-ing, doc — at either end of either box is moved in front of the surname in one written form („Dr. KOVÁCS”) and is ignored by every name comparison: the identity lookup, the unmatched-entry dedupe, the entry list's order and search (`fn_name_without_title`, `surnameWithoutTitle`).
3. **Reversed fields.** When nobody matches and the surname box holds a known given name while the given-name box does not, the form asks once whether the fields are reversed; either answer is believed. Known given names are the fencer table's, read live, and the EVF ranking's, held in `tbl_common_given_name` — given names only, insert-only, `service_role` only, refreshed monthly by `given-names-sync.yml` (`python/tools/extract_evf_given_names.py`). A visitor receives two yes/no answers from `fn_registration_name_check` and never the lists.
4. **Read-back.** The newcomer's name check offers „Popraw” beside its two buttons; the name boxes carry `autocomplete` marks.

**Not done, on evidence.** A spelling question: on the EVF ranking it would wrongly ask 5 to 9 in 100 correctly spelled foreign fencers. A hand-written names list: run against PROD's 193 entries it changed no answer.

**Consequences.** The entry list shows one form for every newcomer; a titled fencer stands under the surname; a fencer we hold is unaffected. On release the one-off rewrite changed 12 PROD entries and 1 CERT entry, with no collisions on `uq_registration_unmatched_identity`. Stored reversed entries stay as they are; correcting them is the administrator's edit (FR-170). Known limitation: a page cached from before the release re-submitting a titled newcomer through the matched branch could miss its twin, since it sends the surname unwritten. Tests: Vitest RFNAME.01–16 and 27, pgTAP `130_registration_names.sql` (RFNAME.17–23), pytest RFNAME.24–27.

## Amendment (2026-10-03 — a linked registration carries its fencer's roster name)

**Context.** "STANISLAWSKI ALBERT" registered for PPW1-2026-2027 on 20 Sep 2026. He is #282 STANISŁAWSKI Albert. The public entry list (`vw_registration_entry_list`) and the FTL export read the registration's own name. So linked entrants appeared without their Polish letters, in the case they typed, or with the name fields swapped ("MACIEJ SPLAWA - NEYMAN"). Ten linked PPW1 registrations differed from the roster that day.

Registrations made before the lookup started folding names (migration `20260925000001`, `fn_fold_name`) were never looked up again. Seven of them stayed unlinked although a folded name reaches their fencer. Among them were BUJKO Paulina and STANISŁAWSKI Albert, whose declared years therefore never reached the Birth-year review. They were linked on PROD on 3 Oct, one guarded statement, with the form's rule: MADDEN Gerard's declaration against a confirmed year became a PENDING proposal. KIEROŃSKI Tomasz got no proposal, by decision P7.

**Decision.** Once `id_fencer` is set, the registration's surname and first name are the fencer's roster name, whatever path links or edits it:

- `fn_create_registration` with a fencer;
- `fn_confirm_registration_identity`;
- `fn_update_registration`, which still changes everything else;
- an admin write;
- `fn_replace_event_registrations` on the CERT refresh.

A fencer renamed on the roster renames his linked registrations. An unlinked registration keeps the name as typed, and unlinking keeps the last name. Two `SECURITY DEFINER` triggers enforce it: `trg_registration_roster_name` on `tbl_registration` and `trg_fencer_name_to_registrations` on `tbl_fencer`. Migration `20261003000015` adds them and aligns the registrations already linked.

**Consequences.** The entry list and the export show the roster's spelling, diacritics included. The roster stays the authority on a name: a wrong roster name is corrected on the fencer, and it reaches every linked registration. pgTAP `101_registration_roster_name.sql` (REGNAME.01–09).

## Amendment (2026-09-02 — whose account the fencer pays into)

§6 described a single association account. It was a module constant compiled into the frontend
bundle, and the `payee` / `iban` attributes that were supposed to vary it were set by nobody:
`register.html` passed empty strings and the calendar modal passed nothing. Every event therefore
showed the same account, which is why an organizer other than SPWS could not run registration at all.
Nothing validated it either — on 2026-09-02 it turned out to be storing the domestic NRB under an
IBAN label, scoring 73 on the ISO 13616 check instead of 1.

### (a) The account is data, resolved event → organizer

`tbl_organizer` gains `txt_payee` / `txt_iban` (the default) and `tbl_event` the same two (the
override). `vw_calendar` resolves them and reports which level answered as `txt_payment_source`
(`EVENT` / `ORGANIZER` / `NONE`), so the admin UI states the account in force rather than inferring it
from whether a field looks empty. Both fields resolve **together** from one level: a per-event payee
with an organizer IBAN would put the right name on the wrong account.

### (b) The IBAN is vetted, not trusted

The system never handles the money — it publishes transfer instructions and does not track whether a
transfer arrives (§4). What it publishes is the account a fencer is asked to pay into, and once that
became admin-typed a typo would send the fencer's own transfer astray. `fn_is_valid_iban` implements
ISO 13616 and is enforced by a `CHECK` on both tables, so no caller can store an invalid value; the
editor repeats the check inline so the failure is understood at the field rather than arriving as a
constraint violation. Deliberately generic rather than `PL`-only — an organizer abroad is plausible.

### (c) Registration cannot be enabled without an account

This changes what the decision guarantees. Registration exists to support collecting a fee; enabling
it with nowhere to pay is a configuration mistake rather than a legitimate state — the fee cannot be
quoted against anything and the entrant reaches the end of the flow with nowhere to send it.
`trg_registration_needs_account` refuses `bool_use_spws_registration = TRUE` unless a payee **and** an
IBAN resolve. A trigger rather than a check inside `fn_update_event`, so no caller routes around it:
not the admin RPC, not a promotion, not a hand-written statement.

An earlier draft had the flow *skip* the payment step when no account resolved. Withdrawn by the
user: there must always be an account, which is why this blocks instead.

### (d) Blank is blank

NULL, empty and whitespace-only collapse to NULL on write, so one definition of absent serves the
resolution, the toggle guard and the CERT→PROD fill-blank policy alike. Without it a payee of `'   '`
would satisfy the guard. See ADR-086's 2026-09-02 amendment for the ownership tier and the
consequence — a field cannot be locked empty on PROD.

## Amendment (2026-09-02 — the amount is quoted in the event's currency)

§6 said the payment step shows the fee. It did not say in what, and the page answered with a
literal `PLN` in four places: the fee derived on step one, the amount row of the payment panel,
that row's copy button, and *copy everything*. `tbl_event.txt_entry_fee_currency` has existed
since March 2026 (FR-48, migration `20260327000004`), the event editor offers PLN/EUR/USD beside
the amount, `fn_create_event` and `fn_update_event` persist it, the EVF import writes it and the
PROD mirror carries it. Every writer honoured the column; the calendar card read it. Only the
registration page — written later and in isolation — never received it, because
`RegistrationEventInfo` did not carry the field at all, which left the literal as the only
option available to the template.

The fee is now `$derived` from the event once and used by all four sites. An event that states
no currency reads as `PLN`, which preserves exactly what the 25 events carrying NULL already
showed; blank and whitespace-only are treated as unstated, consistent with the payment fields
amended above, though a closed `<select>` means the editor cannot currently produce one.

The **display and the clipboard must agree** is the operative rule, and it is the reason this was
worth more than a cosmetic fix: a fencer pastes what the copy button gave them rather than what
they read, so a euro-priced event was putting a złoty figure into a real bank transfer. Vitest
covers the first screen, the payment panel, both copy paths and the unstated fallback; pgTAP 8.25
pins the one link that had never been asserted — that `vw_calendar`, the sole route by which the
public page learns anything about an event, exposes the column and passes an unstated value
through as NULL rather than coalescing it.

## Amendment (2026-08-28 — correcting a declaration; one row per entrant)

Three defects found while PPW1-2026-2027 was live and taking real entries, and one new
public path. §§1, 3, 5 (read-only invariant, BY reconciliation matrix, schema shape) still
hold; §2's *write* semantics gain an edit path, and §4's threat assessment is confirmed
rather than changed.

### (a) Declared names are stored whitespace-normalised

`tbl_fencer` has carried `trg_trim_fencer_names` since migration `20260503000004`.
`tbl_registration` never got the equivalent, and the live form validated with
`surname.trim()` while submitting the raw string — so two of the first fourteen PROD
entries were stored as `"Gary "` and `"KUCIĘBA "`. Migration `20260828000001` adds
`trg_trim_registration_names` and backfills. The form now normalises at its own boundary
too, as `20260503000004` paired with the admin modal.

The blast radius was narrower than first assumed and is recorded here so it is not
re-derived: the FTL seed file was never affected, because
`ftl_seed_export.to_canonical_name()` already strips on export, and dedupe was never
affected, because its arbiter normalises with `upper(btrim(...))`. Only what we store and
publish was wrong.

### (b) One entrant holds one row per event, whichever branch writes it

§5's `UNIQUE(id_event, id_fencer)` and the partial index added on 2026-08-17 arbitrate on
**different** keys, and nothing spanned them — so one person could hold a matched *and* an
unmatched row for the same event, both reaching the public roster and the organizer's seed
file. Reachable in both directions, and by design rather than accident: an unmatched
newcomer's `tbl_fencer` row is created while registration is still open, and the form
deliberately treats a failed lookup as "no match" so a network blip never blocks an entry.

Migration `20260828000002` makes each branch absorb the other's twin for the same declared
identity before inserting. **Promotion is preferred over delete-and-insert** — `ts_created`
and the consent stamp are the RODO evidence and consent was given at the first submission,
so that row survives and merely gains its fencer link. Where a matched row already exists
for that fencer, the redundant unmatched twin is removed instead. Both live environments
were checked before shipping and held none.

### (c) A fencer may correct a declaration they already submitted

§2 gave `tbl_registration` a single public write path. That path dedupes an unmatched
entrant **by the declared name and birth year**, so re-submitting a corrected spelling
inserted a *second* row rather than fixing the first — demonstrated on LOCAL, where
`KOWALKSI Adam` and `KOWALSKI Adam` ended up side by side. Adding a forgotten weapon always
worked, because that leaves the arbiter untouched.

Migration `20260828000003` adds `uuid_edit_token` and `fn_update_registration`, which
updates **by primary key** and so can change the declared name and birth year. It enforces
the same D10 window, never touches `id_fencer` (the link is re-derived at ingestion, §3),
never restamps consent, and raises rather than merging when a correction collides with
another entry at the same event. `id_registration` cannot authorise this on its own —
`vw_registration_entry_list` publishes that column.

**The handle is short-lived and deliberately not persisted.** It lives in the page's memory
and is gone when the form unmounts; a returning fencer re-enters the tuple they declared,
which upserts onto their row and mints a fresh handle. So re-submission **rotates** the
handle, which is the mechanism rather than a side effect.

The rejected alternative was persisting it in `localStorage`. That bought one property —
only the row's first registrant could rename it — and cost a real one, because
`localStorage` is per-origin and per-device: a fencer who registered on a phone could not
correct from a laptop, and `register.html` on GitHub Pages and the CMS-embedded element
cannot see each other's storage. The property it bought was also protecting a secret that
is not secret: `fn_match_registration_fencer` is anon-callable and answers **per birth
year, before any write**, so an exact birth year is recoverable in about ten silent probes
(verified on LOCAL). §4's assessment is therefore unchanged — this widens no boundary that
was closed — but its defence **(d)** is now a genuine gap, recorded below.

## Amendment (2026-08-17 — the unmatched fencer registers; register.html is PROD-only)

Two corrections, made while opening PPW1-2026-2027 for entry. §§1, 3, 5 (read-only
invariant, BY reconciliation matrix, schema) are untouched; §2's *gating* changes and
§7(c)'s credential injection was **wrong in a way that silently misrouted every entry**.

### (a) A non-exact match no longer requires email — it registers

§2's Model B table routes Paths B/C/D through "one magic-link click". Phases 4/5 never
shipped, so the form did the only other thing it could: it rendered a *"email verification
is coming soon — please contact the organizer"* panel and **wrote nothing at all**. Every
newcomer, and everyone whose stored birth year was an ingestion estimate rather than a
confirmed value, was refused outright.

That inverts the ADR's own purpose. §Context justifies this subsystem by the birth years it
would collect; the population whose BY we most need is precisely the population the form
turned away.

**A miss now continues to RODO and is written with `id_fencer` NULL.** No email, no gate.

The security argument is §4's own: email *"proves inbox control, not identity — it is
friction + accountability, never load-bearing for integrity."* Removing it therefore costs
nothing the ADR ever claimed for it. The four real defences are all intact — (a) the
read-only invariant, (b) the confirmed-BY-sacrosanct rule, (c) the organizer's venue check,
(d) the results-based ranking, under which a fake entry that never fences scores nothing.
The worst case is unchanged from §1: a junk, ephemeral, deletable `tbl_registration` row.

Nothing downstream needed changing, which is the strongest evidence the design anticipated
this:

- `fn_create_registration` already takes `p_id_fencer INT DEFAULT NULL` and inserts it.
- `vw_registration_entry_list` joins `tbl_event` and `tbl_season` — **not** `tbl_fencer` — so
  an unmatched registrant appears on the public roster with a derived age category.
- `python/pipeline/ftl_seed_export.py` already declares `id_fencer: int | None` and
  interleaves unranked registrants by `ts_created`.

So the declaration reaches both the roster and the organizer's seed file without
`tbl_fencer` ever being written. The real fencer row is still created at ingestion (§3),
where the declared BY feeds the existing reconciliation machinery unchanged.

Verified end to end against PROD before the link was shared: a fencer absent from
`tbl_fencer` completed the flow, `SELECT count(*) FROM tbl_fencer` for that surname returned
**0**, and the row surfaced on `vw_registration_entry_list` with a server-derived `V1`.

The `reg_verify_*` locale keys are retained, not deleted — Phases 4/5 will reuse them when
magic-link delivery ships. Email then becomes an *optional* strengthening of an entry that
already exists, rather than a precondition for making one.

### (b) `register.html` receives PROD credentials only

§7(c) settled that `register.html` is a CE-bundle artefact whose credentials are injected by
`release.yml`. It did not say **which** credentials, and the workflow injected all four
attributes — both the CERT and the PROD pair.

`RegistrationElement.svelte` resolves its client as `(supabaseCertUrl || supabaseProdUrl)`.
A populated CERT pair therefore always won, and **every registration made through the public
link would have been written to CERT** while the page looked entirely healthy to the fencer.
The component's own comment asserted that "build-time sed picks one pair per deploy target";
no such per-target selection existed.

`release.yml` now blanks `supabase-cert-*` for `register.html` and injects the PROD pair
only. `index.html` keeps both — it exposes a runtime admin environment toggle; this page has
none by design (§6), so it gets exactly one environment. Blanking rather than omitting is
required: the build's *"no localhost in dist"* guard would otherwise fail on the committed
LOCAL defaults.

This defect is invisible to tests and to inspection of the rendered page. It was caught only
by registering once against the deployed URL and then querying **both** databases.

### (c) Smaller corrections shipped in the same change

- **Gender no longer defaults to `M`.** A woman who never touched the select was silently
  recorded male — into her sub-ranking category, the public entry list and the FTL seed. It
  is now a declared value, required before Continue.
- **Write failures surface.** `fn_create_registration` RAISEs once the D10 window guard
  trips; the rejected promise previously left the fencer pressing a button that did nothing.
- **One Back step from RODO**, so a mistyped birth year can be corrected without re-entering
  the form.
- **A soft already-registered warning**, read from `vw_registration_entry_list` before the
  write. It is a warning, not a constraint — see Open items.
- **Payment details are real.** The IBAN was empty on both surfaces (no workflow ever filled
  `register.html`'s `iban=""`, and `CalendarView` passes no payment props at all), and three
  separate `'SPWS'` defaults overrode the full registered account name a transfer is matched
  against. Both now come from `frontend/src/lib/orgPayment.ts`, where an empty prop means
  "use the association details". The transfer note follows the association's stated
  convention — first name, surname, weapon, age category — with the event code retained,
  since several rounds share one account.
- **The payment deadline is quoted, not described.** It reads
  `COALESCE(dt_registration_deadline, dt_start)` — the same expression the D10 guard
  enforces — instead of the previous hand-written "12 hours before the event starts", which
  corresponded to no rule in the system.

### Open items

1. ~~**`UNIQUE(id_event, id_fencer)` does not constrain unmatched rows.**~~ **Resolved
   2026-08-17**, migration `20260817000001_registration_unmatched_dedupe.sql`. Postgres treats
   NULLs as distinct, so the hole described in §5 became *reachable* the moment unmatched rows
   could be written. It is now closed by a partial unique index
   `uq_registration_unmatched_identity` on
   `(id_event, upper(btrim(txt_surname)), upper(btrim(txt_first_name)), int_birth_year)
   WHERE id_fencer IS NULL`, with `fn_create_registration` branching on `p_id_fencer IS NULL`
   because a single `INSERT` cannot carry two `ON CONFLICT` arbiters. The key is normalised the
   way `fn_match_registration_fencer` normalises, so the matcher and the constraint agree on
   what "the same person" means, and birth year is part of it by design (§2) — a same-name
   namesake born in a different year keeps their own row. The unmatched branch deliberately
   does **not** update `int_birth_year`: it is part of the arbiter, so a different year is a
   different entrant rather than an edit. Pinned by pgTAP 49.28–49.31; 49.21 (distinct
   unmatched entrants never collide) passes unchanged, since it registers two *different*
   people. Existing duplicates are collapsed by the migration keeping the highest
   `id_registration` per identity — the most recent submission is the entrant's current
   intent, and is the row the upsert would have produced.
2. ~~**Club is collected and discarded.**~~ **Resolved 2026-09-13**, migration
   `20260913000001_registration_club.sql`. `tbl_registration.txt_club` now exists and is
   populated by both write RPCs; `fn_ftl_export_entries` returns it to the token-gated
   organizer export, and `vw_registration_entry_list`/`fn_ftl_roster` are unchanged, so the
   public roster still never sees it. This did invert the consent text as predicted — *"Klub
   — tylko do plików startowych · nie zapisujemy"* became untrue the moment the value was
   stored — so `CONSENT_VERSION` moved `v1.0` → `v1.1` rather than being edited under an
   unchanged stamp. See [ADR-080](080-clean-roster-ftl-seeding.md) amendment (f) and
   [ADR-078](078-gdpr-data-handling.md) §1 for the full detail.
3. **Whether registration should be accepted after the advertised deadline.** Raised as a
   revenue question and explicitly deferred by the user on 2026-08-17. The D10 guard is
   enforced in the database, so this is not a copy change. **Recommendation:** gate the guard
   on `dt_start` rather than the deadline, leaving `dt_registration_deadline` as the
   advertised date — the same decoupling [ADR-084](084-calendar-quarter-barrel-event-card.md)
   applied to the entry list. Not yet decided.

### Corpus audit

- [ADR-078](078-gdpr-data-handling.md) — **relates, unchanged.** Its processing table still
  lists the salted email hash with a lawful basis; that column simply stays NULL until
  Phases 4/5. No data is now collected that the table does not cover. (Its "payment reference
  + paid/unpaid status" row remains inconsistent with §4, which states payment is not tracked
  digitally — a pre-existing discrepancy, flagged, not fixed here.)
- [ADR-080](080-clean-roster-ftl-seeding.md) — **relates, strengthened.** Its population rule
  is "every row of `tbl_registration`". Unmatched fencers now produce rows, so the seed
  covers entrants it previously could not have seen.
- [ADR-083](083-server-enforced-authorization.md) — **relates, one factual drift.** It states
  that `fn_create_registration` and `fn_match_registration_fencer` are "the entire server
  surface" of this flow. The form now also reads `vw_registration_entry_list` for the
  duplicate warning. No new grant was needed — that view already grants SELECT to `anon` for
  the public roster — but the sentence is no longer exhaustive.
- [ADR-016](016-supabase-auth-totp-mfa.md) — **clean.** Its email-confirmation setting governs
  admin accounts, not registration.

4. **No rate limit anywhere, so §4's defence (d) does not exist.** §4 lists "the salted-hash
   abuse log + rate limit" among the real defences against impersonation. Neither is built:
   `txt_email_hash` is provisioned and always NULL (ADR-078 §1 records this), and there is no
   throttling in any migration, RPC or edge function. This matters more than it did, because
   `fn_match_registration_fencer` answers **per birth year before any write**, making an exact
   birth year recoverable in roughly ten silent probes — so every argument in this ADR that
   leans on the birth year being private is currently worth nothing. *Recommendation:* rate-limit
   the match RPC, or stop it answering per-year. It is the one genuinely missing control, and it
   is a precondition for the birth-year challenge in item 5.

5. **The declared birth year is never challenged.** `canContinue` requires only a non-null
   number — no bounds, and the computed V-category is display-only — so a mistyped year passes
   straight through. Because the year is part of the unmatched dedupe arbiter (item 1), a typo
   creates a **second** entry rather than editing the first, and both reach the roster and the
   seed file. *Recommendation:* where a name matches a fencer whose stored year is **not**
   `bool_birth_year_estimated`, challenge the mismatch — matching against every namesake, and
   challenging rather than refusing, so the estimated-BY population this subsystem exists to
   learn from is never turned away (the defect corrected on 2026-08-17). This is a data-quality
   control, not a security one: see item 4 for why it cannot be the latter.

6. **`fn_update_registration` leaves no record of what changed.** §4 accepts the residual
   impersonation exposure on the grounds that it is "minimised, detectable, reversible". A
   rename through the edit path is currently neither detectable nor reversible — the previous
   value is simply gone. Revocation already works (admins hold `UPDATE` under a `FOR ALL`
   policy, so regenerating `uuid_edit_token` makes any held handle inert), so only the record is
   missing. *Recommendation:* write each edit to `tbl_audit_log`, which already carries
   `jsonb_old_values`/`jsonb_new_values` and is written by several migrations.

7. **No admin screen sets an organizer's default account.** The 2026-09-02 amendment gives
   `tbl_organizer` `txt_payee` / `txt_iban` and resolves them for every event of that organizer, but
   only the event-level override is editable in the UI. SPWS has values because the migration seeds
   them; **EVF and FIE have none**. The practical consequence: an event organized by anyone other than
   SPWS cannot have registration enabled at all unless an administrator fills in a per-event override,
   because `trg_registration_needs_account` requires an account to resolve and there is no screen to
   give that organizer a default. *Recommendation:* an organizer editor carrying the two fields and
   the same ISO 13616 validation as the event editor — the constraint and `fn_is_valid_iban` already
   cover the write path, so this is UI only. Deferred deliberately on 2026-09-02; the per-event
   override unblocks the domestic events that exist today.

8. ~~**A transitional account fallback lives in the bundle again, and must be removed.**~~ **Resolved 2026-09-02**, once PROD carried migration `20260902000001`: `LEGACY_SPWS_PAYEE` / `LEGACY_SPWS_IBAN` and the `||` fallbacks are gone, so an event resolving no account now shows none rather than the association's — a misconfiguration is visible instead of masked behind a plausible number. `fetchEventForRegistration` keeps `select('*')` deliberately: `deploy-pages` will always publish ahead of `deploy-prod`, so naming columns explicitly would break the live page on the *next* schema addition too. The original problem was:
   `deploy-pages` needs only `build`, so the frontend publishes before `deploy-prod` — which waits on
   a required reviewer — has run. For the length of that gap the new bundle queries a PROD database
   with no payment columns. Naming them returns `42703` and the page renders *"event not found"* for
   every fencer, so `fetchEventForRegistration` selects `*` and `LEGACY_SPWS_PAYEE` /
   `LEGACY_SPWS_IBAN` in `lib/orgPayment.ts` stand in when the event resolves nothing. They match what
   the bundle showed before the account moved, so un-migrated PROD behaves exactly as it did.
   *Recommendation:* delete both constants and the `||` fallbacks once PROD carries migration
   `20260902000001`. They are unreachable from that moment, and leaving them lets a genuinely
   account-less event look configured.

## Amendment (2026-08-09 — the entry list outlives the registration window)

§7 gated the entry-list link on the same cutoff as the registration link, so both vanished together once the deadline passed. [ADR-084](084-calendar-quarter-barrel-event-card.md) **decouples them**: registration closes at `COALESCE(dt_registration_deadline, dt_start)`, but the entry list stays visible until the event **starts** (CQ.31, CQ.32, EC.22), and is never shown on a cancelled event (CQ.33).

This is the point at which people most want to see who is entered — after entries close and before the event runs.

**No existing test pinned the old coupling**, which is why the change cost new tests rather than rewrites: every test touching `.entry-list-link` set a deadline *equal to* `dt_start`, so both readings agreed. The uncomfortable half is why it was cheap — the coupling was never covered, so nothing would have caught it drifting either way.

The in-app modal presentation from the 2026-07-05 amendment is unchanged; the links moved from the timeline row to `EventCard`, which emits `onopenregistration`/`onopenentrylist` for the orchestrator to act on (EC.24, CV.12–CV.14).

## Context

Automation is stuck near 90 % because birth-year (BY) data in `tbl_fencer` is
unreliable — worst case, two different people share an identical name with
different BY. BY today flows *backwards* (scrape → fuzzy match → BY **estimated**
from the tournament's age band, `bool_birth_year_estimated=TRUE`; ADR-056). If
fencers **self-declare** identity + BY *before* the event, that BY becomes an
authoritative signal and discrepancies drop toward zero for registered fencers.

The challenge: prevent duplicate/conflicting entries and corruption of the fencer
table by mistaken or malicious registrations, while keeping the flow usable for
elderly veterans (who forget emails) and minimising stored personal data
(ADR-078).

## Decision

### 1. Core invariant — registration is READ-ONLY on `tbl_fencer`

The registration subsystem **reads** `tbl_fencer` (to match, derive category,
route the flow) and **writes only** `tbl_registration` (ephemeral) + generates the
FTL seed. It **never** writes `tbl_fencer`, results, or the ranking. Those are
mutated only by (a) the event-ingestion pipeline and (b) explicit admin actions
(merges, manual edits, GDPR erasure) — unchanged from today.

Declared BY/identity rides on the registration record as a **high-quality signal**;
ingestion name-matches the seeded exact name → pulls the declared BY → feeds the
**existing** reconciliation machinery (`stages.py`, `fuzzy_match.py`, the PENDING /
IdentityManager flow), which does the authoritative write and marks the BY
*confirmed*. New fencers are **not** created at sign-up — a fencer enters
`tbl_fencer` only when results ingest (today's behaviour), now enriched with a
declared BY instead of a guess.

**Security consequence (by construction):** a malicious registration can at most
create a junk, ephemeral, deletable `tbl_registration` row — it cannot mutate an
identity or a ranking, because that code path does not exist in the registration
flow.

### 2. Identity model — Model B (email as one-time verification, not an account)

> **Superseded in part by the 2026-08-17 amendment (a).** The Path B/C/D *gating* below —
> "every other path takes one magic-link click" — no longer holds: a non-exact match is
> accepted and written with `id_fencer` NULL, with no email step. The rest of this section
> (Model B's rationale, the no-persistent-account property, the exact-triple fast path, and
> the dedup note) stands unchanged.

The form collects **Surname, Name, Gender, BY**, normalises (case/diacritics/
spacing), and matches via `find_best_match`. One gate rule: **skip email only on an
exact `(Surname, Name, BY)` triple match; every other path takes one magic-link
click.** Email proves **inbox control, not identity** — it is friction +
accountability, never load-bearing for integrity. There is **no persistent
account**: a veteran who lost an old email just verifies whatever inbox they have
now; admin intervention shrinks to true edge cases (formal erasure, disputes).

| Path | Match result | Email? | Outcome |
|---|---|---|---|
| A | exact name **and** BY equal | No | anonymous fast-path → weapon → category → RODO → payment |
| B | strong name (≥95), BY differs | Yes | verify → reconciliation (below), record on registration |
| C | weak name (50–94) | Yes | verify → "is this you?" + admin review |
| D | no match | Yes | verify → new registration (declared BY carried to ingestion) |

Dedup on the anonymous path is enforced by `UNIQUE(id_event, id_fencer)` upsert. A
fencer correcting our BY types a different year → the triple no longer matches →
auto-routed into the verified path.

#### Implementation note — form-side routing is exact-only; no Python bridge (2026-07-05)

The four-path table above is a **conceptual** identity model. In implementation it
resolves to a **binary** form-side decision, because the step-2 mockup (the build
SSOT) deliberately collapses Paths B/C/D into a **single** "we couldn't match you
exactly — confirm by one-time email link" screen that shows **no** fuzzy candidate
and explicitly states *"final identity matching happens when the organizer loads
results."*

Consequently:

- The **public form** performs **only** the exact `(surname, first, BY)` triple
  lookup — `fn_match_registration_fencer` (SQL RPC, `anon`-callable). Exact hit →
  Path A (skip email); **any** miss (unknown, near-miss typo, or right-name/wrong-BY)
  → the email-verify path. It does **no** fuzzy matching. (Pinned by pgTAP 49.22.)
- The **fuzzy** distinctions among B/C/D (`find_best_match`, RapidFuzz) are an
  **ingestion-time reconciliation** concern (§3), realised by the **existing**
  Python matcher that already runs when results are scraped — never invoked
  synchronously from the browser.

This **closes the "invocation gap"** flagged during Phase 1 (there is no mechanism
for the public frontend to call Python's `find_best_match`) **by construction**:
there is nothing the frontend needs to invoke in Python. A synchronous
Python-from-browser bridge (a hosted Python request/response service, or a SQL
`pg_trgm` re-implementation of the matcher) was considered and **rejected** — it
would add always-on infrastructure (violating the serverless, zero-dollar
architecture) or a second divergent matcher, to serve a UX flow that intentionally
does not use a form-side fuzzy result. Path A — the only integrity-sensitive,
no-email fast path — is exact equality, so no fuzzy logic is security-load-bearing
at the form regardless.

### 3. BY reconciliation matrix (runs at INGESTION, not the form)

The declared BY is reconciled against the stored BY by the ingestion pipeline. A
**confirmed** BY is **sacrosanct** — self-service never overwrites it:

| Stored BY | Declared − stored | Interpretation | Action |
|---|---|---|---|
| Estimated | any | our guess; declaration wins | overwrite ← declared, mark confirmed |
| Confirmed | any discrepancy | may be a namesake / bad edit | **quarantine → admin review; real row untouched** |
| — (multiple same-name) | — | self-declared BY selects the twin | link closest; none in band → new |

Two genuinely different people with the **same name + same BY** is the residual
hard case — disambiguated only by email, club, or optional full DOB.

### 4. Impersonation hardening

Email verification does **not** stop a foul player entering a victim's name. The
system does **not** track payment completion digitally — it only displays
bank-transfer instructions so the fencer can pay correctly; there is no
"paid" gate on the seed or entry list (corrected 2026-07-04 — an earlier draft
of this ADR proposed one, which wrongly assumed digital payment tracking this
system does not do). The real defences: (a) the read-only invariant +
confirmed-BY-sacrosanct rule → no data corruption; (b) **venue-level check** —
the organizer verifies payment (and can challenge an unfamiliar face) in person
at check-in, before the competition starts — a physical control, not enforced
in software; (c) the ranking is **results-based**, so a fake entry that never
fences has zero ranking effect, and the victim can spot the bogus entry via
"Sprawdź zgłoszenie" for admin removal; (d) the salted-hash abuse log + rate
limit. This is the same residual exposure every open amateur registration
carries (competit.pl included) — minimised, detectable, reversible, not
eliminated.

### 5. Schema (Phase 1)

- New `tbl_registration` (EPHEMERAL, RLS-gated — **rows, not a JSON file**: public
  concurrent writes need ACID; a file has no locking, no host with Supabase Storage
  disabled, no access control, and is a GDPR hazard if committed): `id_event`,
  `id_fencer` (nullable match), declared surname/first/gender/BY, weapons,
  `txt_ftl_name`, `ts_consent`, `txt_consent_version`, salted email hash,
  `ts_created`. **No payment-status column** — payment completion is not
  tracked digitally (corrected 2026-07-04; see §4). Optional own `reg` schema.
- `tbl_event` additions: `url_entry_list`, `txt_organizer_email`, `ts_ftl_sent`,
  `num_entry_fee_2w`, `num_entry_fee_3w`, `bool_use_spws_registration`
  (`url_registration` + `dt_registration_deadline` already exist, ADR-030).
- RLS: registration insert only via a controlled RPC; a public read-only entry-list
  view (name · gender · category · weapons — **no BY, no club**); writes REVOKEd
  from `anon`.

### 6. UI

Public Svelte route + custom element `<spws-registration event="…">` (mirrors
`<spws-ranklist>`/`<spws-calendar>`), reachable from the calendar's
`url_registration`, plus a public `url_entry_list` "Lista zgłoszonych". Bilingual
PL/EN. Mockups: `doc/mockups/registration_step{1,2,3}_*.html`,
`registration_rodo_consent.html`, `registration_entry_list.html`.

### 7. Amendment (2026-07-05) — registration URL auto-fill + in-app modal presentation

Two follow-on gaps surfaced once §6's UI was live: the calendar never actually
rendered a registration link (nothing fed it a base URL), and the flow that
was reached always navigated the fencer away from the calendar. Both are fixed
here; neither changes §1–§5 (read-only invariant, Model B, BY matrix,
impersonation defence, schema are all unchanged).

**a) Self-contained URLs, admin-triggered (a deliberate, scoped exception to
[[feedback_urls_admin_managed]]).** `CalendarView.svelte` gated the SPWS links
on `bool_use_spws_registration && registrationBase !== ''`, but no entry point
(`App.svelte`, `index.ce.html`) ever supplied `registrationBase` — so the
generated link never rendered, and PPW1-2026-2027 (flag on, no
`url_registration`) showed nothing. Rather than thread a deployment-time
`registration-base` attribute through every embed (LOCAL, GH Pages, a future
WordPress iframe), **`url_registration` and `url_entry_list` are computed
client-side and persisted** the moment the admin ticks
`bool_use_spws_registration` in `EventManager.svelte`:
`new URL('register.html', window.location.href).href` + `?event=<txt_code>`
(+`&view=list`). Unticking clears both. This makes a calendar embedded on a
foreign origin self-sufficient — the stored URL, not the embedding page,
determines where registration lives. `fn_update_event` gains
`p_url_entry_list TEXT` (migration `20260705000004`, DIRECT assignment — value
sets, `NULL` clears — matching how `p_registration` already treats
`url_registration`, **not** the "NULL = unchanged" convention the function's
other trailing params use, since the two registration URLs are always sent
together by the form). `CalendarView` now renders both links straight from the
stored columns; the old `registrationBase`/`useSpwsReg` prop plumbing is
removed entirely (dead once the URLs are self-contained).

**b) In-app modal instead of navigation.** Once the links worked, clicking one
still took the fencer off the calendar to the standalone `register.html` page
— jarring, and it lost the calendar's context. `RegistrationForm.svelte` and
`EntryList.svelte` gain optional `onclose`/`onviewlist` callback props
(undefined on the standalone page — nothing to close to there); a new
`RegistrationModal.svelte` wraps them in the same backdrop-click-to-close
overlay pattern already used by `DrilldownModal`, full-bleed on ≤600px
viewports. `CalendarView` opens this modal on left-click for
`bool_use_spws_registration=true` events (`e.preventDefault()`); the `href` is
left on the anchor unchanged, so right-click "copy link" / open-in-new-tab
still resolve to the real standalone URL. Links to a plain hand-entered
`url_registration` (flag off) are untouched — plain `<a>` navigation, no modal,
by construction (only SPWS-hosted events get an `onclick` handler at all).

**c) `register.html` stays a CE-bundle artefact (a correction, not a
sequel).** The reachable-fix for (a)+(b) first tried moving `register.html`
into the **main** Vite build (`vite.config.ts`) so a single `dist/` covered
everything `release.yml` deploys. That produced completely unstyled
("bare-HTML") `<spws-registration>`/`<spws-entry-list>` output: Svelte only
inlines a nested (non-custom-element) child component's `<style>` into a
shadow root when the **whole** compile graph runs under
`customElement: true`; under the main build's plain config those styles land
in the document `<head>` instead, invisible inside the CE's shadow DOM. Fix:
`register.html` reverts to being an input of `vite.config.ce.ts` (as it always
was) alongside `index.ce.html`, and `release.yml` gains a second build step —
`vite build --config vite.config.ce.ts` — whose `dist-ce/register.html` +
`dist-ce/assets/` are copied into the already-built `dist/` so Pages still
ships one merged output (closing the original "never deployed" gap without
re-splitting the artefact). Credential `sed` now targets `register.html`
directly (shared source, injected once, read by both build configs).
`register.html` also gained an inline page-shell `<style>` (dark background +
padding matching `doc/mockups/registration_*.html`) — without it the
CE-shadow-scoped card floated on the surrounding page's default white
background.

pgTAP 652→654 (8.24 `fn_update_event` URL auto-fill + prior 12.14 EVF
null-date fix, same day); vitest 449→463 (`RegistrationModal.test.ts` new,
`CalendarView`/`RegistrationForm`/`EntryList`/`EventManager` tests extended);
`svelte-check` 0 errors throughout.

**d) The same unstyled-render bug also hit LOCAL `npm run dev` (found after
push, user report).** (c) fixed the deployed/production path — CERT and PROD
both verified rendering correctly — but the *local dev server* is a separate
code path: `npm run dev` runs plain `vite`, which reads **`vite.config.ts`**
(the main config), not `vite.config.ce.ts`. `vite.config.ts` never set
`compilerOptions.customElement: true`, so visiting `register.html` directly
on the dev server (e.g. `http://localhost:5173/register.html?event=...` — the
exact URL an admin copies out of the calendar link to paste into Facebook/a
share) hit the identical shadow-DOM-styling gap as (c), just on a different
build path that (c) never touched. The in-app modal never showed this because
it renders `RegistrationForm`/`EntryList` as ordinary imported components
(normal Vite dev CSS injection), never through the `<spws-registration>`
custom-element boundary — so a working calendar modal gave no signal that the
standalone URL was broken. Fix: add `compilerOptions.customElement: true` to
`vite.config.ts` too. Verified safe — `App.svelte`/`main.ts` (the main app)
never declare `<svelte:options customElement>`, so only the four `ce/*.svelte`
wrapper files (which already declare it) are affected; the flag has no effect
on components that don't opt in. Confirmed empirically: `register.html` on
the plain `npm run dev` server now renders identically to the in-app modal;
the main ranklist/calendar app is unaffected (screenshots, console clean
apart from a pre-existing unrelated stale-auth-token log). vitest still
463/463, `svelte-check` 0 errors, main `vite build` unaffected (still emits
only `dist/index.html` — the CE-bundle-merge path in `release.yml` from (c)
is untouched, since that path was already verified working on CERT/PROD).

## Consequences

- No new form-side write path to `tbl_fencer`; reconciliation reuses existing
  ingestion code (declared BY replaces estimation).
- Elderly-friendly: most veterans use the frictionless anonymous path; email only
  on non-exact match, never a recoverable account.
- Birth year exposed in the ranking drilldown remains lawful (ADR-078 §3, Art. 13
  transparency + legitimate interest — purpose: category verification).
- (§7) `url_registration`/`url_entry_list` are the one admin-managed-URL
  exception in the codebase: auto-derived, not hand-typed, whenever
  `bool_use_spws_registration` is on. Every other event URL keeps the
  hand-entered convention.

## References

- ADR-078 (GDPR), ADR-080 (seeding), ADR-056 (BY reconciliation), ADR-016 (admin
  auth), ADR-030 (registration URL + deadline), ADR-034/064 (gender at matcher),
  ADR-050/070–074 (ingestion pipeline).
