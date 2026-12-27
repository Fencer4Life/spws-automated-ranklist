"""
Supabase DB connector for the ingestion pipeline.

Thin wrapper around the Supabase client that exposes only
the operations needed by the orchestrator.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from supabase import Client


class DbConnector:
    """Wraps a Supabase client for pipeline database operations."""

    def __init__(self, supabase_client) -> None:
        self._sb = supabase_client

    def fetch_spws_starter_ids(self) -> set[int]:
        """The fencers with a PPW or MPW result in any season: the only ones an
        international result is stored for by identity (ADR-106 §1). One call,
        one array (``fn_spws_starter_ids``)."""
        resp = self._sb.rpc("fn_spws_starter_ids", {}).execute()
        return set(resp.data or [])

    def fetch_fencer_db(self) -> list[dict]:
        """Return all fencers with fields needed for fuzzy matching.

        ADR-064: enum_gender is selected so the matcher's asymmetric
        F-bracket filter can drop M-gender candidates from the candidate
        set when bracket_gender='F' (domestic events only).

        ADR-050 Stage 0: txt_nationality + bool_birth_year_estimated are also
        selected so s0_reconcile_roster can run its high-precision exact dedup
        (nationality belt-and-suspenders) and decide estimated vs confirmed
        reconciliation. Harmless extra columns for the matcher.

        ADR-106 FIE amendment: json_user_confirmed_aliases and
        json_revoked_aliases carry the aliases international admission
        accepts as identity at an FIE event.
        """
        resp = (
            self._sb.table("tbl_fencer")
            .select(
                "id_fencer, txt_surname, txt_first_name, int_birth_year, "
                "json_name_aliases, enum_gender, txt_nationality, "
                "bool_birth_year_estimated, json_user_confirmed_aliases, "
                "json_revoked_aliases"
            )
            .execute()
        )
        return resp.data

    def confirm_fencer_alias(self, id_fencer: int, alias: str) -> None:
        """Record ``alias`` as a user-confirmed alias of the fencer
        (``fn_confirm_fencer_alias``; idempotent, case-insensitive)."""
        self._sb.rpc(
            "fn_confirm_fencer_alias", {"p_id_fencer": id_fencer, "p_alias": alias}
        ).execute()

    def fetch_registration_birth_years(self, event_code: str) -> list[dict]:
        """Return this event's declared birth years, for s0_reconcile_roster.

        A registration is the one moment the association hears a birth year
        from the fencer directly, and until 2026-09-25 the ingestion pipeline
        never opened this table: a new entrant was created from a band midpoint
        while their declared year sat one row away. ADR-093 already treats the
        declaration as authoritative for tbl_fencer; this is the same rule
        applied where master data is actually written.

        Returns the raw rows — surname, first name and year, as declared, not
        canonicalised. The caller canonicalises with the same parse the scraped
        names go through, so both sides are compared on equal terms, and drops
        any name carrying more than one registration.

        Safe on an event with no registrations (an empty list), which is every
        historical event and every international one.
        """
        resp = (
            self._sb.table("tbl_registration")
            .select("txt_surname, txt_first_name, int_birth_year, tbl_event!inner(txt_code)")
            .eq("tbl_event.txt_code", event_code)
            .execute()
        )
        return resp.data or []

    def fetch_registrations_for_identity(self) -> list[dict]:
        """Every registration of every event, with its fencer link, for step 3
        of ADR-129 §1: a row printed POL that fits one registration gets that
        fencer, or a new fencer with the declared birth year. The caller folds
        and compares the names; this read gives the raw rows."""
        resp = (
            self._sb.table("tbl_registration")
            .select("txt_surname, txt_first_name, enum_gender, int_birth_year, id_fencer, txt_club")
            .execute()
        )
        return resp.data or []

    def fetch_deleted_fencers(self) -> list[dict]:
        """The fencers that the administrator deleted because an ingest made
        them by error, while the decision stands (ADR-129 release 2, C3, Q1 A):
        the ingest makes none of them again."""
        resp = (
            self._sb.table("tbl_fencer_deleted")
            .select("txt_surname, txt_first_name")
            .is_("ts_allowed", "null")
            .execute()
        )
        return resp.data or []

    def add_fencer_alias(self, id_fencer: int, alias: str) -> None:
        """Write one alias of a fencer (ADR-129 §1 step 4) with
        fn_update_fencer_aliases, which ignores an alias already there."""
        self._sb.rpc(
            "fn_update_fencer_aliases", {"p_id_fencer": id_fencer, "p_alias": alias}
        ).execute()

    def find_event_by_date(self, date: str) -> dict | None:
        """Find event in active season by date (ADR-025).

        Returns dict with id_event, txt_code, txt_name, enum_status or None.
        """
        resp = self._sb.rpc(
            "fn_find_event_by_date",
            {"p_date": date},
        ).execute()
        if resp.data:
            return resp.data[0]
        return None

    def events_sharing_a_link(self, event_code: str) -> list[dict]:
        """The other events that hold one of the result links of the event, with
        their weapons ({txt_code, arr_weapons}; fn_events_sharing_a_link, plan
        ftl-results-api-reader rev 8, 03.9, Q14 A)."""
        resp = self._sb.rpc("fn_events_sharing_a_link", {"p_code": event_code}).execute()
        return list(resp.data or [])

    def find_event_by_code(self, event_code: str) -> dict | None:
        """Find an event by txt_code (Phase 3 ADR-050 — review_cli lookup).

        Returns event metadata used by ingestion, or None.

        Phase 5: id_season is included so Stage 2 can resolve the correct
        season (not assume the active one).
        """
        resp = (
            self._sb.table("tbl_event")
            .select(
                "id_event, txt_code, txt_name, "
                "url_event, url_event_2, url_event_3, url_event_4, url_event_5, "
                "dt_start, dt_end, enum_status, id_season, "
                "id_organizer, txt_location, json_source_overrides, "
                "arr_weapons, "
                "dt_registration_deadline, bool_use_spws_registration, "
                "id_pzsz_event, tbl_organizer(txt_code)"
            )
            .eq("txt_code", event_code)
            .execute()
        )
        if resp.data:
            return resp.data[0]
        return None

    def store_pzsz_start_list(self, payload: dict) -> bool:
        """Store one start-list version (ADR-112 §1). The database appends it
        only when it differs from the newest version for the same event,
        weapon and gender; True when it did."""
        resp = self._sb.rpc("fn_pzsz_start_list_store", {"p_list": payload}).execute()
        return bool((resp.data or {}).get("stored"))

    def record_listing_sighting(self, event_code: str, listing_key: str, sha256: str) -> str:
        """Record that the ingest saw this content of a bracket now, for an
        engine without a finished signal; returns when it was first seen
        (ADR-119 §1, D2 B)."""
        resp = self._sb.rpc(
            "fn_listing_sighting_record",
            {"p_event_code": event_code, "p_listing_key": listing_key, "p_sha256": sha256},
        ).execute()
        return str(resp.data)

    def resume_results_sync(self, event_code: str) -> bool:
        """Lift the results sync's pause of the event, as a finished run does
        (ADR-119 §4, D8); true when it was paused."""
        resp = self._sb.rpc("fn_results_sync_resume", {"p_event_code": event_code}).execute()
        return bool(resp.data)

    def fetch_pzsz_start_lists(self, id_pzsz_event: int) -> list[dict]:
        """Every stored start-list version of a PZSz event; the ingest keeps
        the newest per weapon and gender (ADR-112 §3)."""
        resp = (
            self._sb.table("tbl_pzsz_start_list")
            .select("*")
            .eq("id_pzsz_event", int(id_pzsz_event))
            .execute()
        )
        return resp.data or []

    def set_event_url_event(self, id_event: int, url_event: str) -> None:
        """Persist an admin-supplied event URL to tbl_event.url_event (N15 — the
        url_event input of ingest-event.yml, given by hand; the Telegram `ingest`
        command never sends a URL).
        Admin-managed write; url_event stays operator-entered, never auto-scraped."""
        (
            self._sb.table("tbl_event")
            .update({"url_event": url_event})
            .eq("id_event", id_event)
            .execute()
        )

    def fetch_event_for_source_check(self, event_code: str) -> dict | None:
        """The event row the URL-identity check compares a source with, by exact
        code (python/pipeline/source_identity.py)."""
        resp = (
            self._sb.table("tbl_event")
            .select(
                "id_event, txt_code, txt_name, txt_location, txt_country, dt_start, dt_end, "
                "arr_weapons, "
                "url_event, url_event_2, url_event_3, url_event_4, url_event_5"
            )
            .eq("txt_code", event_code)
            .execute()
        )
        return resp.data[0] if resp.data else None

    def set_event_source_urls(self, id_event: int, urls: list[str]) -> None:
        """Replace all five result slots (FR-98) with `urls`, already checked
        against the event by python/tools/set_event_source_urls.py."""
        slots = ("url_event", "url_event_2", "url_event_3", "url_event_4", "url_event_5")
        padded = list(urls) + [None] * (len(slots) - len(urls))
        (
            self._sb.table("tbl_event")
            .update(dict(zip(slots, padded, strict=True)))
            .eq("id_event", id_event)
            .execute()
        )

    def set_event_source_url(self, id_event: int, slot: str, url: str) -> None:
        """Write one result slot (`url_event` … `url_event_5`); promote's
        reference apply fills a blank PROD slot this way (ADR-113)."""
        from python.pipeline.international_sources import SLOTS

        if slot not in SLOTS:
            raise ValueError(f"{slot!r} is not a result slot")
        self._sb.table("tbl_event").update({slot: url}).eq("id_event", id_event).execute()

    def set_event_weapons(
        self, id_event: int, old_code: str, new_code: str, weapons: list[str]
    ) -> dict:
        """Write the weapons and the code of an event together, and rebuild the
        codes of its tournaments (fn_set_event_weapons; plan
        ftl-results-api-reader rev 9, 03.11, Q18 B)."""
        resp = self._sb.rpc(
            "fn_set_event_weapons",
            {
                "p_id_event": id_event,
                "p_old_code": old_code,
                "p_new_code": new_code,
                "p_weapons": list(weapons),
            },
        ).execute()
        return dict(resp.data or {})

    def set_event_ingest_sources(self, id_event: int, sources: list) -> None:
        """Persist the from-URL ingest's discovered rounds + status for the event
        accordion (N13.4). Display-only JSONB; never enters scored tables."""
        (
            self._sb.table("tbl_event")
            .update({"json_ingest_sources": sources})
            .eq("id_event", id_event)
            .execute()
        )

    def replace_event_participants(self, id_event: int, rows: list[dict]) -> int:
        """FR-196: replace the participation list of the event; returns the count."""
        resp = self._sb.rpc(
            "fn_replace_event_participants", {"p_id_event": id_event, "p_rows": rows}
        ).execute()
        return int(resp.data or 0)

    def fetch_registration_on_prod(self, id_event: int) -> bool | None:
        """FR-196 (D2 A): the registration switch of PROD that the refresh read
        for this event, or None where no refresh kept one (PROD, LOCAL)."""
        resp = (
            self._sb.table("tbl_event_registration_on_prod")
            .select("bool_on_prod")
            .eq("id_event", id_event)
            .execute()
        )
        data = resp.data or []
        return bool(data[0]["bool_on_prod"]) if data else None

    def link_event_registrations(self, id_event: int) -> int:
        """FR-198: write the fencer into each open entry of the event that has
        one starter with the same name, gender and birth year. Returns the
        count of linked entries (fn_link_event_registrations)."""
        resp = self._sb.rpc("fn_link_event_registrations", {"p_id_event": id_event}).execute()
        return int(resp.data or 0)

    def set_event_status(self, id_event: int, status: str) -> None:
        """The lifecycle rule's status (ADR-108 §7). The transition validator
        on tbl_event checks the pair; `lifecycle.steps` never asks for one it refuses."""
        (
            self._sb.table("tbl_event")
            .update({"enum_status": status})
            .eq("id_event", id_event)
            .execute()
        )

    def open_ingest_run(self, params: dict) -> int:
        """Open a tbl_ingest_run row before the run writes (ADR-108 §4). The
        database records the input fingerprint and the roster; returns the id."""
        return int(self._sb.rpc("fn_ingest_run_open", params).execute().data)

    def set_ingest_run_linked(self, run_id: int, linked: int) -> None:
        """FR-198 (D1 A): the count of entries that the apply of the run linked."""
        self._sb.rpc("fn_ingest_run_set_linked", {"p_id": run_id, "p_linked": linked}).execute()

    def finish_ingest_run(self, run_id: int, listings: dict) -> dict:
        """Close the run FINISHED with its listings; returns the master-data
        changes the database computed since it opened."""
        return (
            self._sb.rpc("fn_ingest_run_finish", {"p_id": run_id, "p_listings": listings})
            .execute()
            .data
        )

    def fail_ingest_run(self, run_id: int, error: str, listings: dict) -> dict:
        """Close the run FAILED with its error, its listings so far and what it changed."""
        return (
            self._sb.rpc(
                "fn_ingest_run_fail", {"p_id": run_id, "p_error": error, "p_listings": listings}
            )
            .execute()
            .data
        )

    def last_finished_run(self, event_code: str, environment: str) -> dict | None:
        """The latest FINISHED run of the event in this database, with its
        listings, or None. A run that reads no local file of its last run stops
        (I121, plan budapest-listings-from-screenshots rev 2). A run that gave the
        event a new code moved each run record of the event to it (Q22 A)."""
        resp = (
            self._sb.table("tbl_ingest_run")
            .select("id_ingest_run, jsonb_listings")
            .eq("txt_event_code", event_code)
            .eq("txt_environment", environment)
            .eq("txt_status", "FINISHED")
            .order("id_ingest_run", desc=True)
            .limit(1)
            .execute()
        )
        return resp.data[0] if resp.data else None

    def ingest_run_input_parts(self, run_id: int) -> dict:
        """The input fingerprint's parts the run opened with; the recorded
        ingest's apply checks that its database still holds them (ADR-119 §3)."""
        resp = (
            self._sb.table("tbl_ingest_run")
            .select("jsonb_input_parts")
            .eq("id_ingest_run", run_id)
            .execute()
        )
        if not resp.data:
            raise ValueError(f"run {run_id} is not in tbl_ingest_run")
        return resp.data[0]["jsonb_input_parts"] or {}

    def event_result_state(self, event_code: str) -> dict:
        """What the event holds now: its result fingerprint and whether any
        result exists. The recorded ingest's prior (ADR-119 §3, B3)."""
        fingerprint = self._sb.rpc(
            "fn_event_result_fingerprint", {"p_event_code": event_code}
        ).execute()
        event = self.find_event_by_code(event_code)
        if event is None:
            raise ValueError(f"Event {event_code!r} not found in tbl_event.")
        tids = [t["id_tournament"] for t in self.fetch_event_tournaments(event["id_event"])]
        held = (
            self._sb.table("tbl_result")
            .select("id_result")
            .in_("id_tournament", tids)
            .limit(1)
            .execute()
            .data
            if tids
            else []
        )
        return {"fingerprint": str(fingerprint.data), "has_results": bool(held)}

    def reserve_fencer_id(self) -> int:
        """The next fencer id, for a fencer the recorded ingest's plan creates;
        its apply inserts with it (ADR-119 §3, B6). Inserts nothing."""
        return int(self._sb.rpc("fn_reserve_fencer_id", {}).execute().data)

    def find_event_by_id(self, id_event: int) -> dict | None:
        """Look up an event by id_event (ADR-072 — RECOMPUTE_DOMESTIC resolves the
        enqueued event to derive its season_end_year). Returns
        {id_event, txt_code, dt_start, dt_end, id_season, enum_status} or None.
        """
        resp = (
            self._sb.table("tbl_event")
            .select("id_event, txt_code, dt_start, dt_end, id_season, enum_status")
            .eq("id_event", id_event)
            .execute()
        )
        return resp.data[0] if resp.data else None

    def find_season_by_id(self, id_season: int) -> dict | None:
        """Look up a season row by id_season (Phase 5 — Stage 2 uses
        this to derive season_end_year for the resolved event).

        Returns {id_season, txt_code, dt_start, dt_end} or None.
        """
        resp = (
            self._sb.table("tbl_season")
            .select("id_season, txt_code, dt_start, dt_end")
            .eq("id_season", id_season)
            .execute()
        )
        if resp.data:
            return resp.data[0]
        return None

    def fetch_genders_batch(self, id_fencers: list[int]) -> dict[int, str | None]:
        """Phase 5 — batch fetch enum_gender for matched fencers.

        Used by `s7_pool_round_check` to detect pool rounds via gender
        distribution structural signal. Returns {id_fencer: 'M'|'F'|None}.
        """
        if not id_fencers:
            return {}
        resp = (
            self._sb.table("tbl_fencer")
            .select("id_fencer,enum_gender")
            .in_("id_fencer", id_fencers)
            .execute()
        )
        return {row["id_fencer"]: row.get("enum_gender") for row in (resp.data or [])}

    def fetch_fencer_basics_batch(self, id_fencers: list[int]) -> dict[int, dict]:
        """Phase 5 — batch fetch surname / first_name / aliases / birth-year
        flags for matched fencers. Used by the runner to build the per-event
        fencer-matching summary (alias usage, BY-estimated tracking).

        Returns {id_fencer: {txt_surname, txt_first_name, json_name_aliases,
        json_user_confirmed_aliases, int_birth_year, bool_birth_year_estimated}}.
        """
        if not id_fencers:
            return {}
        resp = (
            self._sb.table("tbl_fencer")
            .select(
                "id_fencer,txt_surname,txt_first_name,"
                "json_name_aliases,json_user_confirmed_aliases,"
                "int_birth_year,bool_birth_year_estimated"
            )
            .in_("id_fencer", id_fencers)
            .execute()
        )
        return {row["id_fencer"]: row for row in (resp.data or [])}

    def fetch_birth_years_batch(self, id_fencers: list[int]) -> dict[int, int | None]:
        """ADR-056 (Phase 5) — batch fetch int_birth_year for matched fencers.

        Returns dict {id_fencer: int_birth_year}. Fencers whose row was not
        found are absent from the dict; fencers whose int_birth_year is NULL
        appear with value None. Empty input → empty dict (no DB call).
        """
        if not id_fencers:
            return {}
        resp = (
            self._sb.table("tbl_fencer")
            .select("id_fencer,int_birth_year")
            .in_("id_fencer", id_fencers)
            .execute()
        )
        return {row["id_fencer"]: row.get("int_birth_year") for row in (resp.data or [])}

    def fetch_event_results(self, id_event: int) -> list[dict]:
        """ADR-072 — load an event's committed, FK-linked results across ALL its
        V-cat tournaments, each with the fencer's GOVERNED birth year, for
        RECOMPUTE_DOMESTIC (no source fetch, no re-match).

        Returns [{id_fencer, place, enum_age_category, int_birth_year, weapon,
        gender, date, id_tournament, participant_count, url_results,
        joined_order, scraped_name, confidence, match_method}]. Empty if
        the event has no committed tournaments yet.
        Reuses `fetch_birth_years_batch` so the BY is always the governed value.
        weapon/gender/date carry the source tournament's
        enum_weapon/enum_gender/dt_tournament so Commit can re-partition by
        (weapon, gender, governed-V-cat) on recompute (Step C). The stored N,
        listing URL and category order let the joined-bracket module keep a
        joined bracket whole across a recompute (ADR-103 §4, ADR-104 §3).
        The scraped name, confidence and match method are written back verbatim:
        a recompute never changes who a row is or how it was matched.
        """
        tr = (
            self._sb.table("tbl_tournament")
            .select(
                "id_tournament,txt_code,enum_weapon,enum_gender,enum_age_category,dt_tournament,"
                "int_participant_count,url_results,txt_joined_order"
            )
            .eq("id_event", id_event)
            .execute()
        )
        tmeta = {r["id_tournament"]: r for r in (tr.data or [])}
        if not tmeta:
            return []
        # NOTE: the V-cat (enum_age_category) lives on tbl_tournament, NOT
        # tbl_result — joining it off the parent tournament is what the original
        # (never-live-run) query got wrong.
        rr = (
            self._sb.table("tbl_result")
            .select(
                "id_fencer,int_place,id_tournament,"
                "txt_scraped_name,num_match_confidence,enum_match_method,txt_entered_for"
            )
            .in_("id_tournament", list(tmeta))
            .execute()
        )
        rows = rr.data or []
        ids = [r["id_fencer"] for r in rows if r.get("id_fencer") is not None]
        by_map = self.fetch_birth_years_batch(ids)
        return [
            {
                "id_fencer": r.get("id_fencer"),
                "place": r.get("int_place"),
                "enum_age_category": tmeta[r["id_tournament"]].get("enum_age_category"),
                "int_birth_year": by_map.get(r.get("id_fencer")),
                "weapon": tmeta[r["id_tournament"]].get("enum_weapon"),
                "gender": tmeta[r["id_tournament"]].get("enum_gender"),
                "date": tmeta[r["id_tournament"]].get("dt_tournament"),
                "id_tournament": r.get("id_tournament"),
                "tournament_code": tmeta[r["id_tournament"]].get("txt_code"),
                "participant_count": tmeta[r["id_tournament"]].get("int_participant_count"),
                "url_results": tmeta[r["id_tournament"]].get("url_results"),
                "joined_order": tmeta[r["id_tournament"]].get("txt_joined_order"),
                "scraped_name": r.get("txt_scraped_name"),
                "confidence": r.get("num_match_confidence"),
                "match_method": r.get("enum_match_method"),
                "entered_for": r.get("txt_entered_for"),
            }
            for r in rows
        ]

    def fetch_event_tournaments(self, id_event: int) -> list[dict]:
        """Return an event's committed tournaments (id + weapon/gender/V-cat/type).

        ADR-072 (Step C) — RECOMPUTE_DOMESTIC uses this to detect brackets that
        a birth-year relocation has *emptied*: a tournament present here but not
        rewritten by the re-partition must be cleared (`clear_tournament_results`).
        `enum_type` is also read here so recompute can recover a tournament type
        for events whose code predates the derivable PPW{N}/MPW/PEW{N}/etc.
        prefix convention (ADR-046) — `tbl_event` itself has no `enum_type`
        column, so an existing tournament row is the only source of truth left.
        """
        resp = (
            self._sb.table("tbl_tournament")
            .select("id_tournament,txt_code,enum_weapon,enum_gender,enum_age_category,enum_type")
            .eq("id_event", id_event)
            .execute()
        )
        return list(resp.data or [])

    def clear_tournament_results(self, tournament_id: int) -> None:
        """Empty a tournament that a recompute relocation left with no fencers:
        delete its results (+ legacy match_candidate rows) and zero its count.
        Idempotent — a bracket with no results ranks nothing (ADR-072 drop)."""
        rids = [
            r["id_result"]
            for r in self._sb.table("tbl_result")
            .select("id_result")
            .eq("id_tournament", tournament_id)
            .execute()
            .data
            or []
        ]
        if rids:
            self._sb.table("tbl_match_candidate").delete().in_("id_result", rids).execute()
        self._sb.table("tbl_result").delete().eq("id_tournament", tournament_id).execute()
        self._sb.table("tbl_tournament").update({"int_participant_count": 0}).eq(
            "id_tournament", tournament_id
        ).execute()

    # -- CDC recompute queue + dedup (ADR-071 / ADR-072) --------------------

    def merge_fencers(self, survivor_id: int, duplicate_id: int) -> None:
        """ADR-071 — merge a duplicate into the survivor (re-point results + fold
        aliases + enqueue both sides). Thin wrapper over fn_merge_fencers."""
        self._sb.rpc(
            "fn_merge_fencers", {"p_survivor": survivor_id, "p_duplicate": duplicate_id}
        ).execute()

    def enqueue_affected_events(self, id_fencer: int) -> int:
        """Enqueue every event a fencer participated in (fn_enqueue_affected_events)."""
        resp = self._sb.rpc("fn_enqueue_affected_events", {"p_id_fencer": id_fencer}).execute()
        return resp.data if isinstance(resp.data, int) else 0

    def claim_identity_override_alerts(self) -> list[dict]:
        """Claim the confirmed-birth-year overrides still owed an operator alert.

        The RPC stamps ts_notified in the same statement that selects the rows
        (FOR UPDATE SKIP LOCKED), so overlapping drains cannot both report the
        same change and a crash after sending cannot replay it.
        """
        resp = self._sb.rpc("fn_claim_identity_override_alerts", {}).execute()
        return list(resp.data or [])

    def recompute_watermark(self):
        """Return ts_last_master_change (the debounce watermark), or None."""
        resp = (
            self._sb.table("tbl_recompute_watermark")
            .select("ts_last_master_change")
            .limit(1)
            .execute()
        )
        rows = resp.data or []
        return rows[0]["ts_last_master_change"] if rows else None

    def claim_recompute_batch(self) -> list[int]:
        """Claim recompute events (-> CLAIMED) and return their distinct id_events.

        Claims every row that is not yet DONE — both PENDING (newly enqueued) and
        CLAIMED. A row can only still be CLAIMED at the *start* of a drain if a
        previous worker died mid-run: drains are serialised (CERT's in the
        `cert-write` lane, PROD's in `prod-write`, one job at a time, and the worker
        debounces 120s), so no live worker owns a CLAIMED
        row when a new drain begins. Reclaiming it is therefore deterministic crash
        recovery — no time-based heuristic.

        Both states are flipped to CLAIMED in one step (never back to PENDING), so a
        freshly-enqueued PENDING row coexisting with an orphaned CLAIMED row for the
        same event can't violate the one-PENDING-per-event partial unique index.
        Recompute is idempotent, so the queue converges to DONE.
        """
        not_done = ["PENDING", "CLAIMED"]
        rows = (
            self._sb.table("tbl_recompute_queue")
            .select("id_event")
            .in_("enum_status", not_done)
            .execute()
        )
        ids = sorted({r["id_event"] for r in (rows.data or [])})
        if ids:
            self._sb.table("tbl_recompute_queue").update(
                {"enum_status": "CLAIMED", "ts_claimed": "now()"}
            ).in_("enum_status", not_done).in_("id_event", ids).execute()
        return ids

    def mark_recompute_done(self, id_events: list[int]) -> None:
        """Flip claimed rows for these events to DONE."""
        if not id_events:
            return
        self._sb.table("tbl_recompute_queue").update({"enum_status": "DONE"}).eq(
            "enum_status", "CLAIMED"
        ).in_("id_event", id_events).execute()

    def find_seasons_containing_dates(self, event_dt_start: str, event_dt_end: str) -> list[dict]:
        """Return every season whose date range contains BOTH event dates.

        Phase 5: Stage 2 uses this to resolve which season the event truly
        belongs to (not to be confused with the FK on tbl_event.id_season,
        which historical seed data has wrong for some events). Exactly-one
        match is required; zero or many is a showstopper handled by the
        caller.

        A season `s` "contains" the event iff
            s.dt_start <= event_dt_start AND s.dt_end >= event_dt_end.
        """
        resp = (
            self._sb.table("tbl_season")
            .select("id_season, txt_code, dt_start, dt_end")
            .lte("dt_start", event_dt_start)
            .gte("dt_end", event_dt_end)
            .order("dt_start")
            .execute()
        )
        return list(resp.data or [])

    def fetch_cert_rows_for_event(self, event_code: str) -> list[dict]:
        """Fetch cert_ref result rows for an event (Phase 4 — 3-way diff CERT column).

        Calls fn_cert_ref_rows_for_event RPC, which joins cert_ref.tbl_event
        + tbl_tournament + tbl_result + tbl_fencer. Returns list of dicts
        with at minimum: {place, fencer_name, id_fencer, num_final_score,
        enum_age_category, txt_first_name, txt_surname, txt_nationality,
        int_birth_year}. Three_way_diff joins by `place`.
        Empty list if cert_ref schema is unpopulated for the event_code.
        """
        try:
            resp = self._sb.rpc(
                "fn_cert_ref_rows_for_event",
                {"p_event_code": event_code},
            ).execute()
        except Exception:
            return []
        rows = resp.data or []
        # Normalize: build a `place` key (three_way_diff joins by it)
        for r in rows:
            r["place"] = r.get("int_place")
        return rows

    def fetch_cert_tournament_for_event(self, event_code: str) -> dict | None:
        """Fetch the first cert_ref tournament for an event (Phase 4 — cert_ref parser input).

        Returns dict matching tbl_tournament columns, or None if absent.
        """
        try:
            resp = self._sb.rpc(
                "fn_cert_ref_tournament_for_event",
                {"p_event_code": event_code},
            ).execute()
        except Exception:
            return None
        return resp.data[0] if resp.data else None

    def call_age_categories_batch(
        self,
        birth_years: list[int],
        season_end_year: int,
    ) -> dict[int, str | None]:
        """Batch-resolve V-cat for a list of birth years (ADR-050 R001 / Stage 4).

        ONE RPC call per pool (not per fencer). The Postgres function
        fn_age_categories_batch (Phase 0) returns rows of (birth_year, age_category).

        Returns:
          {birth_year: V-cat-string}. V-cat is None for under-30 birth years.
        """
        resp = self._sb.rpc(
            "fn_age_categories_batch",
            {"p_birth_years": birth_years, "p_season_end_year": season_end_year},
        ).execute()
        return {row["birth_year"]: row["age_category"] for row in resp.data}

    def find_or_create_tournament(
        self,
        event_id: int,
        weapon: str,
        gender: str,
        category: str,
        date: str,
        tournament_type: str,
        url_results: str | None = None,
    ) -> int:
        """Find or create tournament under event (ADR-025).

        `url_results` (N14, ADR-073): when supplied (a web source's results page,
        gated in the Commit plugin) it is persisted/overwritten on the tournament;
        NULL preserves the existing value (admin/non-web URLs never wiped).

        Returns id_tournament.
        """
        resp = self._sb.rpc(
            "fn_find_or_create_tournament",
            {
                "p_event_id": event_id,
                "p_weapon": weapon,
                "p_gender": gender,
                "p_age_category": category,
                "p_date": date,
                "p_type": tournament_type,
                "p_url_results": url_results,
            },
        ).execute()
        return resp.data

    def find_tournament(self, weapon: str, gender: str, category: str, date: str) -> dict | None:
        """Legacy: look up tournament by weapon+gender+category+date globally.

        Kept for backwards compatibility. Prefer find_event_by_date +
        find_or_create_tournament for new code.
        """
        resp = (
            self._sb.table("tbl_tournament")
            .select("id_tournament, txt_code, enum_type")
            .eq("enum_weapon", weapon)
            .eq("enum_gender", gender)
            .eq("enum_age_category", category)
            .eq("dt_tournament", date)
            .execute()
        )
        if resp.data:
            return resp.data[0]
        return None

    def has_existing_results(self, tournament_id: int) -> bool:
        """Check if a tournament already has results in tbl_result."""
        resp = (
            self._sb.table("tbl_result")
            .select("id_result")
            .eq("id_tournament", tournament_id)
            .limit(1)
            .execute()
        )
        return len(resp.data) > 0

    def ingest_results(
        self,
        tournament_id: int,
        results_json: list[dict],
        participant_count: int | None = None,
        joined_order: str | None = None,
    ) -> dict:
        """Call fn_ingest_tournament_results RPC (ADR-022).

        Args:
            participant_count: Optional total tournament size. When provided,
                overrides auto-count from results array. Critical for international
                tournaments where only POL fencers are imported.
            joined_order: The listing's category order, one digit per place
                (ADR-104 §3). Sent only under the joined module; the joined
                engine scores the whole bracket from it.
        """
        params = {"p_tournament_id": tournament_id, "p_results": results_json}
        if participant_count is not None:
            params["p_participant_count"] = participant_count
        if joined_order is not None:
            params["p_joined_order"] = joined_order
        resp = self._sb.rpc("fn_ingest_tournament_results", params).execute()
        return resp.data

    def set_tournament_participant_count(self, tournament_id: int, count: int) -> None:
        """Set int_participant_count directly, independent of any result write.

        Design step 6 (PZSz senior ingestion, ADR-100): a SENIOR bracket's full
        source field size is known at parse time and must be recorded even when
        zero rows are initially auto-matched (everyone queued for review) --
        fn_ingest_tournament_results refuses an empty results array, so its own
        p_participant_count override cannot be relied on alone.
        """
        self._sb.table("tbl_tournament").update({"int_participant_count": count}).eq(
            "id_tournament", tournament_id
        ).execute()

    def get_type_engine(self, id_season: int | None, tourn_type: str | None) -> str:
        """The scoring engine assigned to a tournament type in a season
        (ADR-103 §2) — the type row's engine, or the season's. Resolved by
        `fn_get_type_engine`, which raises when the type is unconfigured or
        nothing is assigned; the error propagates, so ingestion stops rather
        than guess a joined-bracket module.
        """
        resp = self._sb.rpc(
            "fn_get_type_engine", {"p_id_season": id_season, "p_type": tourn_type}
        ).execute()
        return resp.data

    def fetch_event_joined_orders(self, id_event: int) -> list[dict]:
        """The stored category order of every category tournament of an event
        that has one (ADR-104 §7): [{weapon, gender, order}]. Siblings of one
        listing repeat the same order."""
        resp = (
            self._sb.table("tbl_tournament")
            .select("enum_weapon,enum_gender,txt_joined_order")
            .eq("id_event", id_event)
            .not_.is_("txt_joined_order", "null")
            .execute()
        )
        return [
            {"weapon": r["enum_weapon"], "gender": r["enum_gender"], "order": r["txt_joined_order"]}
            for r in resp.data or []
        ]

    def fetch_joining_check(self, id_event: int, weapon: str, gender: str) -> bool | None:
        """The last stored § 2 verdict for one listing, or None before the
        first check (ADR-104 §7)."""
        resp = (
            self._sb.table("tbl_joining_check")
            .select("bool_match")
            .eq("id_event", id_event)
            .eq("enum_weapon", weapon)
            .eq("enum_gender", gender)
            .execute()
        )
        rows = resp.data or []
        return rows[0]["bool_match"] if rows else None

    def upsert_joining_check(
        self, id_event: int, weapon: str, gender: str, fenced: str, rule: str, match: bool
    ) -> None:
        """Store the § 2 verdict for one listing, replacing the previous one
        (ADR-104 §7)."""
        self._sb.table("tbl_joining_check").upsert(
            {
                "id_event": id_event,
                "enum_weapon": weapon,
                "enum_gender": gender,
                "txt_fenced": fenced,
                "txt_rule": rule,
                "bool_match": match,
            },
            on_conflict="id_event,enum_weapon,enum_gender",
        ).execute()

    def queue_pzsz_match_review(
        self,
        id_tournament: int,
        scraped_name: str,
        place: int,
        id_candidate_fencer: int | None,
        confidence: float | None,
    ) -> int:
        """Queue one uncertain PZSz senior match for Admin review (ADR-100).

        No tbl_result row is written -- fn_queue_pzsz_match_review holds the
        candidate for a human decision (fn_approve_pzsz_match_review /
        fn_reject_pzsz_match_review).
        """
        resp = self._sb.rpc(
            "fn_queue_pzsz_match_review",
            {
                "p_id_tournament": id_tournament,
                "p_txt_scraped_name": scraped_name,
                "p_int_place": place,
                "p_id_candidate_fencer": id_candidate_fencer,
                "p_num_confidence": confidence,
            },
        ).execute()
        return resp.data

    def insert_fencer(self, fencer_dict: dict) -> int:
        """Insert a new fencer and return the id_fencer."""
        resp = self._sb.table("tbl_fencer").insert(fencer_dict).execute()
        return resp.data[0]["id_fencer"]

    def update_fencer_birth_year(
        self, fencer_id: int, birth_year: int, estimated: bool = False
    ) -> None:
        """Reconcile a fencer's birth year (ADR-050 Stage 0).

        Thin wrapper over the existing fn_update_fencer_birth_year RPC
        (migration 20260412000004) so the audit trigger preserves the prior
        value. Used by s0_reconcile_roster to correct a stored BY that
        conflicts with the V-cat of a bracket the fencer competed in.
        """
        self._sb.rpc(
            "fn_update_fencer_birth_year",
            {
                "p_fencer_id": fencer_id,
                "p_birth_year": birth_year,
                "p_estimated": estimated,
            },
        ).execute()

    # -----------------------------------------------------------------------
    # Phase 4 (ADR-046, ADR-053) — post-commit hooks + parity gate
    # -----------------------------------------------------------------------

    def pew_recompute_event_code(self, id_event: int) -> int:
        """Stage 8b cascade-rename. Returns count of tbl_event/tbl_tournament rows renamed.

        Idempotent. No-op for non-PEW events. Calls fn_pew_recompute_event_code.
        """
        resp = self._sb.rpc("fn_pew_recompute_event_code", {"p_id_event": id_event}).execute()
        # RPC returns INT scalar
        return int(resp.data) if resp.data is not None else 0

    def event_results_for_parity(self, id_event: int) -> list[dict]:
        """Return POL fencer rows shaped for the parity gate's `local_results`."""
        resp = self._sb.rpc("fn_event_results_for_parity", {"p_id_event": id_event}).execute()
        return resp.data or []

    def promote_evf_published(self, id_event: int, evf_scores: list[dict]) -> dict:
        """Atomic: overwrite num_final_score per fencer + flip status + audit."""
        resp = self._sb.rpc(
            "fn_promote_evf_published",
            {"p_id_event": id_event, "p_evf_scores": evf_scores},
        ).execute()
        return resp.data or {}

    def annotate_parity_fail(self, id_event: int, notes: str) -> dict:
        resp = self._sb.rpc(
            "fn_annotate_parity_fail",
            {"p_id_event": id_event, "p_notes": notes},
        ).execute()
        return resp.data or {}

    def evf_events_pending_parity(self, max_age_days: int = 60) -> list[dict]:
        resp = self._sb.rpc(
            "fn_evf_events_pending_parity",
            {"p_max_age_days": max_age_days},
        ).execute()
        return resp.data or []

    def evf_results_for_check(self, event_code: str) -> list[dict]:
        """The event's committed results as the EVF parity check compares them:
        w, g, v, n, p, surname and pts per result (compare_evf_points.read_committed,
        EVF.PTS.01). Reads only."""
        from python.tools.compare_evf_points import read_committed

        return read_committed(self._sb, event_code)

    def evf_events_for_check(self) -> list[dict]:
        """Every EVF event at ENGINE_COMPUTED with its season code, for the parity check
        with records (FR-207). Reads only."""
        rows = (
            self._sb.table("tbl_event")
            .select(
                "txt_code, dt_start, dt_end, tbl_season(txt_code), tbl_organizer!inner(txt_code)"
            )
            .eq("tbl_organizer.txt_code", "EVF")
            .eq("txt_source_status", "ENGINE_COMPUTED")
            .order("dt_end", desc=True)
            .execute()
            .data
        )
        return [
            {
                "txt_code": r["txt_code"],
                "season": r["tbl_season"]["txt_code"],
                "dt_start": r["dt_start"],
                "dt_end": r["dt_end"],
            }
            for r in rows or []
        ]

    def seasons_for_check(self) -> tuple[list[str], str | None]:
        """The code of every season, and of the active one (ADR-031) or None. Reads only."""
        rows = self._sb.table("tbl_season").select("id_season, txt_code").execute().data or []
        active = self._sb.rpc("fn_active_season_id").execute().data
        codes = {r["id_season"]: r["txt_code"] for r in rows}
        return list(codes.values()), codes.get(active)

    def update_event_parity_notes(self, id_event: int, notes: str) -> None:
        """Direct table update used by the daily sweep when annotating "EVF API
        empty after 30 days" — uses fn_annotate_parity_fail so the audit log
        trail stays consistent.
        """
        self.annotate_parity_fail(id_event, notes)


class UnconfiguredTournamentType(RuntimeError):
    """A season has no configured settings for the tournament type in hand.

    Raised instead of admitting the bracket. See `get_min_participants`.
    """


# The phrase `fn_get_min_participants` raises. Matched so that a genuine
# transport failure is re-raised untouched rather than being reported as a
# configuration problem.
_UNCONFIGURED_MARKER = "No scoring configuration for tournament type"


def get_min_participants(db: DbConnector, id_season: int, tourn_type: str | None) -> int:
    """Return the per-season, per-type minimum-participants threshold.

    ADR-066: a bracket with `n_competitors < threshold` is skipped at ingestion
    (no tbl_tournament row, no points awarded).

    REWRITTEN 2026-09-19 (versioned season scoring, design §07). Two changes.

    It now resolves through the `fn_get_min_participants` RPC over
    `tbl_scoring_type_config` instead of reading
    `tbl_scoring_config.int_min_participants_{ppw,evf}` directly. The
    type-to-threshold routing is deliberately NOT duplicated here any more: it
    is not what the column names suggest — PSW is domestic and takes the _ppw
    threshold — so it is written down once, in SQL, and asserted there by
    SS26.TYPE.02.

    And it FAILS CLOSED. It used to return 1, meaning include everything, for an
    unrecognised type and for a season with no config row at all. That is the
    opposite of caution: `derive_tourn_type_from_event_code` returns None for an
    unmatched event code and landed on the same fallback, so a missing
    configuration admitted every bracket ungated rather than stopping it. PPS
    and MPS are unconfigured until their own migration lands, which is precisely
    when that mattered.
    """
    if tourn_type is None:
        raise UnconfiguredTournamentType(
            f"No scoring configuration for tournament type None in season {id_season}: "
            "the event code did not resolve to a tournament type. Refusing to admit "
            "a bracket ungated."
        )

    try:
        resp = db._sb.rpc(
            "fn_get_min_participants",
            {"p_id_season": id_season, "p_type": tourn_type},
        ).execute()
    except Exception as exc:  # noqa: BLE001 — narrowed immediately below
        if _UNCONFIGURED_MARKER in str(exc):
            raise UnconfiguredTournamentType(str(exc)) from exc
        raise

    value = getattr(resp, "data", None)
    if value is None:
        raise UnconfiguredTournamentType(
            f"No scoring configuration for tournament type {tourn_type} in season "
            f"{id_season}. Refusing to admit a bracket ungated."
        )
    return int(value)


def derive_tourn_type_from_event_code(event_code: str) -> str | None:
    """The tournament type an event code stands for (ADR-046), or None.

    Read from the organizer registry, `python/pipeline/organizers.py`, which
    holds every code family and its type (ADR-119 §2): PPW{N} and MPW (SPWS),
    PPS{N}[W|M]{efs} and MPS[W|M]{efs} (PZSz), PEW{N}{efs}, MEW, IMEW and DMEW
    (EVF; DMEW, the team championship, has team semantics, MPW), MSW, IMSW and
    PSW (FIE). A None type makes `get_min_participants` raise
    `UnconfiguredTournamentType` rather than admit everything (fail closed,
    2026-09-19, ADR-100).
    """
    from python.pipeline.organizers import tournament_type

    return tournament_type(event_code)


def gate_below_min_participants(
    db: DbConnector,
    id_season: int,
    tourn_type: str | None,
    n_results: int,
) -> tuple[bool, str | None]:
    """ADR-066 ingestion gate.

    Strict less-than: returns (True, reason) when `n_results < threshold`,
    else (False, None). Reason string is `BELOW_MIN_PARTICIPANTS (n=X, min=Y)`
    so the staging summary can render it.
    """
    threshold = get_min_participants(db, id_season, tourn_type)
    if n_results < threshold:
        return True, f"BELOW_MIN_PARTICIPANTS (n={n_results}, min={threshold})"
    return False, None


def make_supabase_client(url: str, key: str) -> Client:
    """A Supabase client handed its own HTTP client (ADR-119 G22). Every client
    in the repository is built here.

    supabase-py 2.31 passes `timeout` and `verify` to its PostgREST and Storage
    clients unless it is given an HTTP client, and both libraries deprecate those
    arguments. This one is configured as PostgREST's own would be: its default
    timeout, redirects followed, HTTP/2. PostgREST, Storage and Auth share it and
    send their own address and headers with each request, so Storage now waits
    up to PostgREST's timeout rather than its own 20 seconds."""
    import httpx
    from postgrest.constants import DEFAULT_POSTGREST_CLIENT_TIMEOUT
    from supabase import ClientOptions, create_client

    http = httpx.Client(timeout=DEFAULT_POSTGREST_CLIENT_TIMEOUT, follow_redirects=True, http2=True)
    return create_client(url, key, options=ClientOptions(httpx_client=http))


def create_db_connector() -> DbConnector:
    """Create a DbConnector from environment variables."""
    return DbConnector(make_supabase_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]))
