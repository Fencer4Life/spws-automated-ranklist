"""CERT's FTL ledger and session store (python/scrapers/ftl_ledger.py, ADR-120).

FTL.STORE.01  a draw names the Warsaw day and the caps, and reads the grant
FTL.STORE.02  a give-back returns the day's count
FTL.STORE.03  the stored session is read with its expiry; none is None
FTL.STORE.04  a failed store or drop never repeats the cookie
FTL.STORE.05  without the access token there is no ledger, so no read
FTL.SEED.01   the PROD seed export never names the two tables
FTL.STORE.06 to FTL.STORE.11  the count of the FTL_API reader and the kept
              Tournament Events List (plan ftl-results-api-reader rev 8, step 12)
FTL.SEED.02   the PROD seed export never names the kept list
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


class _Transport:
    """Management-API transport: records each statement, answers in turn."""

    def __init__(self, *answers: Any, fail: str | None = None):
        self.answers = list(answers)
        self.sql: list[str] = []
        self.fail = fail

    def fetch_json(self, sql: str) -> Any:
        self.sql.append(sql)
        if self.fail is not None:
            from python.pipeline.promotion.refresh import SqlError

            raise SqlError(f"{self.fail}: {sql}")
        return self.answers.pop(0) if self.answers else None


def test_FTL_STORE_01_a_draw_names_the_day_and_the_caps():
    from python.scrapers.ftl_auth import DAILY_REQUESTS, DAILY_SIGN_INS, Grant
    from python.scrapers.ftl_ledger import CertLedger

    t = _Transport(
        {
            "requests": 10,
            "sign_ins": 0,
            "used_requests": 40,
            "used_sign_ins": 1,
            "cap_requests": 120,
            "cap_sign_ins": 2,
        }
    )
    grant = CertLedger(t, today=lambda: dt.date(2026, 11, 14)).take(10, 0)
    assert grant == Grant(10, 0, 40, 1, 120, 2)
    assert t.sql == [
        "SELECT fn_ftl_ledger_take('2026-11-14'::date, 10, 0, "
        f"{DAILY_REQUESTS}, {DAILY_SIGN_INS}) AS j"
    ]


def test_FTL_STORE_02_a_give_back_returns_the_days_count():
    from python.scrapers.ftl_ledger import CertLedger

    t = _Transport({"used_requests": 33})
    assert CertLedger(t, today=lambda: dt.date(2026, 11, 14)).give_back(7) == 33
    assert t.sql == ["SELECT fn_ftl_ledger_give_back('2026-11-14'::date, 7) AS j"]


def test_FTL_STORE_03_the_stored_session_is_read_with_its_expiry():
    from python.scrapers.ftl_auth import StoredSession
    from python.scrapers.ftl_ledger import CertSessionStore

    stored = CertSessionStore(
        _Transport({"cookie": "s%3Aabc", "expires_at": "2026-11-14T00:08:06+00:00"})
    )
    assert stored.get() == StoredSession(
        "s%3Aabc", dt.datetime(2026, 11, 14, 0, 8, 6, tzinfo=dt.UTC)
    )
    assert CertSessionStore(_Transport(None)).get() is None


def test_FTL_STORE_04_a_failed_store_never_repeats_the_cookie():
    from python.scrapers.ftl_auth import FtlAuthError
    from python.scrapers.ftl_ledger import CertSessionStore

    store = CertSessionStore(_Transport(fail="ERROR"))
    expires = dt.datetime(2026, 11, 14, tzinfo=dt.UTC)
    for act in (lambda: store.put("SECRET-SID", expires), lambda: store.drop("SECRET-SID")):
        with pytest.raises(FtlAuthError) as failed:
            act()
        assert "SECRET-SID" not in str(failed.value)
        assert failed.value.__cause__ is None and failed.value.__context__ is not None
        assert failed.value.__suppress_context__


def test_FTL_STORE_05_without_the_token_there_is_no_ledger():
    from python.scrapers.ftl_auth import FtlAuthError
    from python.scrapers.ftl_ledger import cert_stores

    with pytest.raises(FtlAuthError, match="only with a ledger"):
        cert_stores()


def test_FTL_WF_01_every_step_that_reads_fencingtimelive_holds_the_ledgers_token():
    """A step with the key of the FTL_API reader and no SUPABASE_ACCESS_TOKEN
    cannot reach CERT's ledger, so it cannot read FTL at all (ADR-120 §1). No
    step holds the login of the old reader: the sign-in ended (ADR-130 §10)."""
    import yaml

    missing = []
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in (doc.get("jobs") or {}).items():
            outer = {**(doc.get("env") or {}), **(job.get("env") or {})}
            for step in job.get("steps") or []:
                env = {**outer, **(step.get("env") or {})}
                assert "FTL_USERNAME" not in env and "FTL_PASSWORD" not in env, path.name
                if "FTL_API_KEY" in env and "SUPABASE_ACCESS_TOKEN" not in env:
                    missing.append(f"{path.name} :: {job_name} :: {step.get('name')}")
    assert missing == []


def test_FTL_WF_02_every_step_that_reads_fencingtimelive_holds_the_api_secrets():
    """The FTL_API reader is the reader in use (plan ftl-results-api-reader rev 8,
    step 16): each step that reads FencingTimeLive holds the two secrets of the
    API, from the repository secrets, and the token of the ledger. GitHub
    Actions refuses FTL_SOURCE, so such a step reads the API."""
    import yaml

    want = {
        "FTL_API_KEY": "${{ secrets.FTL_API_KEY }}",
        "FTL_API_BASE": "${{ secrets.FTL_API_BASE }}",
    }
    missing, steps = [], 0
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in (doc.get("jobs") or {}).items():
            outer = {**(doc.get("env") or {}), **(job.get("env") or {})}
            for step in job.get("steps") or []:
                env = {**outer, **(step.get("env") or {})}
                if "FTL_API_KEY" not in env:
                    continue
                steps += 1
                where = f"{path.name} :: {job_name} :: {step.get('name')}"
                for name, value in want.items():
                    if env.get(name) != value:
                        missing.append(f"{where} :: {name}")
                if "SUPABASE_ACCESS_TOKEN" not in env:
                    missing.append(f"{where} :: SUPABASE_ACCESS_TOKEN")
    assert missing == []
    assert steps == 10  # nine steps of eight workflows, and the API test


def test_FTL_SEED_01_the_ledger_and_the_session_never_enter_the_prod_seed():
    """ADR-120: both tables are CERT's; the export names its tables one by one."""
    source = (ROOT / "python/pipeline/export_seed.py").read_text(encoding="utf-8")
    assert "ftl_read_ledger" not in source
    assert "ftl_session" not in source


def test_FTL_WF_02_every_step_that_named_the_switch_names_it_still():
    """K2 (closing plan rev 5): FTL_READS comes from the repository variable in
    each step that names it. The sign-in ended (ADR-130 §10), so the switch
    has nothing to stop; its lines stay until the code of the sign-in goes."""
    import yaml

    missing = []
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in (doc.get("jobs") or {}).items():
            outer = {**(doc.get("env") or {}), **(job.get("env") or {})}
            for step in job.get("steps") or []:
                env = {**outer, **(step.get("env") or {})}
                if "FTL_READS" in env and env.get("FTL_READS") != "${{ vars.FTL_READS }}":
                    missing.append(f"{path.name} :: {job_name} :: {step.get('name')}")
    assert missing == []


# The FTL_API reader (plan ftl-results-api-reader-2026-11-27 rev 8, step 12:
# Q5 A, the cap of 1200 in the same ledger; Q17 A, the kept Tournament Events List).


def test_FTL_STORE_06_an_api_draw_names_the_day_and_the_cap_of_the_api():
    from python.scrapers.ftl_api import DAILY_REQUESTS, ApiGrant
    from python.scrapers.ftl_ledger import CertApiLedger

    t = _Transport({"requests": 10, "used_requests": 40, "cap_requests": 1200})
    grant = CertApiLedger(t, today=lambda: dt.date(2026, 11, 29)).take(10)
    assert grant == ApiGrant(10, 40, 1200)
    assert t.sql == [
        f"SELECT fn_ftl_api_ledger_take('2026-11-29'::date, 10, {DAILY_REQUESTS}) AS j"
    ]


def test_FTL_STORE_07_an_api_give_back_returns_the_days_count():
    from python.scrapers.ftl_ledger import CertApiLedger

    t = _Transport({"used_requests": 33})
    assert CertApiLedger(t, today=lambda: dt.date(2026, 11, 29)).give_back(7) == 33
    assert t.sql == ["SELECT fn_ftl_api_ledger_give_back('2026-11-29'::date, 7) AS j"]


def test_FTL_STORE_08_a_kept_list_is_read_with_its_age_and_none_is_none():
    from python.scrapers.ftl_ledger import CertKeptLists

    tid = "AB" * 16
    entries = [{"event_id": "1A" * 16, "name": "Vet-50 Men's Epee"}]
    t = _Transport(entries)
    assert CertKeptLists(t).get(tid, 900) == entries
    assert len(t.sql) == 1
    assert "fn_ftl_events_list_get(p->>'id', (p->>'age')::integer)" in t.sql[0]
    assert f'"id": "{tid}"' in t.sql[0] and '"age": 900' in t.sql[0]
    assert CertKeptLists(_Transport(None)).get(tid, 900) is None
    assert CertKeptLists(_Transport([])).get(tid, 900) == []


def test_FTL_STORE_09_a_kept_list_goes_to_cert_as_one_jsonb_literal():
    from python.scrapers.ftl_ledger import CertKeptLists

    tid = "AB" * 16
    t = _Transport({"kept": True, "entries": 1})
    CertKeptLists(t).put(tid, [{"event_id": "1A" * 16, "name": "Vet-50 Men's Epee"}])
    assert len(t.sql) == 1
    sql = t.sql[0]
    assert "fn_ftl_events_list_put(p->>'id', p->'entries')" in sql
    assert "Vet-50 Men's Epee" in sql and "::jsonb" in sql
    assert "'Vet-50 Men" not in sql  # the name is inside a dollar-quoted literal


def test_FTL_STORE_10_a_failed_kept_store_names_the_kind_only():
    from python.scrapers.ftl_api import FtlApiError
    from python.scrapers.ftl_ledger import CertKeptLists

    store = CertKeptLists(_Transport(fail="ERROR"))
    for act in (
        lambda: store.get("AB" * 16, 900),
        lambda: store.put("AB" * 16, [{"name": "Vet-50 Men's Epee"}]),
    ):
        with pytest.raises(FtlApiError) as failed:
            act()
        assert "SqlError" in str(failed.value)
        assert "Epee" not in str(failed.value) and "SELECT" not in str(failed.value)
        assert failed.value.__suppress_context__


def test_FTL_STORE_12_a_refused_kept_list_gives_the_reason_of_the_function():
    """FTL.STORE.12 (fix plan kept-events-list-accepts-age-and-size, F3, 17 Dec
    2026). When the database function refuses a list, the error gives the text
    of the function: it names fields only. The statement, which has the names
    of the entries, stays out. On 17 Dec 2026 the message gave only the type of
    the error, and the administrator could not see the cause."""
    from python.scrapers.ftl_api import FtlApiError
    from python.scrapers.ftl_ledger import CertKeptLists

    reason = (
        "FTL_EVENTS_LIST: a kept list is an array of entries with the fields event_id, "
        "name, gender, finished, date, weapon, age and size only, for a 32-character ID"
    )
    refused = f"Failed to run sql query: ERROR:  P0001: {reason}\nCONTEXT:  PL/pgSQL function"
    store = CertKeptLists(_Transport(fail=refused))
    with pytest.raises(FtlApiError) as failed:
        store.put("AB" * 16, [{"name": "Vet-50 Men's Epee", "club": "x"}])
    text = str(failed.value)
    assert text.endswith(reason)
    assert "could not be kept on CERT" in text
    assert "Epee" not in text and "SELECT" not in text and "CONTEXT" not in text
    assert failed.value.__suppress_context__


def test_FTL_STORE_11_without_the_token_the_api_reader_has_no_ledger():
    from python.scrapers.ftl_api import FtlApiError
    from python.scrapers.ftl_ledger import cert_api_stores

    with pytest.raises(FtlApiError, match="only with the ledger"):
        cert_api_stores()


def test_FTL_SEED_02_the_kept_list_never_enters_the_prod_seed():
    """Q11 B: the kept list is CERT's; the export names its tables one by one."""
    source = (ROOT / "python/pipeline/export_seed.py").read_text(encoding="utf-8")
    assert "ftl_events_list" not in source
