# ADR-122: A Listing That the Final Results API Does Not Give Comes From a Local File, in Each Run

**Status:** Accepted (the user signed plan rev 2 on 2026-11-29, with the words in the Context). Implemented test-first. Released on 2026-11-29 (main `0c0b0c5e`). Amended on 2026-11-29 (plan rev 3, Q8 A): the run on the computer reaches CERT and PROD through `scripts/cloud-run.sh`.

**Date:** 2026-11-29

**Amends:** [ADR-073](073-plugin-rule-engine-architecture.md) (amendment N14: a file with the URL of its results page writes `url_results`), [ADR-108](108-promote-replays-verified-cert-ingestion.md) (§6: promote reads the same local files), [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) (§1 and §3 b: a listing from a file is final, and a run without the files of the last run stops), [ADR-121](121-ftl-final-results-api-reader.md) (§2: a listing without the status Finished can come from a file). Each amended record has its own amendment section.

**Relates to:** [ADR-055](055-ingest-traceability.md) (the source kind `FILE_IMPORT` stays the record of the source), [ADR-105](105-international-results-keep-source-bracket.md) (two sources for one bracket are refused), [ADR-117](117-results-links-admin-only.md) (the URL text stays as the operator entered it), [ADR-112](112-pzsz-start-lists-are-stored-inputs.md) (an input that a run stores and promote reads again), [ADR-120](120-ftl-read-cap-and-reused-session.md) (no page read of FencingTimeLive).

**Source:** `doc/plans/budapest-listings-from-screenshots-2026-11-29.html` (rev 2, signed), `python/pipeline/local_listings.py`

## Context

The Final Results API gives a listing only when the operator sets the status Finished in the Fencing Time software (ADR-121 §2). At the EVF event of Budapest (15 Nov 2026), 9 listings did not get the status: 8 of épée and "Vet-50 Women's Foil". Their direct elimination is complete, and their final results are on their pages. The API gives nothing for them: on 28 Nov 2026, Get Event Results gave HTTP 403 for each of the 9 IDs (I79). The user asked Fencing Time on 28 Nov 2026.

Three rules decide the design:

- **A recorded run replaces the event.** Before its operations, the apply deletes each tournament of the event that the plan does not name (ADR-119 §3 b). A bracket that one run writes alone goes away at the next run of the event.
- **Results reach PROD only through promote,** and promote replays the recorded run of CERT. The replay reads the sources again and compares the hash of each listing (ADR-108 §6, `replay.source_differences`).
- **The URL is the evidence of the results.** The user, 29 Nov 2026: "you need to save the URL in the turnament table. this is our evidence based rankning assumption". Before this record, the Commit plugin wrote `url_results` only for a web source (ADR-073 N14, `_url_results_for` in `python/pipeline/plugins/ingest.py`). A file source wrote nothing (I119).

The rows of a listing name fencers, and the repository is public.

The user signed plan rev 2 on 2026-11-29 with these words:

> Q1 A / Q3 A / Q4 we are not using mailbox folder. we use local folder / Q5 Budapest for now. / Q6 YOU ARE DOING it, but I will give the URLs once we ingest Budapest with success. / Q7 A

## Decision

### 1 · A local file of each absent listing

The operator sends the name of each listing, its URL and a screenshot of its final ranking. One JSON file of each listing holds the title, the URL as the operator pasted it, and the rows (place, name, country):

```json
{"title": "Vet-50 Women's Foil",
 "url": "https://www.fencingtimelive.com/events/results/<ID>",
 "results": [{"place": 1, "name": "SURNAME Name", "country": "HUN"}]}
```

The files stay on the computer of the operator, in `local-inputs/ftl/<the ID of the Tournament Events List>/` of the checkout. Git ignores `local-inputs/` (`.gitignore`, REPO.04). No copy goes to the repository, to a bucket or to the mailbox folder (the user's decision of Q4). The reader is `python/pipeline/local_listings.py`. It reads the rows through `file_import.parse`, and the source kind stays `FILE_IMPORT` (ADR-055).

### 2 · The files join the listings of the API in the same run

`international_sources._ftl_schedule` reads the listings of the API, then the files of the same Tournament Events List (`_local_files`). A listing from a file is final, by the user's rule of 28 Nov 2026: a ranking with a place 1 is a finished ranking. The title gives the weapon, the gender and the age category, with the rules of the route. A file holds one listing of one age category. The run record keeps each file listing as a listing of the run, with its hash, `"source": "file"` and the file name.

The files do not change the Tournament Events List that the run record hashes. Thus the daily close, which has no local files, hashes it as the run did.

### 3 · The listing of the API wins (Q3 A)

If the API gives a listing that a file holds too, the run reads the API listing and does not read the file. Telegram names the file (`cert_apply._send_file_notes`). A file of a weapon of a second event on the same URL is not read (ADR-119 Q14 A).

### 4 · Each tournament keeps its URL

A listing of the API has no page URL in the response. The FTL_API reader builds it from the ID of the listing: `https://www.fencingtimelive.com/events/results/<ID>` (`RESULTS_URL` in `python/scrapers/ftl_api.py`). Both routes keep it as the `source_url` of the listing. The source kind is `FTL`, so the Commit plugin writes it into `url_results` (tests: FTLAPI in `test_ftl_api_reader.py`, INTL.API.01, DOM.API.01, N14.5).

The Commit plugin writes the URL of a `FILE_IMPORT` listing into `url_results` when the URL starts with http (ADR-073 N14, amended). The text stays as the file gives it, and no tool reads it (ADR-120). A `file://` path or no URL writes nothing, as before. Promote carries the same text to PROD, because the apply takes `url_results` from the operation of each tournament. A file with no URL gives its rows, and Telegram gets an error for the admin (the user's rule: take all the data, and send an error).

### 5 · A run without the files stops (I121)

A workflow of GitHub Actions does not hold the local files. The last finished run of the event can read files. Then a new run that reads none of their listings stops before it opens a run record (`cert_apply._refuse_absent_files`, `LocalFilesAbsent`). Telegram names each file. A listing that the API gives now counts as read. Promote needs no new rule: a file listing that is absent or changed is a difference of `replay.source_differences`, and promote stops.

### 6 · Where the run starts

The ingest on CERT starts on the computer that holds the files: `ingest_cli --flow ingest_domestic --from-url --event-code <code> --record-run cert`. Promote starts there too: `python -m python.pipeline.promotion.replay`, the command of `promote.yml`. Each write on CERT or PROD waits for the user's word. The ingest from this computer does not run the steps of `ingest-event.yml`, so it does not refresh CERT from PROD (I91).

## Alternatives considered

1. **A private bucket on CERT for the files** (plan rev 1, Q2 A). Rejected by the user's decision of Q4: the files are local. A bucket also needs a migration and an upload step.
2. **A separate ingest of the 9 brackets with the review tool** (Q1 B). Rejected. The next run of the event deletes them (ADR-119 §3 b). Promote cannot carry them, because no recorded run holds them.
3. **Wait for Fencing Time** (Q1 C). Rejected for now: the time is not known (I79). If the organizer sets the status, the API listing wins (§3).
4. **Give a file listing the source kind `FTL`,** so that the old N14 rule writes its URL. Rejected: the record of the source would be false (ADR-055).
5. **Put the file listings into the hashed Tournament Events List.** Rejected: the daily close on GitHub Actions has no files, so its hash would always differ.

## Consequences

- New: `python/pipeline/local_listings.py`, `python/tests/test_local_listings.py` (LFILE.READ.01–11, LFILE.ROUTE.01–07, LFILE.NOTE.01–02, LFILE.STOP.01–05, LFILE.PROMOTE.01–04), REPO.04 in `python/tests/test_repo_hygiene.py`, the rule `local-inputs/` in `.gitignore`, the refusal kind `local_file` (`core/contract.py`), `DbConnector.last_finished_run`.
- Changed: `_WEB_SOURCE_KINDS` holds `FILE_IMPORT` (LFILE.URL.01–02). The N14.5 test no longer names `FILE_IMPORT`. `ListingLog.add_round` keeps `source` and `file`. `ingest_recorded` calls the stop and the notes after the read. The conftest points `local_listings.ROOT` at the folder of each test, so no test reads a real file.
- No migration and no new database object.
- The session cleanup removes a checkout after 30 days, and its files with it (I122). After promote, the evidence of each tournament is its URL, and the rows are in the database. A later run of the event needs new files.
- The way serves Budapest now (the user's decision of Q5). If the same operator error comes again at a later event, the same steps serve it.

## Open items

- The ingest of Budapest on CERT has the word of the user (29 Nov 2026: "Yes, go to CERT"). Promote waits for the next word of the user.

## Amendment (2026-11-29, plan rev 3, Q8 A) — the run on the computer reaches CERT and PROD through `scripts/cloud-run.sh`

**Status:** Signed by the user in chat on 2026-11-29 ("Q8 A"). Built test-first.

**Context.** The runbook says: run the ingest on CERT on the computer that holds the files. The pipeline opens its database client with `SUPABASE_URL` and `SUPABASE_KEY` (`python/pipeline/db_connector.py`, `python/pipeline/ingest_cli.py`). On that computer they name LOCAL. Its `.env` holds the access token of the Management API and the refs of CERT and PROD. It holds no service-role key of CERT or PROD (I127).

GitHub Actions holds the keys, but its runner does not hold the files (I121).

**Decision.** `scripts/cloud-run.sh <cert|prod> -- <command>` runs one command with the API URL and the service-role key of that project:

- It reads the access token through the shared reader `scripts/supabase-token.sh`, so `.env` wins. It reads the ref from the environment, else from `.env`.
- It asks the Management API for the keys of the project (`GET /v1/projects/<ref>/api-keys`), and it takes the key with the name `service_role`, never the anon key.
- It gives `SUPABASE_URL` and `SUPABASE_KEY` to the one command, in its environment only, and the command replaces the script (`exec`). The exit code is the exit code of the command.
- It prints no key and writes no key to a file. The token goes to `curl` on its standard input (`-H @-`), so it is not on a command line either.
- The script stops before the command in five cases. Its message gives the status and the project, never the body of the answer.
  - The target is not `cert` or `prod`.
  - No command follows `--`.
  - No token exists.
  - The Management API refuses the request.
  - The answer holds no service-role key.

The runbook commands load `.env` in a subshell for the Telegram token, and set `FTL_READS=off` as the repository variable does. Then they call the script for the ingest on CERT and for promote on PROD.

**Rejected.** The user copies the two service-role keys into `.env` (B): then the keys stay on the disk of the computer. A run on GitHub Actions with the files (C): the files name fencers, and the repository and its logs are public.

**Tests.** CLOUDRUN.01–05 in `python/tests/test_cloud_run_script.py` run the script with a stub `curl` and a stub command on a PATH that holds nothing else, as `python/tests/test_schema_fingerprint.py` does. On 2026-11-29 one real read of CERT through the script gave a key with the role claim `service_role`, and no key in the output.

## Amendment (2026-12-06, by ADR-124) — a local file is the way to a result in the delay of FencingTimeLive

**Source:** `doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html` rev 5 (section 08), signed by the user in chat on 6 December 2026 ("I accept it. all decisions as recommended. proceed"). The user signed the text of ADR-124 in chat on 6 December 2026 ("Yes, sign ADR-124").

In the international route, a local file of a listing gives a result in the safe delay window of FencingTimeLive. The SPWS route and the PZSz route read no local file. Each message of a wait names the local file for an international event only. [ADR-124](124-results-delay-of-fencingtimelive.md) has the rule of the delay and its eight diagrams. These are the diagrams of this record:

<p><img src="../assets/diagrams/results-readers.svg" alt="Which reader reads which results link, and where each reader gives its output" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-ingest-sequence.svg" alt="The ingest of one event from its results links, as a sequence of calls" style="max-width:100%"></p>
