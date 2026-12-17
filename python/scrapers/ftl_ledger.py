"""CERT's FTL ledger and session store (ADR-120 §1, §2).

`get_authed_ftl_client` builds these on its first read in a process: every
FTL request and sign-in of CI and LOCAL alike is drawn from one CERT row per
Warsaw day (`fn_ftl_ledger_take`, `fn_ftl_ledger_give_back`), and the session
cookie of the latest sign-in is kept in one CERT row (`fn_ftl_session_get`,
`_put`, `_drop`), so one sign-in serves every run for its 10 days. Both go
through the Management API with the access token every FTL step already
holds; without the token there is no ledger, and nothing reads FTL.

The cookie is a credential: it is passed as a jsonb literal and never repeated
in an error (a failed store raises with the error's kind only).

The FTL_API reader (plan ftl-results-api-reader-2026-11-27 rev 8, step 12) draws
from its own count in the same row (`fn_ftl_api_ledger_take`, `_give_back`; Q5 A),
and keeps the last Tournament Events List of each event (`fn_ftl_events_list_get`,
`_put`; Q17 A). `cert_api_stores` builds the two for a run.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

from python.scrapers.ftl_api import DAILY_REQUESTS as API_DAILY_REQUESTS
from python.scrapers.ftl_api import ApiGrant, FtlApiError
from python.scrapers.ftl_auth import (
    DAILY_REQUESTS,
    DAILY_SIGN_INS,
    FtlAuthError,
    Grant,
    StoredSession,
)

WARSAW = ZoneInfo("Europe/Warsaw")


def _warsaw_today() -> dt.date:
    return dt.datetime.now(WARSAW).date()


class CertLedger:
    """The day's allowance on CERT (tbl_ftl_read_ledger)."""

    def __init__(self, transport: Any, *, today: Callable[[], dt.date] = _warsaw_today):
        self.transport = transport
        self.today = today

    def take(self, requests: int, sign_ins: int) -> Grant:
        j = self.transport.fetch_json(
            f"SELECT fn_ftl_ledger_take('{self.today().isoformat()}'::date, {int(requests)}, "
            f"{int(sign_ins)}, {DAILY_REQUESTS}, {DAILY_SIGN_INS}) AS j"
        )
        return Grant(
            int(j["requests"]),
            int(j["sign_ins"]),
            int(j["used_requests"]),
            int(j["used_sign_ins"]),
            int(j["cap_requests"]),
            int(j["cap_sign_ins"]),
        )

    def give_back(self, requests: int) -> int:
        j = self.transport.fetch_json(
            f"SELECT fn_ftl_ledger_give_back('{self.today().isoformat()}'::date, "
            f"{int(requests)}) AS j"
        )
        return int(j["used_requests"])


class CertSessionStore:
    """The one stored FTL session on CERT (tbl_ftl_session)."""

    def __init__(self, transport: Any):
        self.transport = transport

    def get(self) -> StoredSession | None:
        j = self.transport.fetch_json("SELECT fn_ftl_session_get() AS j")
        if not j:
            return None
        return StoredSession(str(j["cookie"]), dt.datetime.fromisoformat(str(j["expires_at"])))

    def _call(self, sql: str, what: str, **params: Any) -> None:
        from python.pipeline.promotion.refresh import _literal as literal

        try:
            self.transport.fetch_json(sql.replace("{p}", f"(SELECT {literal(params)} AS p) a"))
        except Exception as e:  # the message could repeat the statement, cookie and all
            raise FtlAuthError(
                f"the FTL session could not be {what} on CERT ({type(e).__name__})"
            ) from None

    def put(self, cookie: str, expires_at: dt.datetime) -> None:
        self._call(
            "SELECT fn_ftl_session_put(p->>'cookie', (p->>'expires_at')::timestamptz) AS j FROM {p}",
            "stored",
            cookie=cookie,
            expires_at=expires_at.isoformat(),
        )

    def drop(self, cookie: str) -> None:
        self._call(
            "SELECT fn_ftl_session_drop(p->>'cookie') AS j FROM {p}", "dropped", cookie=cookie
        )


class CertApiLedger:
    """The day's count of the FTL_API reader on CERT
    (tbl_ftl_read_ledger.int_api_requests)."""

    def __init__(self, transport: Any, *, today: Callable[[], dt.date] = _warsaw_today):
        self.transport = transport
        self.today = today

    def _fetch(self, sql: str, what: str) -> Any:
        try:
            return self.transport.fetch_json(sql)
        except Exception as e:
            raise FtlApiError(
                f"the count of the FTL_API reader could not be {what} on CERT ({type(e).__name__})"
            ) from None

    def take(self, requests: int) -> ApiGrant:
        j = self._fetch(
            f"SELECT fn_ftl_api_ledger_take('{self.today().isoformat()}'::date, "
            f"{int(requests)}, {API_DAILY_REQUESTS}) AS j",
            "drawn",
        )
        return ApiGrant(int(j["requests"]), int(j["used_requests"]), int(j["cap_requests"]))

    def give_back(self, requests: int) -> int:
        j = self._fetch(
            f"SELECT fn_ftl_api_ledger_give_back('{self.today().isoformat()}'::date, "
            f"{int(requests)}) AS j",
            "given back",
        )
        return int(j["used_requests"])


# The refusal of fn_ftl_events_list_put: its own text, up to the first character
# that the function does not write (a line break, a quote of the statement).
_REFUSED_LIST = re.compile(r"FTL_EVENTS_LIST: [A-Za-z0-9_ ,-]+")


class CertKeptLists:
    """The last Tournament Events List of each event on CERT (tbl_ftl_events_list).
    CERT's clock decides the age."""

    def __init__(self, transport: Any):
        self.transport = transport

    def _call(self, sql: str, what: str, **params: Any) -> Any:
        from python.pipeline.promotion.refresh import _literal as literal

        try:
            return self.transport.fetch_json(
                sql.replace("{p}", f"(SELECT {literal(params)} AS p) a")
            )
        except Exception as e:  # the message could repeat the statement and its names
            # The text of the database function names fields only, so it goes
            # out: on 17 Dec 2026 a refused list gave the type of the error and
            # no cause.
            reason = _REFUSED_LIST.search(str(e))
            raise FtlApiError(
                f"the kept Tournament Events List could not be {what} on CERT ({type(e).__name__})"
                + (f": {reason.group(0)}" if reason else "")
            ) from None

    def get(self, tournament_id: str, max_age_seconds: int) -> list[dict[str, Any]] | None:
        j = self._call(
            "SELECT fn_ftl_events_list_get(p->>'id', (p->>'age')::integer) AS j FROM {p}",
            "read",
            id=tournament_id,
            age=int(max_age_seconds),
        )
        return None if j is None else list(j)

    def put(self, tournament_id: str, entries: list[dict[str, Any]]) -> None:
        self._call(
            "SELECT fn_ftl_events_list_put(p->>'id', p->'entries') AS j FROM {p}",
            "kept",
            id=tournament_id,
            entries=entries,
        )


def cert_api_stores() -> tuple[CertApiLedger, CertKeptLists]:
    """CERT's count of the FTL_API reader and its kept lists, through the
    Management API. Without the access token there is no ledger, and nothing is
    sent (ADR-120 §1)."""
    from python.pipeline.promotion.refresh import CERT_REF, ManagementTransport
    from python.supabase_token import supabase_access_token

    token = supabase_access_token()
    if not token:
        raise FtlApiError(
            "the FTL_API reader reads only with the ledger (ADR-120): "
            "SUPABASE_ACCESS_TOKEN is not set, so CERT's ledger cannot be reached; "
            "nothing was sent"
        )
    transport = ManagementTransport(CERT_REF, token, read_only=False)
    return CertApiLedger(transport), CertKeptLists(transport)


def cert_stores() -> tuple[CertLedger, CertSessionStore]:
    """CERT's ledger and session store, through the Management API."""
    from python.pipeline.promotion.refresh import CERT_REF, ManagementTransport
    from python.supabase_token import supabase_access_token

    token = supabase_access_token()
    if not token:
        raise FtlAuthError(
            "FTL is read only with a ledger (ADR-120): SUPABASE_ACCESS_TOKEN is not set, "
            "so CERT's ledger cannot be reached"
        )
    transport = ManagementTransport(CERT_REF, token, read_only=False)
    return CertLedger(transport), CertSessionStore(transport)
