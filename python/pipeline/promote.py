"""
CERT → PROD promotion (ADR-026 + reconciler amendment, pending sign-off).

Two modes:

* ``--mode event --event PPW1-2026-2027``  (default) — hands off to
  ``python.pipeline.promotion.replay``: promote replays the verified CERT run on
  PROD (ADR-108 §6). The per-result copy this mode used to make is retired.
* ``--mode calendar``            (reconciler — converges PROD's active-season
  event set to CERT's via full Create/Update/Delete, keyed on txt_code, through
  the single RPC ``fn_mirror_events_to_prod``. No code-prefix filter: this is
  ALL active-season events, not just EVF-coded ones. Does NOT touch tournaments
  or results — those stay owned by the replay, ``--mode event``).

Calendar mode shares the ``prod-write`` GitHub Actions concurrency group with
event-promote so the two never overlap. The RPC's own guards (organizer must
resolve, delete only a PLANNED zero-result event) are the backstop if the
group is bypassed (e.g. local runs).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from functools import partial

import httpx

from python.pipeline import md_writer
from python.pipeline.calendar_details import DETAIL_FIELDS
from python.pipeline.md_writer import Target
from python.pipeline.reconcile_report import compute_changes, compute_changes_by_id, render_report
from python.supabase_token import supabase_access_token

# I130: the text that fn_mirror_events_to_prod raises with its result in a dry run.
MIRROR_DRY_RUN_OK = "MIRROR_DRY_RUN_OK "


def mirror_dry_run_result(error_text: str) -> dict | None:
    """The result of a dry run of the event mirror, read from the text of its
    error (I130, plan renamed-event-gate-mirror-dry-run-and-report rev 3, Q2 A),
    or None when the error is not MIRROR_DRY_RUN_OK. The Management API returns
    a raised text in the "message" of its JSON body, then a CONTEXT line."""
    text = error_text
    start = text.find("{")
    if start >= 0:
        try:
            body = json.loads(text[start:])
        except json.JSONDecodeError:
            body = None
        if isinstance(body, dict) and isinstance(body.get("message"), str):
            text = body["message"]
    at = text.find(MIRROR_DRY_RUN_OK)
    if at < 0:
        return None
    result, _ = json.JSONDecoder().raw_decode(text[at + len(MIRROR_DRY_RUN_OK) :])
    return result if isinstance(result, dict) else None


def calendar_lines(summary: dict) -> list[str]:
    """The lines that the CLI prints for one run of the event mirror. A changed
    event shows its codes and the names of its changed fields, never a value:
    a field can hold personal data (I130)."""
    lines = [
        f"  Created: {summary['created']} new event(s)",
        f"  Updated: {summary['updated']} existing event(s)",
        f"  Deleted: {summary['deleted']} orphaned event(s)",
    ]
    if summary.get("new_codes"):
        lines.append("  New: " + ", ".join(summary["new_codes"]))
    if summary.get("deleted_codes"):
        lines.append("  Deleted: " + ", ".join(summary["deleted_codes"]))
    for c in summary.get("changed") or []:
        codes = (
            c["code_after"]
            if c.get("code_before") == c.get("code_after")
            else f"{c.get('code_before')} → {c.get('code_after')}"
        )
        lines.append(f"  Changed: {codes}: " + ", ".join(c.get("fields") or []))
    if summary.get("delete_skipped"):
        lines.append(
            "  Delete SKIPPED (results-bearing, needs investigation): "
            + ", ".join(str(x) for x in summary["delete_skipped"])
        )
    return lines


def _management_query(ref: str, access_token: str, sql: str) -> list[dict]:
    """Execute SQL via Supabase Management API."""
    resp = httpx.post(
        f"https://api.supabase.com/v1/projects/{ref}/database/query",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={"query": sql},
        timeout=30,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Management API error ({resp.status_code}): {resp.text}")
    return resp.json()


def _prod_code_to_id(
    prod_query_fn, table: str, id_col: str, codes: set[str | None]
) -> dict[str, int]:
    """Map txt_code → target id_* for the given table (codes are FK-resolved on PROD).

    Shared with promote_season.py — ids diverge between CERT and PROD (the
    one-time natural-key baseline left legacy ids misaligned), so every
    cross-env FK is resolved by code against the TARGET, never copied raw.
    """
    clean_codes: set[str] = {c for c in codes if c}
    if not clean_codes:
        return {}
    in_list = ", ".join("'" + c.replace("'", "''") + "'" for c in sorted(clean_codes))
    rows = prod_query_fn(
        f"SELECT txt_code, {id_col} AS id FROM {table} WHERE txt_code IN ({in_list})"
    )
    return {r["txt_code"]: int(r["id"]) for r in rows}


def _get_active_season(query_fn) -> dict | None:
    """Read active season row via the given query function."""
    rows = query_fn(
        "SELECT txt_code, dt_start::TEXT, dt_end::TEXT, id_season "
        "FROM tbl_season s WHERE s.bool_active"
    )
    return rows[0] if rows else None


def _details_set_sql() -> str:
    """When CERT last wrote an event's details (ADR-118): its latest audited
    change to any of them, else the row's creation. A plain subquery, not a
    function, so a scheduled run works before the migration reaches CERT;
    fn_mirror_events_to_prod reckons PROD's time the same way."""
    fields = ", ".join(f"'{f}'" for f in DETAIL_FIELDS)
    return (
        "COALESCE((SELECT max(a.ts_created) FROM tbl_audit_log a "
        "WHERE a.txt_table_name = 'tbl_event' AND a.id_row = e.id_event "
        "AND a.txt_action = 'UPDATE' AND EXISTS (SELECT 1 FROM unnest("
        f"ARRAY[{fields}]) AS f(name) WHERE (a.jsonb_old_values -> f.name) "
        "IS DISTINCT FROM (a.jsonb_new_values -> f.name))), "
        "e.ts_created)::TEXT AS ts_details_set"
    )


def _read_cert_promotable_events(query_fn, id_season: int) -> list[dict]:
    """Fetch ALL events in the active season from CERT — no code-prefix filter.

    Joins tbl_organizer to carry the REAL organizer as a code (never a raw
    id — ids diverge between CERT and PROD), and resolves id_prior_event to
    its code too, so the caller can FK-resolve both against PROD by code.
    """
    return query_fn(
        "SELECT e.txt_code, e.txt_name, e.enum_status::TEXT AS enum_status, "
        "e.dt_start::TEXT AS dt_start, e.dt_end::TEXT AS dt_end, "
        "COALESCE(e.txt_location,'') AS txt_location, "
        "COALESCE(e.txt_country,'') AS txt_country, "
        "COALESCE(e.txt_venue_address,'') AS txt_venue_address, "
        "e.url_event, e.url_event_2, e.url_event_3, e.url_event_4, e.url_event_5, "
        "e.url_invitation, e.url_registration, "
        "e.dt_registration_deadline::TEXT AS dt_registration_deadline, "
        "e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w, "
        "COALESCE(e.txt_entry_fee_currency,'') AS txt_entry_fee_currency, "
        "e.url_entry_list, e.txt_organizer_email, e.bool_use_spws_registration, "
        "(SELECT COALESCE(ARRAY_AGG(w::TEXT), ARRAY[]::TEXT[]) "
        "   FROM UNNEST(e.arr_weapons) w) AS weapons, "
        "e.id_evf_event, e.id_evf_calendar_event, e.txt_evf_slug, e.id_pzsz_event, "
        "o.txt_code AS organizer_code, "
        "(SELECT pe.txt_code FROM tbl_event pe WHERE pe.id_event = e.id_prior_event) AS prior_code, "
        f"{_details_set_sql()} "
        "FROM tbl_event e JOIN tbl_organizer o ON o.id_organizer = e.id_organizer "
        f"WHERE e.id_season = {id_season} "
        "ORDER BY e.dt_start"
    )


def _build_create_payload(
    evt: dict, id_season: int, id_organizer: int | None, id_prior_event: int | None
) -> dict:
    """Shape a CERT event row + PROD-resolved FKs into fn_mirror_events_to_prod's CREATE shape."""
    return {
        "txt_code": evt["txt_code"],
        "txt_name": evt.get("txt_name") or "",
        "id_season": id_season,
        "id_organizer": id_organizer,
        "dt_start": evt.get("dt_start") or "",
        "dt_end": evt.get("dt_end") or evt.get("dt_start") or "",
        "txt_location": evt.get("txt_location") or "",
        "txt_country": evt.get("txt_country") or "",
        "enum_status": evt.get("enum_status") or "PLANNED",
        "txt_venue_address": evt.get("txt_venue_address") or "",
        # No results link (url_event … url_event_5): it stays empty until an
        # administrator sets it in Admin; the calendar never carries one.
        "url_invitation": evt.get("url_invitation") or "",
        "url_registration": evt.get("url_registration") or "",
        "dt_registration_deadline": evt.get("dt_registration_deadline") or "",
        "num_entry_fee": "" if evt.get("num_entry_fee") is None else str(evt["num_entry_fee"]),
        "num_entry_fee_2w": ""
        if evt.get("num_entry_fee_2w") is None
        else str(evt["num_entry_fee_2w"]),
        "num_entry_fee_3w": ""
        if evt.get("num_entry_fee_3w") is None
        else str(evt["num_entry_fee_3w"]),
        "txt_entry_fee_currency": evt.get("txt_entry_fee_currency") or "",
        "url_entry_list": evt.get("url_entry_list") or "",
        "txt_organizer_email": evt.get("txt_organizer_email") or "",
        "bool_use_spws_registration": evt.get("bool_use_spws_registration"),
        "arr_weapons": evt.get("weapons") or [],
        "id_prior_event": id_prior_event,
        "id_evf_event": evt.get("id_evf_event"),
        "id_evf_calendar_event": evt.get("id_evf_calendar_event"),
        "txt_evf_slug": evt.get("txt_evf_slug") or "",
        "id_pzsz_event": evt.get("id_pzsz_event"),
    }


def _build_update_payload(
    prod_id_event: int,
    evt: dict,
    id_organizer: int | None,
    id_prior_event: int | None = None,
) -> dict:
    """Shape the UPDATE branch's payload: identity fields overwrite, URL fields
    fill-blank-only on the SQL side (see fn_mirror_events_to_prod), and no
    results link at all. Keys are
    always present (empty string when source is NULL/empty) so payload shape
    is stable regardless of which fields a given event actually has.
    """
    return {
        "id_event": prod_id_event,
        # txt_code is part of the UPDATE because a mid-season insertion renumbers
        # events: the row is identified by id_event here, and its code follows.
        "txt_code": evt.get("txt_code") or "",
        "txt_name": evt.get("txt_name") or "",
        "dt_start": evt.get("dt_start") or "",
        "dt_end": evt.get("dt_end") or evt.get("dt_start") or "",
        "txt_location": evt.get("txt_location") or "",
        "txt_country": evt.get("txt_country") or "",
        "id_organizer": id_organizer,
        "arr_weapons": evt.get("weapons") or [],
        "id_evf_event": evt.get("id_evf_event"),
        "id_evf_calendar_event": evt.get("id_evf_calendar_event"),
        "txt_evf_slug": evt.get("txt_evf_slug") or "",
        # The PZSz calendar identity (ADR-087), with id_evf_event's rule: CERT's
        # id wins when it has one, PROD keeps its own otherwise (plan §6, Q5 A).
        "id_pzsz_event": evt.get("id_pzsz_event"),
        # No results link (url_event … url_event_5): PROD's is set in Admin only.
        "url_invitation": evt.get("url_invitation") or "",
        "url_registration": evt.get("url_registration") or "",
        "dt_registration_deadline": evt.get("dt_registration_deadline") or "",
        "num_entry_fee": "" if evt.get("num_entry_fee") is None else str(evt["num_entry_fee"]),
        "num_entry_fee_2w": ""
        if evt.get("num_entry_fee_2w") is None
        else str(evt["num_entry_fee_2w"]),
        "num_entry_fee_3w": ""
        if evt.get("num_entry_fee_3w") is None
        else str(evt["num_entry_fee_3w"]),
        "txt_entry_fee_currency": evt.get("txt_entry_fee_currency") or "",
        # Frozen on PROD until now: present in the CREATE branch but absent from
        # the UPDATE, so an established row never received them again.
        "txt_venue_address": evt.get("txt_venue_address") or "",
        "id_prior_event": id_prior_event,
        # Never reached PROD at all before.
        "url_entry_list": evt.get("url_entry_list") or "",
        "txt_organizer_email": evt.get("txt_organizer_email") or "",
        "bool_use_spws_registration": evt.get("bool_use_spws_registration"),
        # Planning lifecycle only. The SQL applies this for CREATED->PLANNED,
        # CREATED->CANCELLED and PLANNED->CANCELLED and nothing else, so a
        # results-bearing PROD row can never be regressed from CERT.
        "enum_status": evt.get("enum_status") or "",
        # When CERT last wrote the details (ADR-118). PROD takes all of them
        # when this is later than its own; empty keeps the earlier rules.
        "ts_details_set": evt.get("ts_details_set") or "",
    }


def _read_full_events(query_fn, id_season: int, *, by_id: bool = False) -> dict[str, dict]:
    """Snapshot every event in a season as a comparable projection keyed by txt_code.

    Column-agnostic: ``to_jsonb(row)`` minus env-local noise (raw ids,
    timestamps), with ``id_organizer``/``id_prior_event`` resolved to codes — so
    the reconcile-report diff picks up ANY field, including columns a future
    migration adds, with no change here.

    ``by_id`` keys the snapshot by ``id_event`` instead, with the code in each
    row (I131): the snapshots of PROD before and after the mirror, so a rename
    is one changed event. CERT and PROD have different IDs, so a comparison of
    the two environments stays keyed by the code.
    """
    rows = query_fn(
        "SELECT e.id_event, e.txt_code, "
        "  to_jsonb(e) "
        "    - 'id_event' - 'id_season' - 'id_organizer' - 'id_prior_event' "
        "    - 'ts_created' - 'ts_updated' "
        "  || jsonb_build_object("
        "       'organizer_code', o.txt_code, "
        "       'prior_code', (SELECT pe.txt_code FROM tbl_event pe "
        "                        WHERE pe.id_event = e.id_prior_event)"
        "     ) AS j "
        "FROM tbl_event e JOIN tbl_organizer o ON o.id_organizer = e.id_organizer "
        f"WHERE e.id_season = {id_season}"
    )
    out: dict[str, dict] = {}
    for r in rows:
        j = r["j"]
        row = json.loads(j) if isinstance(j, str) else dict(j)
        if by_id:
            row.setdefault("txt_code", r["txt_code"])
            out[str(r["id_event"])] = row
        else:
            out[r["txt_code"]] = row
    return out


def promote_calendar(
    cert_query_fn=None,
    prod_query_fn=None,
    cert_ref: str | None = None,
    prod_ref: str | None = None,
    access_token: str | None = None,
    dry_run: bool = False,
    report_target: Target = "none",
    supabase_client=None,
    staging_dir=None,
    timestamp: str | None = None,
    trigger: str = "manual",
) -> dict:
    """Reconcile PROD's active-season event set to CERT's — the source of truth.

    Full Create/Update/Delete, keyed on txt_code, through the single RPC
    ``fn_mirror_events_to_prod``. Every event in the active season is in
    scope (no code-prefix filter): CERT-only events are created, events on
    both sides have their identity fields overwritten from CERT (URLs stay
    fill-blank-only), and PROD-only events are deleted — guarded server-side
    to a PLANNED event with zero results. Tournaments/results are never
    touched here (owned by ``promote_event``).

    Returns ``{"created": int, "updated": int, "deleted": int,
    "delete_skipped": [...], "new_codes": [...], "updated_codes": [...],
    "deleted_codes": [...]}``.
    """
    if cert_query_fn is None:
        assert cert_ref is not None and access_token is not None, (
            "promote_calendar: cert_ref and access_token are required when cert_query_fn is not supplied"
        )
        cert_query_fn = partial(_management_query, cert_ref, access_token)
    if prod_query_fn is None:
        assert prod_ref is not None and access_token is not None, (
            "promote_calendar: prod_ref and access_token are required when prod_query_fn is not supplied"
        )
        prod_query_fn = partial(_management_query, prod_ref, access_token)

    # Active season must exist on both sides AND be the SAME season. The
    # reconciler converges one season's event set — if CERT has already
    # rolled to a new season that PROD hasn't been bootstrapped onto yet
    # (via promote_season.py), comparing CERT's new-season events against
    # PROD's old-season events would misfile creates under the wrong
    # id_season and propose deleting PROD's entire outgoing season. Fail
    # loud instead of guessing which window applies.
    prod_season = _get_active_season(prod_query_fn)
    if not prod_season:
        raise RuntimeError("No active season on PROD — cannot promote calendar")
    cert_season = _get_active_season(cert_query_fn)
    if not cert_season:
        raise RuntimeError("No active season on CERT — cannot promote calendar")
    if cert_season["txt_code"] != prod_season["txt_code"]:
        raise RuntimeError(
            f"promote_calendar: active season mismatch — CERT is on "
            f"{cert_season['txt_code']!r}, PROD is on {prod_season['txt_code']!r}. "
            "Bootstrap the new season on PROD via promote_season.py first."
        )

    # Read the full promotable event set on both sides for the active season.
    cert_events = _read_cert_promotable_events(cert_query_fn, cert_season["id_season"])
    prod_existing = prod_query_fn(
        f"SELECT id_event, txt_code, id_evf_calendar_event, id_pzsz_event FROM tbl_event "
        f"WHERE id_season = {prod_season['id_season']}"
    )
    prod_by_code = {row["txt_code"]: row["id_event"] for row in prod_existing}
    # Durable calendar identity, not just the code. A mid-season EVF insertion
    # renumbers every later event, so the SAME event reaches PROD under a new
    # txt_code -- and keyed on code alone that reads as "delete the old, create
    # the new", whose create then collides with the row PROD still holds
    # (idx_tbl_event_evf_slug, observed live 2026-08-28 run 33191199882).
    # ADR-043: the durable identity carries across to PROD, so a code change on
    # a matched row is a rename, applied as an UPDATE.
    prod_by_calendar_id = {
        int(row["id_evf_calendar_event"]): row["id_event"]
        for row in prod_existing
        if row.get("id_evf_calendar_event") is not None
    }
    # Q22 A, part (b) (plan ftl-results-api-reader rev 11, 03.13; I107): the PZSz
    # ID is a durable identity too. idx_tbl_event_pzsz_season makes it unique in
    # a season. An ingest can give a PZSz event a new code (03.11), and keyed on
    # the code alone the mirror then created a second event on PROD.
    prod_by_pzsz_id = {
        int(row["id_pzsz_event"]): row["id_event"]
        for row in prod_existing
        if row.get("id_pzsz_event") is not None
    }
    cert_codes = {evt["txt_code"] for evt in cert_events}
    cert_calendar_ids = {
        int(evt["id_evf_calendar_event"])
        for evt in cert_events
        if evt.get("id_evf_calendar_event") is not None
    }
    cert_pzsz_ids = {
        int(evt["id_pzsz_event"]) for evt in cert_events if evt.get("id_pzsz_event") is not None
    }

    # Resolve organizer + prior-event codes to PROD ids in bulk (by code,
    # never a raw cross-env id — reuses the same helper promote_season.py
    # uses for the identical hazard).
    org_codes: set[str | None] = {evt.get("organizer_code") for evt in cert_events}
    prior_codes: set[str | None] = {evt.get("prior_code") for evt in cert_events}
    org_map = _prod_code_to_id(prod_query_fn, "tbl_organizer", "id_organizer", org_codes)
    prior_map = _prod_code_to_id(prod_query_fn, "tbl_event", "id_event", prior_codes)

    # Diff by txt_code.
    creates: list[dict] = []
    updates: list[dict] = []
    for evt in cert_events:
        code = evt["txt_code"]
        org_code: str | None = evt.get("organizer_code")
        prior_code: str | None = evt.get("prior_code")
        id_organizer = org_map.get(org_code) if org_code else None
        id_prior_event = prior_map.get(prior_code) if prior_code else None
        calendar_id = evt.get("id_evf_calendar_event")
        pzsz_id = evt.get("id_pzsz_event")
        # Identity FIRST, code only as the fallback for rows that have no
        # calendar identity (domestic PPW/MSW events). Code-first is actively
        # wrong mid-reflow: after a renumbering CERT's Dublin carries the code
        # PROD still has on Toronto, so matching on the code writes Dublin's
        # fields -- including its slug -- onto Toronto's row and trips
        # idx_tbl_event_evf_slug (live run 33192281240).
        prod_id = None
        if calendar_id is not None:
            prod_id = prod_by_calendar_id.get(int(calendar_id))
        if prod_id is None and pzsz_id is not None:
            prod_id = prod_by_pzsz_id.get(int(pzsz_id))  # Q22 A, part (b)
        if prod_id is None:
            prod_id = prod_by_code.get(code)
        if prod_id is not None:
            updates.append(_build_update_payload(prod_id, evt, id_organizer, id_prior_event))
        else:
            creates.append(
                _build_create_payload(evt, prod_season["id_season"], id_organizer, id_prior_event)
            )

    # A PROD row is orphaned only when neither its code NOR its durable calendar
    # identity (the EVF calendar ID or the PZSz ID) appears in CERT. Without the
    # identity arm, every renamed event would be proposed for deletion the moment
    # its code changed.
    matched_prod_ids = {
        prod_by_calendar_id[cid] for cid in cert_calendar_ids if cid in prod_by_calendar_id
    } | {prod_by_pzsz_id[pid] for pid in cert_pzsz_ids if pid in prod_by_pzsz_id}
    deletes: list[int] = [
        prod_id
        for code, prod_id in prod_by_code.items()
        if code not in cert_codes and prod_id not in matched_prod_ids
    ]

    summary = {
        "created": 0,
        "updated": 0,
        "deleted": 0,
        "delete_skipped": [],
        "new_codes": [e["txt_code"] for e in creates],
        "updated_codes": [u_evt["id_event"] for u_evt in updates],
        "deleted_codes": [code for code, pid in prod_by_code.items() if pid in deletes],
        "changed": [],
    }

    creates_json = json.dumps(creates).replace("'", "''")
    updates_json = json.dumps(updates).replace("'", "''")
    deletes_json = json.dumps(deletes).replace("'", "''")

    if dry_run:
        # I130: a real dry apply. The function does each write, raises its
        # result and rolls back, so the counts are the ones of a real run.
        try:
            prod_query_fn(
                "SELECT fn_mirror_events_to_prod("
                f"'{creates_json}'::JSONB, '{updates_json}'::JSONB, '{deletes_json}'::JSONB, TRUE"
                ") AS r"
            )
        except Exception as e:  # noqa: BLE001 — only MIRROR_DRY_RUN_OK is the dry run's end
            rpc = mirror_dry_run_result(str(e))
            if rpc is None:
                raise
        else:
            raise RuntimeError(
                "The dry run of the event mirror returned instead of raising "
                f"{MIRROR_DRY_RUN_OK.strip()}: PROD has not the function of I130, or it wrote."
            )
        summary["created"] = int(rpc.get("created", 0))
        summary["updated"] = int(rpc.get("updated", 0))
        summary["deleted"] = int(rpc.get("deleted", 0))
        summary["delete_skipped"] = rpc.get("delete_skipped", [])
        summary["changed"] = rpc.get("changed", [])
        return summary

    # Snapshot PROD BEFORE (full projections) for the run report — only when a
    # report is actually wanted, to avoid the extra read otherwise. Keyed by
    # id_event, so a rename is one changed event (I131).
    want_report = report_target != "none"
    prod_before = (
        _read_full_events(prod_query_fn, prod_season["id_season"], by_id=True)
        if want_report
        else {}
    )

    result = prod_query_fn(
        "SELECT fn_mirror_events_to_prod("
        f"'{creates_json}'::JSONB, '{updates_json}'::JSONB, '{deletes_json}'::JSONB"
        ") AS r"
    )
    rpc = (result[0].get("r") if result else {}) or {}
    if isinstance(rpc, str):
        rpc = json.loads(rpc)

    summary["created"] = int(rpc.get("created", 0))
    summary["updated"] = int(rpc.get("updated", 0))
    summary["deleted"] = int(rpc.get("deleted", 0))
    summary["delete_skipped"] = rpc.get("delete_skipped", [])
    summary["changed"] = rpc.get("changed", [])

    if want_report:
        # PROD after + CERT snapshots → applied changes (before→after) and
        # divergences-not-synced (CERT vs PROD-after). Column-agnostic diffs.
        # PROD's two snapshots compare by id_event (I131); CERT and PROD by code.
        prod_after_by_id = _read_full_events(prod_query_fn, prod_season["id_season"], by_id=True)
        prod_after = {r["txt_code"]: r for r in prod_after_by_id.values()}
        before_by_code = {r["txt_code"]: r for r in prod_before.values()}
        cert_full = _read_full_events(cert_query_fn, cert_season["id_season"])
        applied = compute_changes_by_id(prod_before, prod_after_by_id)
        divergences = compute_changes(prod_after, cert_full)
        deleted_evidence = {
            code: f"{before_by_code[code].get('enum_status', '?')}, 0 results"
            for code in applied["deleted"]
        }
        created_rows = {code: prod_after[code] for code in applied["created"]}
        ts = timestamp or datetime.datetime.now(datetime.UTC).strftime("%Y%m%d-%H%M%SZ")
        md = render_report(
            season=prod_season["txt_code"],
            timestamp=ts,
            cert_ref=cert_ref or "cert",
            prod_ref=prod_ref or "prod",
            trigger=trigger,
            season_guard_ok=True,
            applied=applied,
            deleted_evidence=deleted_evidence,
            divergences=divergences,
            rpc=rpc,
            prod_count=len(prod_after),
            cert_count=len(cert_full),
            created_rows=created_rows,
        )
        summary["report_path"] = md_writer.write_reconcile(
            season=prod_season["txt_code"],
            md_text=md,
            target=report_target,
            timestamp=ts,
            staging_dir=staging_dir,
            supabase_client=supabase_client,
        )

    return summary


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Promote CERT → PROD (ADR-026)")
    parser.add_argument(
        "--mode",
        choices=("event", "calendar"),
        default="event",
        help="event: replay the verified CERT run of one event on PROD (default, ADR-108). "
        "calendar: mirror the active season's whole event set CERT → PROD, every "
        "organizer (fn_mirror_events_to_prod, ADR-026 amendment).",
    )
    parser.add_argument(
        "--event",
        default=None,
        help="Exact event code (e.g. PPW1-2026-2027) — required when --mode event",
    )
    parser.add_argument("--dry-run", action="store_true", help="Read but don't write PROD")
    args = parser.parse_args(argv)

    if args.mode == "event" and not args.event:
        parser.error("--event is required when --mode=event")
    if args.mode == "calendar" and args.event:
        parser.error(
            "--event is not accepted when --mode=calendar (calendar mirrors "
            "every event of the active season)"
        )

    # -------------------------- Event mode: the replay (ADR-108 §6) -----------
    if args.mode == "event":
        from python.pipeline.promotion import replay

        sys.exit(replay.main(["--event", args.event, *(["--dry-run"] if args.dry_run else [])]))

    access_token = supabase_access_token()
    if not access_token:
        print("SUPABASE_ACCESS_TOKEN is required", file=sys.stderr)
        sys.exit(1)
    cert_ref = os.environ["SUPABASE_CERT_REF"]
    prod_ref = os.environ["SUPABASE_PROD_REF"]

    # Optional Telegram notification
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    def notify(msg: str) -> None:
        if bot_token and chat_id:
            from python.telegram import send_message

            _ = send_message(bot_token, chat_id, msg)

    # -------------------------- Calendar mode (reconciler) --------------------
    if args.mode == "calendar":
        print(
            f"Calendar reconcile CERT ({cert_ref}) → PROD ({prod_ref})"
            + (" [DRY RUN]" if args.dry_run else "")
        )
        # Build a CERT Supabase client for the run-report bucket upload (best
        # effort — the local repo report is always written; the bucket upload
        # is a bonus if supabase-py + the service-role key are available).
        sb_cert = None
        cert_key = os.environ.get("SUPABASE_CERT_SERVICE_ROLE_KEY")
        if cert_key and not args.dry_run:
            try:
                from python.pipeline.db_connector import make_supabase_client

                sb_cert = make_supabase_client(f"https://{cert_ref}.supabase.co", cert_key)
            except Exception:  # noqa: BLE001 — report is best-effort, never fails the promote
                sb_cert = None
        report_target: Target = "none" if args.dry_run else ("both" if sb_cert else "local")
        trigger = os.environ.get("GITHUB_EVENT_NAME", "manual")

        try:
            summary = promote_calendar(
                cert_ref=cert_ref,
                prod_ref=prod_ref,
                access_token=access_token,
                dry_run=args.dry_run,
                report_target=report_target,
                supabase_client=sb_cert,
                trigger=trigger,
            )
        except Exception as exc:
            notify(f"<b>Calendar reconcile → PROD FAILED</b>\n<pre>{str(exc)[:500]}</pre>")
            raise
        if summary.get("report_path"):
            print(f"  Report: {summary['report_path']}")
        for line in calendar_lines(summary):
            print(line)
        if not args.dry_run:
            notify(
                f"<b>Calendar reconcile → PROD</b>\n"
                f"Created: <b>{summary['created']}</b>  "
                f"Updated: <b>{summary['updated']}</b>  "
                f"Deleted: <b>{summary['deleted']}</b>"
                + (
                    f"\n⚠️ delete_skipped: {summary['delete_skipped']}"
                    if summary["delete_skipped"]
                    else ""
                )
            )
        return


if __name__ == "__main__":
    main()
