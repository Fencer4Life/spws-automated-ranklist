# ADR-078: GDPR Data Handling & Data-Subject Rights

**Status:** Proposed (consent capture — `ts_consent`/`txt_consent_version` stamped by `fn_create_registration` — and the RODO consent-gate step **implemented** 2026-07-05 as part of ADR-079 Phase 2 UI; the wider ROPA/DPA/erasure/anonymise-and-keep program in this document remains pending) **Amended 2026-08-17:** §1 inventory corrected — payment-status row removed (never collected); email/email-hash marked provisioned-not-collected; club row corrected. **Amended 2026-08-28:** §1 gains the edit handle (not personal data); the Art. 16 rectification row now records self-service correction before the event, not only reconciliation at ingestion. **Amended 2026-09-13:** §1's club row corrected again — the club is now genuinely stored (`tbl_registration.txt_club`), closing [ADR-079](079-event-self-registration-identity.md) open item 2; `CONSENT_VERSION` bumped to `v1.1` and the RODO text corrected to match. **Amended 2026-10-07** by [ADR-112](112-pzsz-start-lists-are-stored-inputs.md): §1 gains the PZSz start-list store on CERT. **Amended 2026-12-08** by [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md): §1 gains the audit log and its archive files; §4 changes by the user's decision: the name is replaced by one label for each fencer, the birth year stays, and the record names this pseudonymisation as a point for the review by counsel.
**Date:** 2026-07-04
**Source:** Event Registration & Clean-Roster Seeding subsystem (spec §5.2); ADR-079, ADR-080

> **Scope & standing of this document.** This ADR is a precise, audit-legible
> data-protection *design rationale* with citations to the operative law
> (Regulation (EU) 2016/679 and the Polish Act of 10 May 2018), authored to be
> implementation-ready. Every Article reference links to its operative text in the
> References section. It is **not** a substitute for formal legal advice: before
> go-live SPWS should obtain a one-time review by Polish counsel or a Data
> Protection Officer, execute the Supabase Data Processing Agreement, and publish
> the privacy notice (*informacja RODO*) and Record of Processing Activities.
## Amendment (2026-12-19, FR-196 — the participation list in the inventory)

**Source:** `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` rev 2, release 2 (signed by the user in chat on 19 Dec 2026, "Sign"), and D1 = A and D2 = A of `doc/plans/participation-list-source-facts-2026-12-19.html` (signed 19 Dec 2026). [ADR-131](131-participation-list-of-an-event.md) gives the decision. The user signed this amendment on 19 Dec 2026 ("Sign rev 4 and the three amendments").

§1 gains one row. `tbl_event_participant` holds one row for each fencer and weapon of an event with our registration on PROD. A row holds the name as the Fencing Time API gives it, the country, the gender, the age category and a mark. It holds no fencer link, no birth year and no contact data. The source is the published results of the event (Art. 14: the data does not come from the person).

The list includes fencers of other federations and people who did not start. It stays with no limit of time, as the entries do (the amendment of the same date). Only the service role reads it. A visitor reads no row. An erasure request anonymises a row as §4 says for a result. This row is a point for the review by counsel, with the consents of v1.0–v1.3.

## Amendment (2026-12-19, FR-195 — an entry stays, and the user retracts the purge)

§1 said of each column of `tbl_registration`: "Purged after results ingested + reconciled". No code ever purged an entry. On 19 Dec 2026 PROD holds 325 entries of two completed events. The user retracts the purge on 19 Dec 2026: "we keep the lists in the tables indefinitely. scratch the plan for deleting the lists after an event is complete", and "amend the ADR we are retracting the purge idea".

The retention of each row of `tbl_registration` in §1 is now: kept with no limit of time, as the record of who entered an event. The reason: the association organizes about 10 events in a season, and the Actual Revenue report (plan release 3) compares the entries with the fencers who took part. An erasure request anonymises the entry, as §4 says for a result.

Decision R1 = A: the privacy text of the consent step (`reg_rodo_retention_note`) now says that the entry stays as the record of the event, in Polish and in English, and the consent version moves from `v1.3` to `v1.4` (test PASTEL.15). A stored entry keeps the version that the fencer accepted. On PROD, 326 entries have the versions v1.0 to v1.3 (19 Dec 2026). Their text said that we delete the entry. They are a point for the review by counsel, as the audit log of ADR-125 is.

The user signed this amendment on 19 Dec 2026 ("R1 = A, sign all four amendments, sheet approved"). Plan `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` (rev 2), release 1; records page `doc/plans/entry-list-after-start-records-2026-12-19.html`.

## Amendment (2026-12-08, by [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) — a count of the use of a form is not personal data)

§1 gains one row. The user signed ADR-126 on 8 Dec 2026.

| Data element | Purpose | Lawful basis | Storage | Retention | Status |
|---|---|---|---|---|---|
| Counts of the use of each form: day, hour, form, place, UI element, action, device class (phone or desktop) | See which part of a form people use, and how fast the form is | Not personal data. A count has no cookie, no visitor id, no IP address and no text that a person typed. | `tbl_telemetry_view`, `tbl_telemetry_count`, `tbl_telemetry_name` (62 days), then gzip files in a private bucket | The files stay until the admin deletes them | Planned (ADR-126, release 1) |

The visitors get one sentence about the counts in the privacy text.

Release 4 of ADR-126 (built on LOCAL 2026-12-08, a draft that waits for the sign-off of the user) puts the sentence into the consent step of the registration form, in Polish and in English (the locale key `reg_rodo_counts_note`). The sentence changes the consent text, so `CONSENT_VERSION` moves from `v1.2` to `v1.3`. A stored registration keeps its version.

## Amendment (2026-12-08, by [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md) — the audit log and its files hold personal data; what an erasure request removes)

§1 gains one row. §4 changes: what an erasure request removes, and what stays. The user decided it in chat on 8 Dec 2026.

### §1 · new row of the inventory

| Data element | Purpose | Lawful basis | Storage | Retention | Status |
|---|---|---|---|---|---|
| Surname, first name, birth year, aliases, and the name as a source printed it, in the old and new values of an audit row | Integrity and accountability of the ranklist record | Legitimate interest 6(1)(f) | `tbl_audit_log`, and the archive files of the private bucket `audit-archive`. `service_role` only. | As long as the record of the fencer (R3 A). A machine row moves to a file after 90 days. | **Collected**. The audit trigger writes it, not the fencer. |

### §4 · what an erasure request removes

The user wrote on 8 Dec 2026:

> the erasure request will be then trated as removing name and Surname from the public record but leaving an annonymized string in place and holding the record for integrity's sake.

| Item | Before this amendment | Now |
|---|---|---|
| Surname, first name, aliases | Deleted | Replaced by the label. No change of the intent. |
| The label | One fixed label for each person: "Zawodnik anonimowy" | One label for each fencer: `ANONYMIZED <id>` (R1 B) |
| Birth year | Deleted | **It stays** (R2 B). The ranklist puts a fencer in a category with it. |
| Fencer ID and result rows | They stay | They stay |
| Audit rows and archive files | Not named | The name is replaced in each of them. The rows and the files stay. |

For the files, the operator runs `audit_archive anonymize`. The manifest of each changed file records the fencer ID in `anonymized`. For the table, one erasure function replaces the name in `tbl_fencer` and in `tbl_audit_log` together (R4 A). That function must not let the audit trigger write the old name into a new audit row.

### §4 · a point for the review by counsel (R6 A)

This record said before: a label for each person, with data that stays, is pseudonymisation, and pseudonymised data stays personal data. The decision of 8 Dec 2026 keeps the fencer ID, a label for each fencer and the birth year. By the words of this record, that is pseudonymisation.

The reason is the purpose of the ranklist: the category of each fencer comes from the birth year. The warning of this record for a small field stays in force. The review by counsel must look at this point.

## Amendment (2026-10-07 — PZSz start lists are stored on CERT)

[ADR-112](112-pzsz-start-lists-are-stored-inputs.md) stores the PZSz start
lists that admit a PZSz result (ADR-111). §1 gains the row *PZSz start-list
starters*:

- **Data:** the printed name and birth **year** of every starter of a PZSz
  tournament. Most of them are juniors who are not our members. The birth date
  on the page is read only to check it is a real date, and is never stored.
- **Source:** the start list pzszerm.pl publishes, not the fencer. Art. 14 is
  therefore the information duty that applies; it is one of the points for the
  counsel review this ADR's scope note asks for.
- **Storage and access:** `tbl_pzsz_start_list` on CERT, `service_role` only.
  The table exists on every environment and holds rows on CERT only. It is
  never part of the PROD seed export, and no real start list enters the public
  repository.
- **Retention:** until the event's season is no longer active.
  `fn_pzsz_start_list_purge()` runs at the start of every daily capture.

## Amendment (2026-09-02 — the English notice names the regulation GDPR)

The consent step headed itself *Privacy notice and consent (RODO)* in both
locales. RODO is the Polish name for the regulation and GDPR is the English one,
and this is the one screen a fencer is asked to read before agreeing to
anything, so the English version now says GDPR. The Polish version is unchanged.

The translation keys keep their `reg_rodo_*` names — they are identifiers, not
copy — and `rodo@spws.pl` is the association's real mailbox and stays exactly as
it is in both locales. Vitest GDPR.1–GDPR.3 hold the line, the last of them
sweeping every `reg_rodo_*` string in the English locale rather than the title
alone, so the next string added to this step cannot quietly reintroduce it.

## Amendment (2026-08-17 — the inventory listed processing that does not happen)

§1's personal-data inventory is the closest thing this project has to a Record of
Processing Activities, and three of its six rows described data the system never
collects. An inventory that over-declares is not a breach — nothing is processed
beyond what is disclosed — but it is the wrong direction of error for a document
whose stated purpose is to be *audit-legible*, and it would mislead the counsel
review the Scope note asks for before go-live.

The table now carries a **Status** column recording, per element, whether it is
actually collected. Four corrections:

**Payment reference + paid/unpaid status — row removed entirely.** No such column
exists in `tbl_registration`, and none is planned.
[ADR-079](079-event-self-registration-identity.md) §4 states plainly that the system
"does not track payment completion digitally", correcting an earlier draft that had
proposed a paid-gate, and §5 spells out "**No payment-status column**". This ADR's own
§Context already said the same thing — *"Payment is display-only bank transfer… SPWS
never stores, processes, or transmits cardholder data"* — so the row contradicted the
document containing it. It appears to be a survival from the same superseded draft
ADR-079 §4 corrected on 2026-07-04.

Payment remains display-only: the association's IBAN and a transfer note are rendered
for the fencer to pay from their own bank, and reconciliation is the treasurer reading
a bank statement. Nothing about payment enters this system, so nothing about payment
belongs in its processing inventory.

**Email and the salted email hash — marked not collected.** Phases 4/5 (magic-link
delivery) were never built, and since the [ADR-079](079-event-self-registration-identity.md)
amendment of the same date a non-exact match registers *without* an email step. The
`txt_email_hash` column exists and stays NULL. Both rows are retained rather than
deleted, because the lawful-basis analysis is sound and will apply unchanged when
Phases 4/5 ship — the entries are provisioned, not active.

**Club — corrected, then corrected again.** The 2026-08-17 amendment above found the
row wrong in one direction: it read "Generate FTL seed files only … Discarded after
seed generation", implying the value reached the seed, when in fact the form field
was never transmitted at all. As of 2026-09-13 the row is wrong in the *other*
direction: the club is now genuinely stored. `tbl_registration.txt_club` (migration
`20260913000001`) is populated by both `fn_create_registration` and
`fn_update_registration`, trimmed to NULL when blank by the same trigger that trims
the two name columns, and read by `fn_ftl_export_entries` — the token-gated organizer
export, not the public entry list. `vw_registration_entry_list` and `fn_ftl_roster`
are unchanged, so the club still never reaches the four-hundred-fencer public roster;
it reaches only whichever organizer holds a live export token for that event. This
closes [ADR-079](079-event-self-registration-identity.md) open item 2. The RODO text
— *"Klub — tylko do plików startowych"* — was already correct about *why* the club is
asked for; only its law-basis line changed, from "nie zapisujemy" to "umowa · art.
6(1)(b)" (Contract), matching the weapon/category row's basis: entering a competition.
Because this reverses what the fencer was told about storage, not merely what the
system did internally, it is a genuine consent-text change and `CONSENT_VERSION`
moved from `v1.0` to `v1.1` rather than being edited silently underneath an unchanged
version stamp. See [ADR-080](080-clean-roster-ftl-seeding.md) amendment (f) for the
full technical detail (schema, RPCs, projection, tests).

### What did not change

The lawful-basis split, the Art. 12–22 rights matrix, anonymise-and-keep erasure (§4),
the abuse-defence design (§5) and the security posture (§6) are untouched. This
amendment corrects the *description* of what is processed; it changes no decision.

The wider program in this ADR — DPA execution, published privacy notice, formal ROPA,
counsel review — remains pending, and this correction does not advance it. If anything
it is a reminder of why that review matters: the inventory drifted from the
implementation within six weeks of being written, and nothing in the pipeline would
have caught it.

### Corpus audit

- [ADR-079](079-event-self-registration-identity.md) — **relates, already consistent.**
  §4 and §5 both state payment is not tracked; this amendment brings ADR-078 into line
  with them rather than the reverse.
- [ADR-080](080-clean-roster-ftl-seeding.md) — **relates, already consistent.** It seeds
  from "**declared** registrations… no payment gate" (§§ at lines 32, 105, 148), which
  only holds because no paid/unpaid state exists to gate on.
- No other ADR in the corpus mentions payment or paid status.

## Amendment (2026-12-20, FR-199) — the club of an entry goes to the public results of the event

**Status:** Accepted (the user signed this text in chat on 2026-12-20: „Sign both”). The user chose the new consent line in chat on 2026-12-20 (decision D6 = A of plan `doc/plans/club-in-registration-form-plan-2026-12-20.html`, and its Polish words with decision P6 = A). The review session released release 1 to CERT and PROD on 2026-12-20 (main `a8d5f49a`, Release run 50668887708). The first Release run (50663428025) stopped in `deploy-cert`: `scripts/apply-migrations.sh` could not send the data migration of 614 KB as one argument. PR 30 fixed the script. PROD did not change before the fix.

1. **What changed.** The club of an entry is a club of the club table `tbl_fencing_club` ([ADR-080](080-clean-roster-ftl-seeding.md), amendment of 2026-12-20). The seed files carry its short name. The organizer imports the files into Fencing Time, and the FTL results site shows the club. Thus the club of a fencer becomes public with the results of the event.
2. **The consent text.** The club line of the consent screen was „Klub — tylko do plików startowych”. It is „Klub — do plików startowych, publicznych wyników zawodów i podpowiedzi w formularzu zgłoszeń”. The consent version moved from `v1.4` to `v1.5`. The merge review of 2026-12-20 added the name list of the form to the line (the user: „Send, Q1 Q2 = A”); the version v1.5 was not released, so it stays v1.5.
3. **The rule.** An entry gives its club to a seed file only with the consent version `v1.5` or later. An entry of before the change gives no club, until the fencer saves the entry again in the new form. The name list under SURNAME gives the club of a person by the same rule.
4. **What stays private.** The public entry list has no club. The results and the ranklist of SPWS store no club. The club table holds no phone number and no e-mail address of a club.
5. **The club table is not personal data.** It holds the names, the towns and the countries of clubs, from the public club lists of the federations.
6. **The contact address of the consent screen.** The consent screen gave the contact address `rodo@spws.pl`. That address does not exist (the user, 2026-12-20). The address is now `kontakt@weteraniszermierki.pl`, in both locales (test GDPR.4). The amendment of 2026-08 above says that `rodo@spws.pl` is the real mailbox of the association. That sentence is wrong.

## Context

The Event Registration subsystem (ADR-079) has fencers **self-declare** personal
data — surname, first name, gender, birth year, and (for non-exact matches) an
email — so that the ranklist and the FTL seed carry clean, authoritative
identities. Publishing a public veterans ranking and collecting registrations
makes SPWS a **data controller** under Regulation (EU) 2016/679 (GDPR) and the
Polish Act of 10 May 2018 on the Protection of Personal Data (supervisory
authority: **UODO** — Urząd Ochrony Danych Osobowych).

This is true **already** — the existing ranklist holds names + birth years. The
new subsystem widens the collection (email, per-event registration) and therefore
requires an explicit, documented data-protection design. None of the data is
**special-category** data under Art. 9 (no health, biometric, etc.), so the
ordinary-personal-data regime applies — no heightened obligations and **no legal
requirement for application-level field encryption**.

Payment is **display-only bank transfer** (the association's IBAN is shown; the
fencer pays from their own bank). SPWS never stores, processes, or transmits
cardholder data, so the system is **entirely out of PCI-DSS scope**; PCI is not a
factor in any storage decision.

## Decision

Adopt a proportionate, minimisation-first data-protection design. The key
structural choice — enforced in ADR-079 — is that the registration subsystem is
**read-only against `tbl_fencer`**, so declared data lands only in an ephemeral
`tbl_registration` and never mutates the source of truth except through the
supervised ingestion pipeline. That containment is the backbone of every control
below.

### 1. Personal-data inventory

| Data element | Purpose | Lawful basis (Art. 6) | Storage | Retention | Status (2026-10-07) |
|---|---|---|---|---|---|
| Surname, first name, gender, birth year | Ranking + age-category verification | Legitimate interest 6(1)(f) | `tbl_fencer` (durable), `tbl_registration` (ephemeral) | Ranking record durable; registration purged post-ingest | **Collected** |
| Weapon + category selections | Register the fencer for the event | Contract 6(1)(b) | `tbl_registration` | Purged after results ingested + reconciled | **Collected** |
| Email (only on non-exact match) | One-time verification (friction/accountability) | Legitimate interest 6(1)(f) | GoTrue auth (**not** `tbl_fencer`) | Transient; not persisted in domain tables | **Not collected** — Phases 4/5 unbuilt, and since 2026-08-17 a non-exact match registers without email (ADR-079 amendment a) |
| Salted email **hash** + request timestamps | Abuse defence (repeat erase/register) | Legal claims 17(3)(e) | `tbl_registration` / abuse log | Minimal, bounded | **Not collected** — `txt_email_hash` exists and stays NULL |
| Edit handle (random UUID) | Authorise a fencer to correct their own declaration (Art. 16) | Contract 6(1)(b) | `tbl_registration.uuid_edit_token` | Purged with the registration | **Not personal data** — random, unlinked to any person, never returned by a public projection |
| Club (a club of the club table since FR-199, 2026-12-20; free text before), optional | Organizer's FTL start files and, through them, the public results of the event (consent text v1.5; an entry with an older version gives no club) | Contract 6(1)(b) | `tbl_registration.id_club`; the old text stays in `tbl_registration.txt_club` until the release that removes the column | Kept with the registration | **Collected** (2026-09-13; a club of `tbl_fencing_club` since FR-199, see the amendment of 2026-12-20 below) — read only by the token-gated `fn_ftl_export_entries`; `vw_registration_entry_list` and `fn_ftl_roster` are unchanged and never expose it. Closes ADR-079 open item 2; see [ADR-080](080-clean-roster-ftl-seeding.md) amendment (f) |
| PZSz start-list starters: printed name, birth year | Tell a veteran from a namesake in a PZSz field (ADR-111) | Legitimate interest 6(1)(f) | `tbl_pzsz_start_list` on CERT, `service_role` only | Until the event's season is no longer active (`fn_pzsz_start_list_purge`) | **Collected** on CERT from the [ADR-112](112-pzsz-start-lists-are-stored-inputs.md) release — taken from pzszerm.pl, not from the fencer (Art. 14); the birth date is never stored |

Birth **date** is not collected (year-only suffices for the age category); full
DOB is an optional field used *only* to disambiguate a same-name-same-year
collision. Email lives in **GoTrue**, not `tbl_fencer`, keeping the ranking table
free of contact PII (data protection by design, Art. 25).

### 2. Controller / processor

- **Controller:** SPWS (determines purposes and means).
- **Processor:** Supabase (hosting/DB) — requires a Data Processing Agreement
  (Art. 28) and an **EU region** (Art. 44+ data-residency).
- **Recipient:** the event **organizer** receives the roster (names + categories)
  via the seed email (ADR-080) — a recipient under the event-running purpose,
  recorded in the ROPA.

### 3. Data-subject rights (Art. 12–22)

| Right | Article | How it is satisfied |
|---|---|---|
| Information / transparency | 13–14 | Privacy notice shown at collection (form Step 1 link) + acceptance gate before payment |
| Access | 15 | Self-service "Sprawdź zgłoszenie" (no login) + admin export |
| Rectification | 16 | **The birth-year reconciliation flow *is* rectification** (ADR-079), applied at ingestion. **Amended 2026-08-28:** also self-service and immediate — a fencer may correct their own declared name, gender, birth year and weapons before the event through `fn_update_registration`, so rectification no longer waits for results ingestion |
| Erasure | 17 | Anonymise-and-keep (see §4) |
| Restriction | 18 | Admin flag suspends processing pending dispute |
| Portability | 20 | Registration record exportable (declared data) |
| Objection | 21 | Objection to the legitimate-interest ranking → routes into the erasure path |

The **acceptance gate** before payment is worded as *"I accept the participation
terms and acknowledge the privacy notice"* — a contract precondition plus Art. 13
transparency, **not** Art. 7 consent. Consent-or-no-service is invalid consent
(Art. 7(4)); genuine Art. 7 consent is reserved for **optional** processing
(photos, newsletter) as separate, non-blocking toggles.

### 4. Right to erasure — anonymise-and-keep (Art. 17)

> **Amended 2026-12-08** by [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md): the label is one for each fencer, the birth year stays, and the audit log and its files are covered. Read the amendment at the start of this record first.

**Legal crux.** [Pseudonymisation](https://gdpr-info.eu/art-4-gdpr/) (Art. 4(5) —
data no longer attributable to a subject *without additional information kept
separately*) **remains personal data** and does **not** satisfy an erasure request.
Only **anonymisation** — where re-identification is irreversibly impossible for
anyone, controller included ([Recital 26](https://gdpr-info.eu/recitals/no-26/);
[Article 29 Working Party Opinion 05/2014 on Anonymisation Techniques,
WP216](https://ec.europa.eu/justice/article-29/documentation/opinion-recommendation/files/2014/wp216_en.pdf)) —
takes data outside the Regulation and thereby fulfils
[Art. 17](https://gdpr-info.eu/art-17-gdpr/). A reversible "alias" that keeps a
lookup table is therefore **insufficient**: the scrub must destroy the mapping and
every identifying attribute. WP216 further warns that *singling out* a record from
context can defeat anonymisation — the basis for the small-field caveat below.

On an erasure request for fencer *X*, **scrub-in-place**:

- **Keep:** the internal surrogate `id_fencer` + the result rows (place, score,
  category) — so other fencers' historical standings and points are not disturbed
  (deleting a result would shift everyone who placed below *X*).
- **Irreversibly delete / null:** `txt_surname`, `txt_first_name`,
  `int_birth_year`, `json_name_aliases` (aliases identify too), the GoTrue user +
  email, and any registration rows.
- Display name becomes a **fixed shared label** ("Zawodnik anonimowy"), **not** a
  per-person reversible alias. A minimal `ts_erased` marker records that erasure
  occurred (accountability).

```mermaid
flowchart TD
  A[Erasure request for fencer X] --> B{Result rows exist?}
  B -- no --> D[Hard-delete fencer row + email]
  B -- yes --> C[Scrub identity: null name/BY/aliases, delete email/GoTrue user]
  C --> E[Keep result rows under fixed label 'Zawodnik anonimowy']
  E --> F{Tiny field re-identifiable?}
  F -- no --> G[Done — anonymised, out of GDPR scope]
  F -- yes --> H[Escalate: suppress the specific result rows]
```

**Caveat:** in very small veteran fields a unique result may remain
re-identifiable from public context; the escalation path is full result
**suppression**.

**Erasure is not a ban.** It removes held data; the person may re-register (a fresh
contract). GDPR **forbids** a permanent identity-keyed "do-not-admit" blocklist
(that list would itself be retained personal data contradicting the erasure).

### 5. Abuse defence (Art. 12(5), Art. 17(3)(e))

A troll cycling erase → re-register → erase is handled by:

- **Art. 12(5):** refuse, or charge a reasonable fee for, "manifestly unfounded or
  excessive, in particular repetitive" requests.
- **Art. 17(3)(e):** retain a **minimal** abuse-defence log — a *salted hash* of
  the email + request timestamps (no readable identity) — to evidence repetition.
- Anonymise-and-keep makes each erasure **cheap and idempotent** (attribute-scrub,
  no ranking recompute), so a troll's effort exceeds ours — near-zero leverage.

### 6. Security (Art. 32)

Proportionate to ordinary personal data — satisfied by measures already present or
free: TLS in transit (HTTPS), at-rest encryption (Supabase default), RLS access
control (public insert via RPC, read-only entry-list view, admin-only writes),
admin MFA/TOTP (ADR-016), and email segregated in GoTrue. **No bespoke
application-level field encryption** is required for ordinary PII.

### 7. Records of processing (Art. 30), breach (Art. 33/34), consent (Art. 7)

- **ROPA:** maintain a register — purposes, categories, recipients (Supabase,
  organizer), retention, safeguards.
- **Breach:** notify UODO within 72 h where required; notify subjects on high risk.
- **Consent (optional only):** versioned + timestamped in `tbl_registration`
  (`txt_consent_version`, `ts_consent`).

## Consequences

- Adds `tbl_registration` (ephemeral, RLS-gated) and email in GoTrue; **no** email
  column on `tbl_fencer`.
- Erasure requires the anonymise-and-keep function + the small-field suppression
  escalation.
- Operational/paperwork obligations (not engineering): privacy notice (RODO), DPA
  with Supabase, EU-region confirmation, ROPA, retention job. A one-time local
  legal review is recommended; this ADR is the proportionate design, not legal
  advice.
- New FRs to be registered in the RTM during implementation (registration,
  erasure, retention, consent).

## References

**Primary legislation & authority**
- [Regulation (EU) 2016/679 (GDPR)](https://eur-lex.europa.eu/eli/reg/2016/679/oj) — consolidated official text (EUR-Lex).
- [Ustawa z dnia 10 maja 2018 r. o ochronie danych osobowych](https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=WDU20180001000) — the Polish implementing Act (ISAP).
- [UODO](https://uodo.gov.pl/en) — Urząd Ochrony Danych Osobowych, the Polish supervisory authority.

**Cited provisions (each link resolves to the operative text; obligations paraphrased above)**
- [Art. 4(5)](https://gdpr-info.eu/art-4-gdpr/) — *pseudonymisation* (reversible; remains personal data).
- [Recital 26](https://gdpr-info.eu/recitals/no-26/) — *anonymous information* is outside the Regulation; re-identification test.
- [Art. 5](https://gdpr-info.eu/art-5-gdpr/) — principles: lawfulness, **minimisation** 5(1)(c), accuracy 5(1)(d), **storage limitation** 5(1)(e).
- [Art. 6](https://gdpr-info.eu/art-6-gdpr/) — lawful bases: **contract** 6(1)(b), **legitimate interests** 6(1)(f).
- [Art. 7](https://gdpr-info.eu/art-7-gdpr/) — conditions for consent; **7(4)** consent must be freely given.
- [Art. 9](https://gdpr-info.eu/art-9-gdpr/) — special-category data (**none** processed here).
- [Art. 12](https://gdpr-info.eu/art-12-gdpr/) — transparency + **12(5)** manifestly unfounded / excessive requests.
- [Art. 13](https://gdpr-info.eu/art-13-gdpr/) — information at the point of collection.
- Rights: [Art. 15](https://gdpr-info.eu/art-15-gdpr/) access · [16](https://gdpr-info.eu/art-16-gdpr/) rectification · [17](https://gdpr-info.eu/art-17-gdpr/) erasure (incl. **17(3)(e)** legal claims) · [18](https://gdpr-info.eu/art-18-gdpr/) restriction · [20](https://gdpr-info.eu/art-20-gdpr/) portability · [21](https://gdpr-info.eu/art-21-gdpr/) objection.
- [Art. 25](https://gdpr-info.eu/art-25-gdpr/) — data protection by design and by default.
- [Art. 28](https://gdpr-info.eu/art-28-gdpr/) — processor / Data Processing Agreement.
- [Art. 30](https://gdpr-info.eu/art-30-gdpr/) — records of processing (ROPA).
- [Art. 32](https://gdpr-info.eu/art-32-gdpr/) — security of processing (encryption named as an *example*, risk-based).
- [Art. 33](https://gdpr-info.eu/art-33-gdpr/) / [Art. 34](https://gdpr-info.eu/art-34-gdpr/) — breach notification (72 h to the authority).
- [Art. 44](https://gdpr-info.eu/art-44-gdpr/) — general principle for transfers / data residency.

**Guidance**
- [Article 29 Working Party, Opinion 05/2014 on Anonymisation Techniques (WP216)](https://ec.europa.eu/justice/article-29/documentation/opinion-recommendation/files/2014/wp216_en.pdf) — the authoritative treatment of anonymisation vs pseudonymisation and residual *singling-out* risk (underpins §4).

*Link note: `eur-lex.europa.eu` and `isap.sejm.gov.pl` are the authoritative sources; `gdpr-info.eu` is a widely-used convenience host of the article text.*

**Related ADRs:** ADR-079 (registration/identity, read-only invariant), ADR-080 (seeding + organizer recipient), ADR-016 (admin MFA), ADR-056 (BY reconciliation).
