"""LOCAL takes PROD's EVF ranking (FR-174, ADR-036 amendment; plan Q7 A, W5).

The EVF read (evf-ranking-sync.yml) writes the ranked fencers
(tbl_evf_ranking_fencer) and their places (tbl_evf_ranking_place) to CERT and
PROD. Neither table is in PROD's seed: the rows name 2,680 people, and the seed
is committed to a public repository. So after `scripts/mirror-prod-local.sh`
LOCAL held none, and every start of an EVF event had no place there (I147).

This copy reads PROD's two tables inside a read-only transaction and makes
LOCAL's equal to them in one statement: a row PROD holds is inserted or
updated, read date included, and a row PROD no longer holds goes. It then
compares the counts and the newest read date of both sides and stops if one
differs. EVF gets no request.

READS PROD, WRITES ONLY LOCAL. Usage: python -m python.tools.mirror_evf_ranking
"""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

from python.pipeline.promotion.refresh import (
    ManagementTransport,
    RefreshError,
    SqlError,
    Transport,
    _literal,  # pyright: ignore[reportPrivateUsage]
)
from python.supabase_token import supabase_access_token
from python.tools._backends import PROD_REF

ROWS_SQL = (
    "SELECT jsonb_build_object("
    "'fencers', (SELECT coalesce(jsonb_agg(jsonb_build_object("
    "'id_evf', id_evf, 'txt_surname', txt_surname, 'txt_first_name', txt_first_name, "
    "'enum_gender', enum_gender, 'int_category', int_category, 'txt_country', txt_country, "
    "'ts_read', ts_read) ORDER BY id_evf), '[]'::jsonb) FROM tbl_evf_ranking_fencer), "
    "'places', (SELECT coalesce(jsonb_agg(jsonb_build_object("
    "'id_evf', id_evf, 'enum_weapon', enum_weapon, 'enum_gender', enum_gender, "
    "'int_category', int_category, 'int_place', int_place, 'num_points', num_points, "
    "'ts_read', ts_read) ORDER BY id_evf, enum_weapon), '[]'::jsonb) FROM tbl_evf_ranking_place)"
    ") AS j"
)

# The read dates as epoch text: equal on both sides whatever each session's
# TimeZone is.
SUMMARY_SQL = (
    "SELECT jsonb_build_object("
    "'fencers', (SELECT count(*) FROM tbl_evf_ranking_fencer), "
    "'places', (SELECT count(*) FROM tbl_evf_ranking_place), "
    "'fencers_read', (SELECT extract(epoch FROM max(ts_read))::text FROM tbl_evf_ranking_fencer), "
    "'places_read', (SELECT extract(epoch FROM max(ts_read))::text FROM tbl_evf_ranking_place)"
    ") AS j"
)

_FIELDS = ("fencers", "places", "fencers_read", "places_read")


def replace_sql(rows: dict[str, Any]) -> str:
    """One statement that makes LOCAL's two tables equal to `rows`.

    Rows are inserted or updated by key and the rows `rows` does not hold are
    deleted, each in its own sub-statement, so no two sub-statements touch the
    same row. A place's foreign key is checked at the end of the statement,
    after its fencer is in."""
    payload = _literal(rows)
    return (
        f"WITH src AS (SELECT {payload} AS j), "
        "f AS (SELECT * FROM jsonb_to_recordset((SELECT j -> 'fencers' FROM src)) AS x("
        "id_evf uuid, txt_surname text, txt_first_name text, enum_gender enum_gender_type, "
        "int_category smallint, txt_country text, ts_read timestamptz)), "
        "p AS (SELECT * FROM jsonb_to_recordset((SELECT j -> 'places' FROM src)) AS x("
        "id_evf uuid, enum_weapon enum_weapon_type, enum_gender enum_gender_type, "
        "int_category smallint, int_place int, num_points numeric, ts_read timestamptz)), "
        "up_f AS (INSERT INTO tbl_evf_ranking_fencer "
        "(id_evf, txt_surname, txt_first_name, enum_gender, int_category, txt_country, ts_read) "
        "SELECT id_evf, txt_surname, txt_first_name, enum_gender, int_category, txt_country, ts_read "
        "FROM f ON CONFLICT (id_evf) DO UPDATE SET txt_surname = EXCLUDED.txt_surname, "
        "txt_first_name = EXCLUDED.txt_first_name, enum_gender = EXCLUDED.enum_gender, "
        "int_category = EXCLUDED.int_category, txt_country = EXCLUDED.txt_country, "
        "ts_read = EXCLUDED.ts_read RETURNING 1), "
        "del_f AS (DELETE FROM tbl_evf_ranking_fencer t "
        "WHERE NOT EXISTS (SELECT 1 FROM f WHERE f.id_evf = t.id_evf) RETURNING 1), "
        "up_p AS (INSERT INTO tbl_evf_ranking_place "
        "(id_evf, enum_weapon, enum_gender, int_category, int_place, num_points, ts_read) "
        "SELECT id_evf, enum_weapon, enum_gender, int_category, int_place, num_points, ts_read "
        "FROM p ON CONFLICT (id_evf, enum_weapon) DO UPDATE SET enum_gender = EXCLUDED.enum_gender, "
        "int_category = EXCLUDED.int_category, int_place = EXCLUDED.int_place, "
        "num_points = EXCLUDED.num_points, ts_read = EXCLUDED.ts_read RETURNING 1), "
        "del_p AS (DELETE FROM tbl_evf_ranking_place t WHERE NOT EXISTS (SELECT 1 FROM p "
        "WHERE p.id_evf = t.id_evf AND p.enum_weapon = t.enum_weapon) RETURNING 1) "
        "SELECT jsonb_build_object('fencers', (SELECT count(*) FROM up_f), "
        "'places', (SELECT count(*) FROM up_p), "
        "'fencers_removed', (SELECT count(*) FROM del_f), "
        "'places_removed', (SELECT count(*) FROM del_p)) AS j"
    )


class LocalStatement:
    """One statement against LOCAL through `docker exec psql` (never a host
    psql), sent as it is: the refresh's LocalTransport wraps a statement in a
    SELECT, where a WITH that writes is not allowed. The statement returns one
    JSON value in column `j`."""

    read_only = False

    def __init__(self, container: str = "supabase_db_SPWSranklist"):
        self.container = container

    def fetch_json(self, sql: str) -> Any:
        cmd = [
            "docker",
            "exec",
            "-i",
            self.container,
            "psql",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-At",
            "-v",
            "ON_ERROR_STOP=1",
        ]
        done = subprocess.run(cmd, input=f"{sql};", capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise SqlError(done.stderr.strip())
        out = done.stdout.strip()
        return json.loads(out) if out else None


def copy_evf_ranking(prod: Transport, local: Transport) -> dict[str, Any]:
    """Make LOCAL's EVF ranking PROD's, then check counts and read dates."""
    if not getattr(prod, "read_only", False):
        raise RefreshError("PROD is read through a read-only transport only")
    if getattr(local, "read_only", True):
        raise RefreshError("the EVF ranking is written to LOCAL only, through a writable transport")
    rows: dict[str, Any] = dict(prod.fetch_json(ROWS_SQL) or {})
    rows.setdefault("fencers", [])
    rows.setdefault("places", [])
    _ = local.fetch_json(replace_sql(rows))
    want = dict(prod.fetch_json(SUMMARY_SQL) or {})
    have = dict(local.fetch_json(SUMMARY_SQL) or {})
    differ = [k for k in _FIELDS if want.get(k) != have.get(k)]
    if differ:
        raise RefreshError(
            f"after the copy LOCAL's EVF ranking differs from PROD's in: {', '.join(differ)}"
        )
    reads = [str(r["ts_read"]) for r in rows["fencers"] + rows["places"] if r.get("ts_read")]
    return {
        "fencers": len(rows["fencers"]),
        "places": len(rows["places"]),
        "read": max(reads) if reads else None,
    }


def main() -> int:
    token = supabase_access_token()
    if not token:
        print("SUPABASE_ACCESS_TOKEN is required to read PROD", file=sys.stderr)
        return 1
    try:
        out = copy_evf_ranking(
            ManagementTransport(PROD_REF, token, read_only=True), LocalStatement()
        )
    except (RefreshError, SqlError) as e:
        print(f"EVF RANKING STOPPED: {e}", file=sys.stderr)
        return 1
    print(
        f"EVF ranking: {out['fencers']} ranked fencers and {out['places']} places from PROD "
        f"(read {out['read']}); LOCAL now equals PROD"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
