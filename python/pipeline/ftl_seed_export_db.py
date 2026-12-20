"""
FTL seed export — Supabase glue (ADR-080 §2, Phase 3 DB-querying layer).

Thin wrapper that fetches the two inputs the pure orchestration in
ftl_seed_export.py needs and wires them together:

  1. the event's DECLARED registrations (tbl_registration — every row, no
     payment gate; population per ADR-079 §4 / user 2026-07-04), and
  2. the current-season ranking id_fencer order for each of the 10
     weapon×gender×category sub-rankings (fn_ranking_ppw), used only to ORDER
     registrants inside each mix-all sub-ranking.

All heavy logic lives in the pure module; this layer only does I/O, so it is
smoke-tested with a mocked client (test_ftl_seed_orchestration.py) and validated
E2E on LOCAL. Matches the DbConnector/DraftStore house style (wrap `_sb`,
`.table(...).select(...).execute()` / `.rpc(...).execute()`, read `.data`).
"""

from __future__ import annotations

from python.pipeline.ftl_seed_export import (
    MIXALL_SUBRANKING_ORDER,
    build_event_mixall_files,
    bundle_seed_zip,
)

# The 10 mix-all sub-ranking keys decomposed into fn_ranking_ppw arguments.
# key = <gender><vcat>, e.g. 'MV0' → (gender='M', category='V0').
_SUBRANKING_ARGS = tuple((key[0], key[1:]) for key in MIXALL_SUBRANKING_ORDER)

# arr_weapons enum → fn_ranking_ppw p_weapon enum (identical here, but explicit).
_WEAPON_ARG = {"EPEE": "EPEE", "FOIL": "FOIL", "SABRE": "SABRE"}


class FtlSeedExporter:
    """Builds an event's FTL mix-all seed bundle from its declared registrations."""

    def __init__(self, supabase_client) -> None:
        self._sb = supabase_client

    def fetch_registrations(self, id_event: int) -> list[dict]:
        """Every declared registration for the event, oldest first (ts_created).

        No payment gate — the declared row is the source of truth for "who is
        entering" (ADR-079 §4). ts_created order gives the unranked-newcomer
        interleave tiebreak for free.
        """
        resp = (
            self._sb.table("tbl_registration")
            .select(
                "id_registration, id_fencer, txt_surname, txt_first_name, "
                "enum_gender, int_birth_year, arr_weapons, ts_created, txt_country, "
                # FR-199: the club of the club table and the consent version that
                # permits it in a file (club_of_registration). Never the old club text.
                "txt_consent_version, tbl_fencing_club(txt_short_name, txt_short_name_latin)"
            )
            .eq("id_event", id_event)
            .order("ts_created")
            .execute()
        )
        return resp.data or []

    def fetch_weapon_rankings(
        self, weapon: str, season: int | None = None
    ) -> tuple[dict[str, list[int]], dict[str, dict[int, float]], dict[str, dict[int, int]]]:
        """id_fencer order (rank ascending), the points behind it AND the rank
        itself, for each of the 10 sub-rankings of one weapon, via
        fn_ranking_ppw. Empty sub-rankings map to [], {} and {}.

        The points half was added 2026-09-26. Until then this threw total_score
        away, so every FencerEntry reached the interleave with points=None and
        this path kept ordering each tier by the fixed FV0..MV4 sequence while
        the browser download page — which reads num_rank_points straight off
        fn_ftl_export_entries — ordered it by points. Two generators, one event,
        two different seed orders. The byte-parity test cannot catch that: it
        feeds both the same entries.

        The rank half was added 2026-10-18 for the same reason (ADR-115): equal
        totals share a place, the download page tiers on that shared rank, and
        a position counted from the order would split the tie in two. The order
        is the RPC's own row order inside a rank (the sort below is stable),
        which is the order the download page follows too.
        """
        rankings: dict[str, list[int]] = {}
        scores: dict[str, dict[int, float]] = {}
        ranks: dict[str, dict[int, int]] = {}
        for gender, category in _SUBRANKING_ARGS:
            params: dict[str, object] = {
                "p_weapon": _WEAPON_ARG[weapon],
                "p_gender": gender,
                "p_category": category,
            }
            if season is not None:
                params["p_season"] = season
            resp = self._sb.rpc("fn_ranking_ppw", params).execute()
            rows = resp.data or []
            rows = sorted(rows, key=lambda r: r.get("rank") or 0)
            key = f"{gender}{category}"
            rankings[key] = [r["id_fencer"] for r in rows if r.get("id_fencer") is not None]
            scores[key] = {
                r["id_fencer"]: float(r["total_score"])
                for r in rows
                if r.get("id_fencer") is not None and r.get("total_score") is not None
            }
            ranks[key] = {
                r["id_fencer"]: int(r["rank"])
                for r in rows
                if r.get("id_fencer") is not None and r.get("rank") is not None
            }
        return rankings, scores, ranks

    def organizer_code(self, id_event: int) -> str | None:
        """The code of the event's organiser ('EVF', 'SPWS', …), or None."""
        resp = (
            self._sb.table("tbl_event")
            .select("tbl_organizer(txt_code)")
            .eq("id_event", id_event)
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        org = rows[0].get("tbl_organizer") if rows else None
        return org.get("txt_code") if isinstance(org, dict) else None

    def build_bundle(
        self,
        id_event: int,
        weapons: list[str],
        event_code: str,
        season_end_year: int,
        season: int | None = None,
        date_fichier_xml: str = "",
    ) -> dict[str, str]:
        """Fetch inputs and build {filename: xml} — the mix-all plus its DE
        files for every weapon with registrants. `event_code` is
        tbl_event.txt_code in full ('PPW1-2026-2027'); `weapons` is the event's
        declared weapon set (tbl_event arr_weapons).

        FR-174 (I29): an event EVF organises is seeded by the EVF ranking, which
        only the download page's database rule reads (fn_event_seed_ranks). This
        generator reads our ranking, so it refuses such an event."""
        if self.organizer_code(id_event) == "EVF":
            raise ValueError(
                f"{event_code} is organised by EVF and is seeded by the EVF ranking: "
                "build its files on the download page (fn_ftl_export_entries), not here"
            )
        registrations = self.fetch_registrations(id_event)
        fetched = {w: self.fetch_weapon_rankings(w, season) for w in weapons}
        return build_event_mixall_files(
            registrations=registrations,
            weapons=weapons,
            rankings_by_weapon={w: order for w, (order, _, _) in fetched.items()},
            event_code=event_code,
            season_end_year=season_end_year,
            date_fichier_xml=date_fichier_xml,
            # Without these the tier falls back to the fixed category order, or
            # splits a shared place, and this path diverges from the download
            # page. See fetch_weapon_rankings.
            scores_by_weapon={w: pts for w, (_, pts, _) in fetched.items()},
            ranks_by_weapon={w: rk for w, (_, _, rk) in fetched.items()},
        )

    def build_bundle_zip(self, *args, **kwargs) -> bytes:
        """build_bundle → a single .zip (bytes) for Phase 4 delivery."""
        return bundle_seed_zip(self.build_bundle(*args, **kwargs))
