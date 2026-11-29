"""CERT→PROD reconcile-run report (human-readable .md log, like the scrape log).

Plan test IDs recon-rep.1–recon-rep.8. The report is column-agnostic: it diffs
whole-row projections (to_jsonb minus noise), so URLs, fees, registration flags
— and any future column — appear automatically with no code change.
"""

from __future__ import annotations

from python.pipeline.reconcile_report import compute_changes, render_report


def _proj(**kw):
    """A projected event row (id/ts columns already stripped, organizer→code)."""
    base = {"txt_name": "X", "txt_location": "City", "organizer_code": "EVF"}
    base.update(kw)
    return base


class TestComputeChanges:
    def test_detects_created_and_deleted_by_code(self):
        """recon-rep.1"""
        before = {"A-2025-2026": _proj(), "B-2025-2026": _proj()}
        after = {"A-2025-2026": _proj(), "C-2025-2026": _proj()}
        ch = compute_changes(before, after)
        assert ch["created"] == ["C-2025-2026"]
        assert ch["deleted"] == ["B-2025-2026"]

    def test_updated_is_one_entry_per_changed_field(self):
        """recon-rep.2 — the MPW-name case."""
        before = {"MPW-2025-2026": _proj(txt_name="MPW")}
        after = {"MPW-2025-2026": _proj(txt_name="Mistrzostwa Polski Weteranów")}
        ch = compute_changes(before, after)
        assert ch["updated"] == [
            {
                "code": "MPW-2025-2026",
                "field": "txt_name",
                "old": "MPW",
                "new": "Mistrzostwa Polski Weteranów",
            }
        ]

    def test_column_agnostic_picks_up_unknown_future_field(self):
        """recon-rep.3 — a column that doesn't exist today is diffed anyway."""
        before = {"E-2025-2026": _proj(some_future_col=None)}
        after = {"E-2025-2026": _proj(some_future_col="new-value")}
        ch = compute_changes(before, after)
        assert ch["updated"] == [
            {"code": "E-2025-2026", "field": "some_future_col", "old": None, "new": "new-value"}
        ]

    def test_noise_fields_excluded(self):
        """recon-rep.4 — env-local / timestamp columns never count as changes."""
        before = {"E-2025-2026": _proj(ts_updated="t1", id_event=1)}
        after = {"E-2025-2026": _proj(ts_updated="t2", id_event=99)}
        ch = compute_changes(before, after)
        assert ch["updated"] == []

    def test_no_changes_is_all_empty(self):
        """recon-rep.5"""
        rows = {"A-2025-2026": _proj()}
        ch = compute_changes(rows, dict(rows))
        assert ch == {"created": [], "deleted": [], "updated": []}


class TestRenderReport:
    def _applied(self):
        return {
            "created": [],
            "deleted": ["PEW68-2026-2027", "PEW69-2026-2027"],
            "updated": [
                {
                    "code": "MPW-2025-2026",
                    "field": "txt_name",
                    "old": "MPW",
                    "new": "Mistrzostwa Polski Weteranów",
                }
            ],
        }

    def test_report_has_change_row_and_summary(self):
        """recon-rep.6 — the two examples the user asked for appear verbatim."""
        md = render_report(
            season="SPWS-2025-2026",
            timestamp="20260711-145203Z",
            cert_ref="certref",
            prod_ref="prodref",
            trigger="manual",
            season_guard_ok=True,
            applied=self._applied(),
            deleted_evidence={
                "PEW68-2026-2027": "PLANNED, 0 results",
                "PEW69-2026-2027": "PLANNED, 0 results",
            },
            divergences={"created": [], "deleted": [], "updated": []},
            rpc={"created": 0, "updated": 26, "deleted": 7, "delete_skipped": []},
            prod_count=26,
            cert_count=26,
        )
        # the field-change row
        assert "MPW-2025-2026" in md and "txt_name" in md
        assert "Mistrzostwa Polski Weteranów" in md
        # the delete rows carry the guard evidence
        assert "PEW68-2026-2027" in md and "PLANNED, 0 results" in md
        # the summary line
        assert "created 0, updated 26, deleted 7, delete_skipped 0" in md
        # convergence
        assert "26" in md and "SPWS-2025-2026" in md

    def test_no_op_run_still_renders_a_report(self):
        """recon-rep.7 — a run that changed nothing writes a terse, dated record."""
        md = render_report(
            season="SPWS-2025-2026",
            timestamp="20260712-060000Z",
            cert_ref="certref",
            prod_ref="prodref",
            trigger="cron",
            season_guard_ok=True,
            applied={"created": [], "deleted": [], "updated": []},
            deleted_evidence={},
            divergences={"created": [], "deleted": [], "updated": []},
            rpc={"created": 0, "updated": 26, "deleted": 0, "delete_skipped": []},
            prod_count=26,
            cert_count=26,
        )
        assert "No changes" in md or "no changes" in md
        assert "20260712-060000Z" in md

    def test_delete_skipped_is_surfaced_prominently(self):
        """recon-rep.8 — a results-bearing event the guard refused must stand out."""
        md = render_report(
            season="SPWS-2025-2026",
            timestamp="20260712-060000Z",
            cert_ref="certref",
            prod_ref="prodref",
            trigger="cron",
            season_guard_ok=True,
            applied={"created": [], "deleted": [], "updated": []},
            deleted_evidence={},
            divergences={"created": [], "deleted": [], "updated": []},
            rpc={"created": 0, "updated": 26, "deleted": 0, "delete_skipped": [200]},
            prod_count=27,
            cert_count=26,
        )
        assert "200" in md
        assert "skip" in md.lower()


# --------------------------------------------------------------------------
# RECON.RENAME.01-03 — I131 (plan renamed-event-gate-mirror-dry-run-and-report
# rev 3): the snapshots of PROD before and after the mirror are keyed by
# id_event, so a rename is one changed event. The divergences of CERT and PROD
# stay keyed by the code: the IDs of CERT and PROD are different.
# --------------------------------------------------------------------------

OLD, NEW = "PEW3ef-2026-2027", "PEW3efs-2026-2027"


class TestRenameByEventId:
    def test_RECON_RENAME_01_a_rename_is_one_changed_event(self):
        from python.pipeline.reconcile_report import compute_changes_by_id

        before = {"77": _proj(txt_code=OLD, arr_weapons=["EPEE", "FOIL"])}
        after = {"77": _proj(txt_code=NEW, arr_weapons=["EPEE", "FOIL", "SABRE"])}
        ch = compute_changes_by_id(before, after)
        assert ch["created"] == [] and ch["deleted"] == []
        assert ch["updated"] == [
            {
                "code": NEW,
                "field": "arr_weapons",
                "old": ["EPEE", "FOIL"],
                "new": ["EPEE", "FOIL", "SABRE"],
            },
            {"code": NEW, "field": "txt_code", "old": OLD, "new": NEW},
        ]

    def test_RECON_RENAME_02_a_new_and_a_deleted_event_stay_new_and_deleted(self):
        from python.pipeline.reconcile_report import compute_changes_by_id

        before = {"1": _proj(txt_code="A-2026-2027"), "2": _proj(txt_code="B-2026-2027")}
        after = {"1": _proj(txt_code="A-2026-2027"), "3": _proj(txt_code="C-2026-2027")}
        ch = compute_changes_by_id(before, after)
        assert ch["created"] == ["C-2026-2027"]
        assert ch["deleted"] == ["B-2026-2027"]
        assert ch["updated"] == []

    def test_RECON_RENAME_03_the_report_of_a_rename_and_the_divergences_by_code(self, tmp_path):
        from python.pipeline.promote import promote_calendar

        def row(code: str, weapons: list[str]) -> dict:
            return {
                "txt_code": code,
                "txt_name": "Budapest",
                "enum_status": "COMPLETED",
                "dt_start": "2026-11-20",
                "dt_end": "2026-11-22",
                "txt_location": "Budapest",
                "txt_country": "HUN",
                "txt_venue_address": "",
                "url_event": None,
                "url_invitation": None,
                "url_registration": None,
                "dt_registration_deadline": None,
                "num_entry_fee": None,
                "txt_entry_fee_currency": "EUR",
                "weapons": weapons,
                "id_evf_event": None,
                "id_evf_calendar_event": 4900,
                "txt_evf_slug": "budapest",
                "organizer_code": "EVF",
                "prior_code": None,
            }

        def proj(code: str, weapons: list[str]) -> dict:
            return {"txt_code": code, "arr_weapons": weapons, "organizer_code": "EVF"}

        def cert_query(sql: str):
            if "s.bool_active" in sql:
                return [{"id_season": 3, "txt_code": "SPWS-2026-2027"}]
            if "to_jsonb(e)" in sql:  # CERT's snapshot: CERT's own ID
                return [{"id_event": 5, "txt_code": NEW, "j": proj(NEW, ["EPEE", "FOIL", "SABRE"])}]
            return [row(NEW, ["EPEE", "FOIL", "SABRE"])]

        snaps = [
            [{"id_event": 77, "txt_code": OLD, "j": proj(OLD, ["EPEE", "FOIL"])}],
            [{"id_event": 77, "txt_code": NEW, "j": proj(NEW, ["EPEE", "FOIL", "SABRE"])}],
        ]

        def prod_query(sql: str):
            if "s.bool_active" in sql:
                return [{"id_season": 5, "txt_code": "SPWS-2026-2027"}]
            if "FROM tbl_event WHERE id_season" in sql:
                return [{"id_event": 77, "txt_code": OLD, "id_evf_calendar_event": 4900}]
            if "FROM tbl_organizer WHERE txt_code IN" in sql:
                return [{"txt_code": "EVF", "id": 9}]
            if "FROM tbl_event WHERE txt_code IN" in sql:
                return []
            if "to_jsonb(e)" in sql:
                return snaps.pop(0)
            return [{"r": {"created": 0, "updated": 1, "deleted": 0, "delete_skipped": []}}]

        promote_calendar(
            cert_query_fn=cert_query,
            prod_query_fn=prod_query,
            dry_run=False,
            report_target="local",
            staging_dir=tmp_path,
            timestamp="20261129-183024Z",
        )
        body = (tmp_path / "SPWS-2026-2027.20261129-183024Z.md").read_text()
        assert f"| `{NEW}` | `txt_code` | {OLD} | {NEW} |" in body
        assert "(created)" not in body and "(deleted)" not in body
        divergences = body.split("## Divergences", 1)[1] if "## Divergences" in body else ""
        assert NEW not in divergences and OLD not in divergences


# RECON.EOF.01 — I134 (plan renamed-event-gate-mirror-dry-run-and-report rev 7,
# Q5 A): a report ends with one newline. With two, `git diff --check` refuses
# the report in an integrated commit ("new blank line at EOF").


def test_RECON_EOF_01_a_report_ends_with_one_newline():
    for applied in (
        {"created": [], "deleted": [], "updated": []},
        {"created": ["A-2026-2027"], "deleted": [], "updated": []},
    ):
        md = render_report(
            season="SPWS-2026-2027",
            timestamp="20261129-183024Z",
            cert_ref="certref",
            prod_ref="prodref",
            trigger="manual",
            season_guard_ok=True,
            applied=applied,
            deleted_evidence={},
            divergences={"created": [], "deleted": [], "updated": []},
            rpc={
                "created": len(applied["created"]),
                "updated": 0,
                "deleted": 0,
                "delete_skipped": [],
            },
            prod_count=1,
            cert_count=1,
        )
        assert md.endswith("\n") and not md.endswith("\n\n")
