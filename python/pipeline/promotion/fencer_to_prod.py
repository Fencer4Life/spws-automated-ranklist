"""The workflow "fencer to PROD" (ADR-129 release 2, C8 and C9, D13 A).

The refresh before each CERT ingest makes the fencers of CERT equal to the
fencers of PROD. So a save, a merge or a delete of a fencer that the
administrator does on CERT must go to PROD, or the next refresh undoes it.

The Admin page records the send on CERT (tbl_fencer_send) and starts the
workflow. This module reads that row, asks PROD for a dry run, applies
(fn_fencer_to_prod, one transaction), and writes the state on CERT. A refusal
writes nothing on PROD: the row of the fencer shows its reason, and Telegram
names both sides.

    python -m python.pipeline.promotion.fencer_to_prod --fencer 381

One ingest again, after the last new fencer (plan
doc/plans/promote-waits-for-fencer-sends-plan-2026-12-18.html, D1 A, D2 A): a
send of a fencer that a CERT run made (a save that creates him on PROD, a
merge or a delete of him) starts the CERT ingest of that run again only when
no other new fencer of the event still waits. Each earlier send names the
fencers that still wait. When the ingest again passes its gate, it starts the
promote itself (ingest-event.yml, input promote_after_gate).

Tests: python/tests/test_fencer_to_prod.py (FTP.01-19).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

WRITTEN = "WRITTEN"
REFUSED = "REFUSED"
SAVE = "SAVE"
MERGE = "MERGE"
DELETE = "DELETE"
ALLOW = "ALLOW"  # Q1 A: the take-back of a kept delete decision


class SendError(Exception):
    """The send cannot start: CERT holds no record of it."""


class Cert(Protocol):
    def send_row(self, id_fencer: int) -> dict | None: ...

    def fencer(self, id_fencer: int) -> dict | None: ...

    def finish(self, id_fencer: int, state: str, reason: str | None) -> None: ...

    def runs_to_ingest_again(self, id_fencer: int) -> list[dict]: ...

    def waiting_fencers(self, event_code: str) -> list[dict]: ...


class Prod(Protocol):
    def call(self, action: str, payload: dict, dry_run: bool, admin: str | None) -> dict: ...


@dataclass
class Outcome:
    state: str
    did: str | None = None
    reason: str | None = None
    #: (event code, season end year) of each CERT run to ingest again.
    ingest_again: list[tuple[str, int]] = field(default_factory=list)
    #: Event code -> the names of its new fencers that still wait (D1 A).
    waiting: dict[str, list[str]] = field(default_factory=dict)


def save_payload(fencer: dict) -> dict:
    """What PROD needs for a save: the identity of CERT. The aliases are the
    names that the fencer had, so a changed name is still the same person."""
    return {
        "id_fencer": int(fencer["id_fencer"]),
        "surname": fencer["txt_surname"],
        "first_name": fencer["txt_first_name"],
        "birth_year": fencer.get("int_birth_year"),
        "estimated": bool(fencer.get("bool_birth_year_estimated")),
        "gender": fencer.get("enum_gender"),
        "nationality": fencer.get("txt_nationality"),
        "previous_names": list(fencer.get("json_name_aliases") or []),
    }


def _who(action: str, payload: dict) -> str:
    """The fencer of a send, as the Telegram message names him. Telegram may
    name a fencer; a job log may not (the repository is public)."""
    if action == MERGE:
        s, d = payload.get("survivor") or {}, payload.get("duplicate") or {}
        return (
            f"{d.get('surname')} {d.get('first_name')} #{d.get('id_fencer')} into "
            f"{s.get('surname')} {s.get('first_name')} #{s.get('id_fencer')}"
        )
    return f"{payload.get('surname')} {payload.get('first_name')} #{payload.get('id_fencer')}"


def _refuse(
    cert: Cert,
    id_fencer: int,
    action: str,
    payload: dict,
    answer: dict,
    notify: Callable[[str], None],
) -> Outcome:
    reason = f"{answer.get('code')}: {answer.get('reason')}"
    cert.finish(id_fencer, REFUSED, reason)
    notify(
        f"⚠️ Fencer to PROD refused ({action.lower()}): {_who(action, payload)}.\n"
        f"{answer.get('reason')}.\nPROD is not changed. The row of the fencer on CERT shows the reason."
    )
    return Outcome(REFUSED, reason=reason)


def send(id_fencer: int, *, cert: Cert, prod: Prod, notify: Callable[[str], None]) -> Outcome:
    """Send one recorded save, merge or delete of CERT to PROD."""
    row = cert.send_row(id_fencer)
    if row is None:
        raise SendError(f"CERT holds no send for fencer {id_fencer}; the Admin page records it")
    action = row["txt_action"]
    admin = row.get("txt_admin")

    if action == SAVE:
        fencer = cert.fencer(id_fencer)
        if fencer is None:
            reason = "NOT_ON_CERT: CERT has no fencer with this id"
            cert.finish(id_fencer, REFUSED, reason)
            return Outcome(REFUSED, reason=reason)
        payload = save_payload(fencer)
    else:
        # Only the database writes this payload: fn_admin_merge_fencers,
        # fn_delete_ingest_fencer and fn_allow_deleted_fencer build it, and
        # the Admin page can neither call fn_fencer_send_start nor write the
        # table (FADM.51). A send again keeps it (fn_fencer_send_again).
        payload = dict(row.get("jsonb_payload") or {})

    try:
        answer = prod.call(action, payload, True, admin)
        if answer.get("status") == "refused":
            return _refuse(cert, id_fencer, action, payload, answer, notify)
        answer = prod.call(action, payload, False, admin)
        if answer.get("status") == "refused":
            return _refuse(cert, id_fencer, action, payload, answer, notify)
    except Exception as e:
        cert.finish(id_fencer, REFUSED, f"RUN_FAILED: {type(e).__name__}: {e}")
        raise

    did = answer.get("did")
    cert.finish(id_fencer, WRITTEN, did)
    out = Outcome(WRITTEN, did=did)
    subject = _subject(action, did, id_fencer, payload)
    if subject is not None:
        _ingest_again_or_wait(cert, subject, out)
    lines = _run_lines(out)
    if action == SAVE and did == "created":
        notify(f"✅ Fencer to PROD: {_who(action, payload)} is now a fencer of PROD.{lines}")
    elif did in ("merged", "deleted", "allowed") or lines:
        notify(
            f"✅ Fencer to PROD ({action.lower()}): {_who(action, payload)}. PROD: {did}.{lines}"
        )
    return out


def _subject(action: str, did: str | None, id_fencer: int, payload: dict) -> int | None:
    """The fencer whose CERT runs this send can make ready for the promote:
    the fencer that a save created on PROD, the fencer that a delete removed,
    and the duplicate of a merge (a run made him). A merge or a delete of a
    fencer that PROD never had gives did = nothing, and it still counts (I31)."""
    if action == SAVE:
        return id_fencer if did == "created" else None
    if action == DELETE:
        return int(payload.get("id_fencer") or id_fencer)
    if action == MERGE:
        duplicate = payload.get("duplicate") or {}
        return int(duplicate["id_fencer"]) if duplicate.get("id_fencer") is not None else None
    return None


def _ingest_again_or_wait(cert: Cert, subject: int, out: Outcome) -> None:
    """D1 A: a run is ingested again only after its last new fencer. The state
    of this send is WRITTEN already, so it no longer waits."""
    for r in cert.runs_to_ingest_again(subject):
        code, year = str(r["txt_event_code"]), int(r["int_season_end_year"])
        still = [str(w["name"]) for w in cert.waiting_fencers(code)]
        if still:
            out.waiting[code] = still
        else:
            out.ingest_again.append((code, year))


def _plural(n: int) -> str:
    """ "1 new fencer still waits", "2 new fencers still wait"."""
    return f"{n} new fencer" + ("" if n == 1 else "s")


def _waits(n: int) -> str:
    return "waits" if n == 1 else "wait"


def _run_lines(out: Outcome) -> str:
    """The lines of the runs for Telegram. No line tells the administrator to
    send promote: the promote follows the passed gate of the ingest (D2 A, I30)."""
    lines = [
        f"\n{_plural(len(names))} of {code} still {_waits(len(names))} in Nowo zaczytani: "
        f"{', '.join(names)}. "
        "The CERT ingest starts again after the last one."
        for code, names in sorted(out.waiting.items())
    ]
    lines += [
        f"\nNo new fencer of {code} waits: the CERT ingest starts again, and the promote "
        "follows when its gate passes."
        for code, _ in out.ingest_again
    ]
    return "".join(lines)


# ---------------------------------------------------------------------------
# The two databases
# ---------------------------------------------------------------------------


class SqlCert:
    """CERT through the Management API: reads on a read-only transport, and the
    one write (the state of the send) on a writable transport used for nothing else."""

    def __init__(self, read: Any, write: Any):
        if not getattr(read, "read_only", False) or getattr(write, "read_only", True):
            raise SendError(
                "CERT needs a read-only transport to read and a writable one for the state"
            )
        self._read = read
        self._write = write

    def send_row(self, id_fencer: int) -> dict | None:
        return self._read.fetch_json(
            f"SELECT to_jsonb(s) AS j FROM tbl_fencer_send s WHERE s.id_fencer = {int(id_fencer)}"
        )

    def fencer(self, id_fencer: int) -> dict | None:
        return self._read.fetch_json(
            "SELECT jsonb_build_object('id_fencer', f.id_fencer, 'txt_surname', f.txt_surname, "
            "'txt_first_name', f.txt_first_name, 'int_birth_year', f.int_birth_year, "
            "'bool_birth_year_estimated', f.bool_birth_year_estimated, 'enum_gender', f.enum_gender, "
            "'txt_nationality', f.txt_nationality, 'json_name_aliases', coalesce(f.json_name_aliases, '[]'::jsonb)) AS j "
            f"FROM tbl_fencer f WHERE f.id_fencer = {int(id_fencer)}"
        )

    def finish(self, id_fencer: int, state: str, reason: str | None) -> None:
        from python.pipeline.promotion.refresh import _literal as literal

        self._write.fetch_json(
            "SELECT jsonb_build_object('recorded', TRUE) AS j FROM "
            f"(SELECT fn_fencer_send_finish({int(id_fencer)}, ({literal(state)}) #>> '{{}}', "
            f"({literal(reason)}) #>> '{{}}')) x"
        )

    def waiting_fencers(self, event_code: str) -> list[dict]:
        """The new fencers of the event's CERT runs that still wait for a send
        to PROD (fn_fencers_made_by_ingest, bool_waits), as "SURNAME First"."""
        from python.pipeline.promotion.refresh import _literal as literal

        return (
            self._read.fetch_json(
                "SELECT coalesce(jsonb_agg(jsonb_build_object('id_fencer', f.id_fencer, "
                "'name', f.txt_surname || ' ' || f.txt_first_name) ORDER BY f.txt_surname, "
                "f.txt_first_name, f.id_fencer), '[]'::jsonb) AS j "
                "FROM fn_fencers_made_by_ingest() m JOIN tbl_fencer f ON f.id_fencer = m.id_fencer "
                f"WHERE m.bool_waits AND m.txt_event_code = ({literal(event_code)}) #>> '{{}}'"
            )
            or []
        )

    def runs_to_ingest_again(self, id_fencer: int) -> list[dict]:
        """The latest CERT run of each event, when it made this fencer and PROD
        does not have it yet (no promote, or a promote that did not apply)."""
        return (
            self._read.fetch_json(
                "SELECT coalesce(jsonb_agg(jsonb_build_object('txt_event_code', r.txt_event_code, "
                "'int_season_end_year', r.int_season_end_year) ORDER BY r.txt_event_code), '[]'::jsonb) AS j "
                "FROM tbl_ingest_run r WHERE r.txt_environment = 'cert' AND r.txt_status = 'FINISHED' "
                "AND r.id_ingest_run = (SELECT max(x.id_ingest_run) FROM tbl_ingest_run x "
                "WHERE x.txt_event_code = r.txt_event_code AND x.txt_environment = 'cert') "
                "AND coalesce(r.jsonb_promote ->> 'outcome', '') NOT IN ('applied', 'skipped') "
                "AND EXISTS (SELECT 1 FROM jsonb_array_elements(coalesce(r.jsonb_master_data -> 'created', '[]'::jsonb)) c "
                f"WHERE (c ->> 'id_fencer')::INT = {int(id_fencer)})"
            )
            or []
        )


class ApiProd:
    """fn_fencer_to_prod as one call of PROD's service-role API (PostgREST)."""

    def __init__(self, db: Any):
        self._sb = db._sb

    def call(self, action: str, payload: dict, dry_run: bool, admin: str | None) -> dict:
        return (
            self._sb.rpc(
                "fn_fencer_to_prod",
                {"p_action": action, "p_payload": payload, "p_dry_run": dry_run, "p_admin": admin},
            )
            .execute()
            .data
            or {}
        )


def _output(**values: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")


def main(argv: Iterable[str] | None = None) -> int:
    from python.pipeline.db_connector import create_db_connector
    from python.pipeline.notifications import TelegramNotifier
    from python.pipeline.promotion.refresh import ManagementTransport
    from python.supabase_token import supabase_access_token
    from python.tools._backends import CERT_REF

    parser = argparse.ArgumentParser(
        description='The workflow "fencer to PROD" (ADR-129 release 2).'
    )
    parser.add_argument(
        "--fencer", type=int, required=True, help="the fencer id of the send that CERT recorded"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    token = supabase_access_token()
    if not token:
        print("SUPABASE_ACCESS_TOKEN is required to read CERT", file=sys.stderr)
        return 1
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    )
    cert = SqlCert(
        ManagementTransport(CERT_REF, token, read_only=True),
        ManagementTransport(CERT_REF, token, read_only=False),
    )
    try:
        out = send(
            args.fencer, cert=cert, prod=ApiProd(create_db_connector()), notify=notifier.send
        )
    except SendError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    # The job log is public: the state, the event codes and counts only, no name.
    print(
        f"fencer to PROD: fencer {args.fencer}: {out.state}" + (f" ({out.did})" if out.did else "")
    )
    for code, names in sorted(out.waiting.items()):
        print(f"fencer to PROD: {code}: {len(names)} new fencer(s) still wait; no ingest again yet")
    # The matrix of the job "ingest again" of fencer-to-prod.yml.
    _output(
        state=out.state,
        count=str(len(out.ingest_again)),
        ingest_again=json.dumps(
            [{"event_code": code, "season_end_year": year} for code, year in out.ingest_again]
        ),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
