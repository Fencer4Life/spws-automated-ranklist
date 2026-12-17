---
name: ftl-scrape
description: "MANDATORY whenever a task needs data from FencingTimeLive (fencingtimelive.com) in this repo (SPWS Automated Ranklist System): event results, the entries of an event, the fencers of an entry. NEVER sign in to FencingTimeLive, never read one of its pages, never ask for, store or restore an e-mail and password pair. The sign-in ended on 16 Dec 2026 (ADR-130 §10) after FencingTimeLive blocked the e-mail addresses of the association two times. Each read goes through the FTL_API reader (python/scrapers/ftl_api.py, open_api_reader), which uses Fencing Time's Final Results API with a key. Triggers on: scrape FTL, a fencingtimelive.com URL, /events/results, tournaments/eventSchedule, 'log in to Fencing Time Live', FTL session, FTL_USERNAME, FTL_PASSWORD, get_authed_ftl_client, FTL_SOURCE=web_scrape, EVF or FIE results on FTL, 'read the event again', 'Discovered 0 URLs'."
---

# FencingTimeLive: the FTL_API reader only. No sign-in, no page read.

## The rule: read it first

The user, 16 Dec 2026, after FencingTimeLive blocked the e-mail addresses of the
association for the second time:

> my emails are blocked again. this means YOU USED the FTL scraper again YOU BLOCK that shit now. and remove all email password pairs you have in store so you not use it again. use the FUCKING FTL API

- **Never sign in to FencingTimeLive.** Not from a script, not from a browser
  pane, not with the user's Chrome.
- **Never read a page of FencingTimeLive.** Not with `httpx`, `curl`, a browser
  tool or a fetch tool.
- **Never ask for, store or restore an e-mail and password pair** of
  FencingTimeLive. The two repository secrets and the two `.env` lines are
  deleted. No workflow names them. Do not put them back.
- **Each read goes through the FTL_API reader.** A script that reads
  FencingTimeLive first asserts that `FTL_USERNAME` and `FTL_PASSWORD` are
  absent from its environment.

The code agrees with the rule (ADR-130 §10, tests FTLAUTH.END.01–04):

- `get_authed_ftl_client()` of `python/scrapers/ftl_auth.py` refuses each call
  with `FtlAuthError` ("the sign-in to FencingTimeLive ended ..."). No variable
  turns it on.
- A run on LOCAL that names the old reader with `FTL_SOURCE=web_scrape` stops
  before a request. A run on GitHub Actions refuses that variable.
- The code of the sign-in and of the old page reader stays in the repository
  until its own plan deletes it. Do not call `_sign_in_session`.

## The reader

```python
from python.scrapers.ftl_api import open_api_reader

with open_api_reader() as reader:
    kept, skipped = reader.tournament_events_list(event_url)   # the entries of one event
    content = reader.content(uuid)      # the fencers of one entry, with or without a place
    parsed = reader.results(uuid)       # one ParsedTournament
    print(reader.sent)                  # the requests that this reader sent
```

- `event_url` is the stored `eventSchedule` link of the event. Do not change
  the stored text of a link.
- `content(uuid)` and `results(uuid)` use the same two answers of the API, so
  one entry costs two requests.
- The reader needs `FTL_API_KEY` and `FTL_API_BASE` (the `.env` of the checkout
  on LOCAL, the secrets of GitHub Actions in a workflow) and
  `SUPABASE_ACCESS_TOKEN` for the day's count on CERT. With one of them absent,
  it opens nothing and sends nothing. Never print the key or the base URL.
- An error of the reader (`FtlApiError`) names the request and its status. It
  never holds the key, the base URL or a name of a fencer.

A full read of an event goes through the route, not through the reader by hand:
`python.pipeline.ingest_cli.read_event`, or the command `ingest` of Admin. The
route reads each final entry and runs the content validation
(`python/pipeline/content_validation.py`, ADR-130). The fencers and the places
of an entry decide what the entry is, and a field of the source is a hint.

## The limits

- **1,200 requests a day** for all runs, CI and LOCAL together, counted on CERT
  (ADR-120 §1). **200 requests for one reader.** A spent count gives
  `FtlApiBudgetSpent`, and nothing is sent.
- **The Tournament Events List of one event: a minimum of 15 minutes between two
  requests.** The reader keeps the last list of each event on CERT and gives it
  again in those 15 minutes with no request. Do not go around the kept list.
- One request each second. The reader never waits for a limit and never tries a
  refused request again in a loop.
- **Do not read FencingTimeLive again to investigate.** Read the run rows of
  CERT (`jsonb_listings`, with the content validation report) and the saved
  reads first: they hold what the API gave. A read on LOCAL is one event, only
  when the user asks for it, and the reply reports its cost (`reader.sent`).

## What the API does not give

The Final Results API gives the entries of an event, the fencers of an entry and
the final results. It gives no page, no tableau, no pool sheet and no team-match
sheet. If a task needs one of these, say so and ask the user. Do not read the
page. For a question about an EVF event, read EVF's own results first
(`EvfApiClient`, `python/scrapers/evf_results.py`).

## Call sites to copy from

`python/pipeline/international_sources.py` (`_classify_ftl`, `read_brackets`),
`python/pipeline/ingest_cli.py` (`read_event`), `python/tools/ftl_api_check.py`
(the daily check of the API), `python/scrapers/ftl_source.py` (`open_reader`,
the reader contract).
