"""N11 — staging report as a first-class plugin output (ADR-075).

The NEW pipeline auto-commits (ADR-074: no draft/review gate), so it produced no
staging artifact. This restores the OLD pipeline's two human-review files per event
(`<EVENT>.<ts>.md` + `<EVENT>.<ts>.diff.md`) via Option B: every plugin serializes
its own fragment to a fifth Context channel (`report`) as it runs, and one terminal
`StagingFormatter` plugin shapes the accumulated fragments into the files from a
template. Informational/post-commit only — no drafts, no blocking gate.

DB + renderers are mocked here (contract + orchestration); the real LOCAL PPW3
from-url re-ingest is the live acceptance (plan §Verification).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

# These tests drive a route with fakes of the client of the old reader of
# FencingTimeLive, so they read through the old reader, as FTL_SOURCE=web_scrape
# does for one run on LOCAL (conftest.py). The FTL_API reader of the same routes
# has its own tests (DOM.API.*, INTL.API.*; plan ftl-results-api-reader rev 8).
pytestmark = pytest.mark.old_reader

# ===========================================================================
# N11.1 — the `report` channel on Context
# ===========================================================================


class TestReportChannel:
    def test_fresh_context_has_empty_report(self):
        """N11.1 a new Context starts with an empty report append-log."""
        from python.pipeline.core.contract import Context

        assert Context().report == []

    def test_add_report_tags_active_plugin_and_kind(self):
        """N11.1 ctx.add_report appends a ReportFragment tagged with the active
        plugin name + kind (set by the orchestrator's _begin) and the payload."""
        from python.pipeline.core.contract import (
            Context,
            PluginKind,
            ReportFragment,
        )

        ctx = Context()
        plugin = MagicMock(name="ParseSource")
        plugin.name = "ParseSource"
        plugin.kind = PluginKind.SOURCE
        plugin.writes = frozenset()

        ctx._begin(plugin)
        ctx.add_report("SOURCE", weapon="EPEE", n_rows=12)
        ctx._end()

        assert len(ctx.report) == 1
        frag = ctx.report[0]
        assert isinstance(frag, ReportFragment)
        assert frag.plugin == "ParseSource"
        assert frag.kind == PluginKind.SOURCE
        assert frag.section == "SOURCE"
        assert frag.payload == {"weapon": "EPEE", "n_rows": 12}

    def test_add_report_bypasses_write_discipline(self):
        """N11.1 the report channel is a forward signal (like fault/warn), NOT a
        DAG key — emitting it never trips write-discipline even though the active
        plugin declared no writes."""
        from python.pipeline.core.contract import Context, PluginKind

        ctx = Context()
        plugin = MagicMock()
        plugin.name = "ValidateIR"
        plugin.kind = PluginKind.GATE
        plugin.writes = frozenset()  # declares nothing

        ctx._begin(plugin)
        ctx.add_report("VALIDATION", check="ir", ok=True)  # must not raise
        ctx._end()

        assert ctx.report[0].section == "VALIDATION"

    def test_add_report_explicit_plugin_kind_override(self):
        """N11.1 add_report accepts explicit plugin/kind (used by BasePlugin.report
        so a plugin can serialize even outside orchestrator bracketing)."""
        from python.pipeline.core.contract import Context, PluginKind

        ctx = Context()
        ctx.add_report("COMMIT", plugin="Commit", kind=PluginKind.MUTATOR, n=3)

        frag = ctx.report[0]
        assert frag.plugin == "Commit"
        assert frag.kind == PluginKind.MUTATOR
        assert frag.payload == {"n": 3}


# ===========================================================================
# N11.2 — BasePlugin.report convenience
# ===========================================================================


class TestBasePluginReport:
    def test_report_forwards_name_and_kind(self):
        """N11.2 BasePlugin.report(ctx, section, **kw) forwards the plugin's own
        name + kind to ctx.add_report, so every subclass can serialize a fragment
        idiomatically (and standalone, without orchestrator bracketing)."""
        from python.pipeline.core.contract import Context, PluginKind
        from python.pipeline.plugins.base import BasePlugin

        class Demo(BasePlugin):
            name = "Demo"
            kind = PluginKind.TRANSFORM

        ctx = Context()
        Demo().report(ctx, "STRUCTURE", combined=True)

        frag = ctx.report[0]
        assert frag.plugin == "Demo"
        assert frag.kind == PluginKind.TRANSFORM
        assert frag.section == "STRUCTURE"
        assert frag.payload == {"combined": True}


# ===========================================================================
# N11.3 — every plugin serializes its fragment during a real flow run
# ===========================================================================


def _by_section(ctx):
    out: dict[str, list] = {}
    for frag in ctx.report:
        out.setdefault(frag.section, []).append(frag)
    return out


class TestPerPluginEmission:
    """Run the real INGEST_DOMESTIC chain (reusing the test_pipeline_plugins
    harness — real ResolveFencers, stubbed wrapped stages) and assert each plugin
    kind serialized its own fragment to the report channel."""

    def test_source_fragment(self, monkeypatch):
        """N11.3 ParseSource (SOURCE) emits weapon/gender/n_rows."""
        from python.pipeline.core.contract import PluginKind
        from python.tests.test_pipeline_plugins import _ingest

        ctx = _ingest(monkeypatch)
        src = _by_section(ctx)["SOURCE"][0]
        assert src.plugin == "ParseSource" and src.kind == PluginKind.SOURCE
        assert src.payload["weapon"] == "EPEE"
        assert src.payload["gender"] == "M"
        assert src.payload["n_rows"] == 2

    def test_event_fragment(self, monkeypatch):
        """N11.3 ResolveEvent (TRANSFORM) emits the event header."""
        from python.tests.test_pipeline_plugins import _ingest

        ctx = _ingest(monkeypatch)
        ev = _by_section(ctx)["EVENT"][0]
        assert ev.plugin == "ResolveEvent"
        assert ev.payload["id_event"] == 7
        assert ev.payload["txt_code"] == "PPW3-2025-2026"

    def test_identity_fragment(self, monkeypatch):
        """N11.3 ResolveFencers (MUTATOR) emits matches + created/reconciled."""
        from python.pipeline.core.contract import PluginKind
        from python.tests.test_pipeline_plugins import _ingest

        ctx = _ingest(monkeypatch)
        ident = _by_section(ctx)["IDENTITY"][0]
        assert ident.plugin == "ResolveFencers" and ident.kind == PluginKind.MUTATOR
        assert len(ident.payload["matches"]) == 2
        assert {m["id_fencer"] for m in ident.payload["matches"]} == {101, 102}
        assert ident.payload["created"] == []  # both pre-existing

    def test_validation_count_fragment(self, monkeypatch):
        """N11.3 ValidateCounts (GATE) emits a count check fragment."""
        from python.tests.test_pipeline_plugins import _ingest

        ctx = _ingest(monkeypatch)
        checks = {f.payload.get("check") for f in _by_section(ctx)["VALIDATION"]}
        assert "count" in checks

    def test_pool_round_fragment(self, monkeypatch):
        """N11.3 DetectPoolRound (GATE) emits a pool_round check fragment."""
        from python.tests.test_pipeline_plugins import _ingest

        ctx = _ingest(monkeypatch)
        checks = {f.payload.get("check") for f in _by_section(ctx)["VALIDATION"]}
        assert "pool_round" in checks

    def test_commit_fragment(self, monkeypatch):
        """N11.3 Commit (MUTATOR) emits the committed-tournaments fragment."""
        from python.tests.test_pipeline_plugins import _ingest

        ctx = _ingest(monkeypatch)
        commit = _by_section(ctx)["COMMIT"][0]
        assert commit.plugin == "Commit"
        assert commit.payload["skipped"] is False
        assert "tournaments" in commit.payload


# ===========================================================================
# N11.4–N11.6 — the terminal StagingFormatter plugin (template + diff)
# ===========================================================================


def _event_ctx(bracket_reports, *, event=None, schedule_skips=None):
    from python.pipeline.core.contract import Context

    ctx = Context()
    ctx.data["_bracket_reports"] = bracket_reports
    ctx.data["event"] = event or {"id_event": 7, "txt_code": "PPW3-2025-2026"}
    if schedule_skips is not None:
        ctx.data["_schedule_skips"] = schedule_skips
    return ctx


def _formatter_svc(tmp_path, cert_rows=None):
    from python.pipeline.core.contract import Services

    db = MagicMock()
    # ADR-103: the engine these fixtures assume, so Commit files brackets
    # with the classic PER_CATEGORY_RENUMBER module.
    db.get_type_engine.return_value = "EVF_CLASSIC_V1_2025_2026"
    db.fetch_cert_rows_for_event.return_value = cert_rows or []
    return Services(db=db, config={"staging_dir": str(tmp_path)})


class TestStagingFormatterApplies:
    def test_skipped_without_bracket_reports(self):
        """N11.4 the per-bracket POST_COMMIT (no _bracket_reports) does NOT render."""
        from python.pipeline.core.contract import Context
        from python.pipeline.plugins.staging_formatter import StagingFormatter

        assert StagingFormatter().applies(Context()) is False

    def test_applies_at_event_scope(self):
        """N11.4 the event-scoped fire (seeded _bracket_reports) renders."""
        from python.pipeline.plugins.staging_formatter import StagingFormatter

        assert StagingFormatter().applies(_event_ctx([[]])) is True


class TestStagingFormatterMd:
    def test_renders_md_with_all_sections_in_template_order(self, monkeypatch, tmp_path):
        """N11.5 StagingFormatter merges _bracket_reports, renders the template, and
        writes <EVENT>.<ts>.md with the template sections in order."""
        from python.pipeline.plugins.staging_formatter import StagingFormatter
        from python.tests.test_pipeline_plugins import _ingest

        b1 = _ingest(monkeypatch)
        ctx = _event_ctx(
            [b1.report],
            event=b1.get("event"),
            schedule_skips=[
                {"weapon": "EPEE", "name": "Szpada kat. Veteran", "reason": "pool_round"}
            ],
        )
        StagingFormatter().run(ctx, _formatter_svc(tmp_path))

        mds = list(tmp_path.glob("PPW3-2025-2026.*.md"))
        md_files = [p for p in mds if not p.name.endswith(".diff.md")]
        assert len(md_files) == 1
        md = md_files[0].read_text()
        # ADR-075 richness rework: new section order, no sign-off (G9).
        for a, b in [
            ("## Event", "## Detected automation gaps"),
            ("## Detected automation gaps", "## Fencer matching"),
            ("## Fencer matching", "## Committed tournaments"),
            ("## Committed tournaments", "## Category split per source listing"),
            ("## Category split per source listing", "## Rounds present but omitted from scoring"),
            ("## Rounds present but omitted from scoring", "## Bracket parse status"),
        ]:
            assert md.index(a) < md.index(b), f"{a} must precede {b}"
        assert "## Sign-off" not in md

    def test_schedule_skips_surface_in_validation_section(self, monkeypatch, tmp_path):
        """N11.5 schedule-level pool-only skips appear in the file (they never ran,
        so only the schedule knows about them)."""
        from python.pipeline.plugins.staging_formatter import StagingFormatter
        from python.tests.test_pipeline_plugins import _ingest

        b1 = _ingest(monkeypatch)
        ctx = _event_ctx(
            [b1.report],
            event=b1.get("event"),
            schedule_skips=[
                {"weapon": "FOIL", "name": "Floret kat. Veteran", "reason": "pool-only qualifier"}
            ],
        )
        StagingFormatter().run(ctx, _formatter_svc(tmp_path))
        md = [p for p in tmp_path.glob("*.md") if not p.name.endswith(".diff.md")][0].read_text()
        assert "Floret kat. Veteran" in md

    def test_timestamped_filenames_share_stem(self, monkeypatch, tmp_path):
        """Timestamp requirement — both files of one run share a sortable UTC stem
        so reruns of the same event are comparable."""
        from python.pipeline.plugins.staging_formatter import StagingFormatter
        from python.tests.test_pipeline_plugins import _ingest

        b1 = _ingest(monkeypatch)
        ctx = _event_ctx([b1.report], event=b1.get("event"))
        StagingFormatter().run(ctx, _formatter_svc(tmp_path))

        md = [p for p in tmp_path.glob("*.md") if not p.name.endswith(".diff.md")][0]
        diff = list(tmp_path.glob("*.diff.md"))[0]
        # PPW3-2025-2026.<STEM>.md  and  PPW3-2025-2026.<STEM>.diff.md
        md_stem = md.name[len("PPW3-2025-2026.") : -len(".md")]
        diff_stem = diff.name[len("PPW3-2025-2026.") : -len(".diff.md")]
        assert md_stem == diff_stem
        assert md_stem and md_stem[0].isdigit()  # YYYYMMDD-... sortable


class TestStagingFormatterDiff:
    def test_writes_diff_via_three_way_diff(self, monkeypatch, tmp_path):
        """N11.6 builds aggregated source/new rows + cert rows, calls the 3-way diff
        builders, and writes <EVENT>.<ts>.diff.md with a confidence histogram."""
        from python.pipeline.plugins.staging_formatter import StagingFormatter
        from python.tests.test_pipeline_plugins import _ingest

        b1 = _ingest(monkeypatch)
        ctx = _event_ctx([b1.report], event=b1.get("event"))
        svc = _formatter_svc(tmp_path)
        StagingFormatter().run(ctx, svc)

        svc.db.fetch_cert_rows_for_event.assert_called_once_with("PPW3-2025-2026")
        diff = list(tmp_path.glob("*.diff.md"))[0].read_text()
        assert "3-way diff" in diff
        assert "Match confidence distribution" in diff

    @pytest.mark.parametrize(
        ("md_target", "files"), [("none", 0), ("storage", 0), ("local", 1), ("both", 1)]
    )
    def test_diff_file_only_where_a_local_file_is_wanted(
        self, monkeypatch, tmp_path, md_target, files
    ):
        """N11.8 (ADR-119 G19 B) the diff names fencers, so its file is written only
        for md_target local or both, as the ingest passes it with no staging_dir
        (the project's doc/staging). Telegram still gets the rendered diff."""
        from python.pipeline import three_way_diff
        from python.pipeline.core.contract import Services
        from python.pipeline.plugins import staging_formatter
        from python.pipeline.plugins.staging_formatter import StagingFormatter
        from python.tests.test_pipeline_plugins import _ingest

        b1 = _ingest(monkeypatch)
        ctx = _event_ctx([b1.report], event=b1.get("event"))
        svc = _formatter_svc(tmp_path)
        monkeypatch.setattr(three_way_diff, "_project_root", lambda: tmp_path)
        monkeypatch.setattr(staging_formatter, "write_for_event", MagicMock())
        StagingFormatter().run(ctx, Services(db=svc.db, config={"md_target": md_target}))

        assert len(list(tmp_path.rglob("*.diff.md"))) == files
        assert "3-way diff" in ctx.data["_rendered_diff"]


# ===========================================================================
# N11.7 — the CLI fires ONE event-scoped POST_COMMIT seeded with all reports
# ===========================================================================


class TestEventScopedFire:
    def test_fire_seeds_bracket_reports_and_runs_post_commit(self):
        """N11.7 _fire_staging_report seeds `_bracket_reports` (one per bracket) +
        `event` and runs POST_COMMIT once with react=False (no re-fire)."""
        from python.pipeline import ingest_cli
        from python.pipeline.core.contract import Context
        from python.pipeline.engine.flows import Flow

        b1, b2 = Context(), Context()
        b1.add_report("COMMIT", plugin="Commit", n=1)
        b2.add_report("COMMIT", plugin="Commit", n=2)
        event = {"id_event": 7, "txt_code": "PPW3-2025-2026"}

        seen = {}

        def fake_run_flow(params, ctx=None, svc=None, **kw):
            seen["flow"] = params.flow
            seen["react"] = kw.get("react")
            assert ctx is not None
            seen["bracket_reports"] = ctx.get("_bracket_reports")
            return ctx

        with patch("python.pipeline.run.run_flow", side_effect=fake_run_flow):
            ingest_cli._fire_staging_report(event, [b1, b2], db=MagicMock())

        assert seen["flow"] == Flow.POST_COMMIT
        assert seen["react"] is False
        assert seen["bracket_reports"] == [b1.report, b2.report]

    def test_no_fire_when_no_contexts(self):
        """N11.7 nothing committed -> no staging fire."""
        from python.pipeline import ingest_cli

        with patch("python.pipeline.run.run_flow") as rf:
            out = ingest_cli._fire_staging_report({"id_event": 1}, [], db=MagicMock())
        assert out is None
        rf.assert_not_called()

    def test_ingest_from_url_fires_staging_once(self):
        """N11.7 ingest_event_from_url fires exactly one event-scoped staging report
        after the bracket loop, carrying the schedule skips."""
        from python.pipeline import ingest_cli

        db = MagicMock()
        # ADR-103: the engine these fixtures assume, so Commit files brackets
        # with the classic PER_CATEGORY_RENUMBER module.
        db.get_type_engine.return_value = "EVF_CLASSIC_V1_2025_2026"
        db.find_event_by_code.return_value = {
            "id_event": 1,
            "txt_code": "PPW3-2025-2026",
            "url_event": "https://www.fencingtimelive.com/tournaments/eventSchedule/ABC",
            "dt_start": "2025-12-13",
        }

        class _Client:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get(self, url):
                r = MagicMock()
                r.raise_for_status = lambda: None
                r.text = "<sched/>"
                r.json = lambda: [
                    {"id": "f1", "name": "KOWALSKI Jan", "place": "1", "country": "POL"}
                ]
                return r

        fire = {}
        with (
            patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=_Client()),
            patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
            patch(
                "python.tools.scrape_ftl_event_urls.parse_event_schedule",
                return_value=(
                    [
                        {
                            "uuid": "U1",
                            "name": "Szpada Mężczyzn kat. 2",
                            "finished": True,
                            "day": None,
                        }
                    ],
                    [{"weapon": "FOIL", "name": "Floret kat. Veteran", "reason": "pool-only"}],
                ),
            ),
            patch(
                "python.pipeline.ingest_cli._run_parsed_through_flow",
                side_effect=lambda *a, **k: __import__(
                    "python.pipeline.core.contract", fromlist=["Context"]
                ).Context(),
            ),
            patch(
                "python.pipeline.ingest_cli._fire_staging_report",
                side_effect=lambda *a, **k: fire.update(args=a, kwargs=k),
            ),
        ):
            ingest_cli.ingest_event_from_url(
                event_code="PPW3-2025-2026", season_end_year=2026, db=db
            )

        assert "args" in fire  # fired exactly once
        assert fire["kwargs"].get("schedule_skips") == [
            {"weapon": "FOIL", "name": "Floret kat. Veteran", "reason": "pool-only"}
        ]


# ===========================================================================
# N12 — richness parity with the OLD staging .md
# ===========================================================================


class TestFragmentEnrichments:
    """N12.1 — the two thin fragments gain the fields the rich renderers need."""

    def test_pool_round_fragment_carries_name_reason_url_weapon(self, monkeypatch):
        """N12.1 (G3) DetectPoolRound emits name/reason/url/weapon on a POOL_ROUND."""
        from python.pipeline import stages
        from python.pipeline.core.contract import Context, Services
        from python.pipeline.ir import ParsedTournament, SourceKind
        from python.pipeline.plugins.bridge import ensure_pctx
        from python.pipeline.plugins.ingest import DetectPoolRound
        from python.pipeline.types import HaltError, HaltReason

        parsed = ParsedTournament(
            source_kind=SourceKind.FTL,
            results=[],
            weapon="FOIL",
            gender="M",
            tournament_name="Floret kat. Veteran",
            source_url="https://x/data/ABC",
        )
        ctx = Context()
        ensure_pctx(ctx, parsed=parsed, season_end_year=2026, event_code="PPW3-2025-2026")

        def boom(pctx, db):
            raise HaltError(HaltReason.POOL_ROUND_DETECTED, "10M/6F minority 38%")

        monkeypatch.setattr(stages, "s7_pool_round_check", boom)

        plugin = DetectPoolRound()
        ctx._begin(plugin)
        plugin.run(ctx, Services(db=MagicMock()))
        ctx._end()

        frag = [f for f in ctx.report if f.payload.get("check") == "pool_round"][0]
        assert frag.payload["is_pool_round"] is True
        assert frag.payload["weapon"] == "FOIL"
        assert frag.payload["name"] == "Floret kat. Veteran"
        assert frag.payload["url"] == "https://x/data/ABC"
        assert "minority" in frag.payload["reason"]

    def test_identity_fragment_has_alias_writebacks_and_created_near_miss(self, monkeypatch):
        """N12.1 (G4/G5) IDENTITY fragment carries `alias_writebacks` and each
        created fencer carries its fuzzy `near_miss` candidate (why not linked)."""
        from python.pipeline.ir import ParsedResult
        from python.tests.test_pipeline_plugins import _fencer, _ingest, _make_parsed

        # A brand-new domestic name with no good match → ResolveFencers creates it.
        parsed = _make_parsed(
            results=[
                ParsedResult(
                    source_row_id="t:1",
                    fencer_name="ZIMMERMAN Klaus",
                    place=1,
                    fencer_country="POL",
                )
            ],
            category_hint="V1",
        )
        ctx = _ingest(monkeypatch, parsed=parsed, fencer_db=[_fencer(101, "KOWALSKI", "Jan", 1980)])

        ident = _by_section(ctx)["IDENTITY"][0]
        assert "alias_writebacks" in ident.payload  # list (may be empty)
        assert len(ident.payload["created"]) == 1
        assert "near_miss" in ident.payload["created"][0]  # candidate or None


# --- helpers to build synthetic per-bracket reports -------------------------


def _frag(section, plugin="P", kind=None, **payload):
    from python.pipeline.core.contract import PluginKind, ReportFragment

    return ReportFragment(plugin, kind or PluginKind.TRANSFORM, section, payload)


def _bracket(
    weapon="EPEE",
    gender="M",
    category="V2",
    *,
    matches=None,
    created=None,
    reconciled=None,
    alias_writebacks=None,
    committed=None,
    pool_round=None,
    count=None,
):
    """One bracket's report (list of fragments)."""
    rep = [
        _frag(
            "SOURCE",
            weapon=weapon,
            gender=gender,
            category_hint=category,
            n_rows=len(matches or []),
        )
    ]
    rep.append(
        _frag(
            "IDENTITY",
            matches=matches or [],
            created=created or [],
            reconciled=reconciled or [],
            conflicts=[],
            alias_writebacks=alias_writebacks or [],
        )
    )
    if count is not None:
        rep.append(
            _frag(
                "VALIDATION",
                check="count",
                below_min=count.get("below_min", False),
                count_mismatch=count.get("count_mismatch", False),
            )
        )
    if pool_round is not None:
        rep.append(
            _frag(
                "VALIDATION",
                check="pool_round",
                is_pool_round=True,
                name=pool_round["name"],
                reason=pool_round["reason"],
                url=pool_round["url"],
                weapon=weapon,
            )
        )
    else:
        rep.append(_frag("VALIDATION", check="pool_round", is_pool_round=False))
    if committed is not None:
        rep.append(_frag("COMMIT", **committed))
    return rep


def _run_formatter(
    bracket_reports,
    tmp_path,
    *,
    event=None,
    schedule_skips=None,
    event_meta=None,
    live_rows=None,
    fencer_db=None,
    source_decisions=None,
    cert_rows=None,
):
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.plugins.staging_formatter import StagingFormatter

    ctx = Context()
    ctx.data["_bracket_reports"] = bracket_reports
    ctx.data["event"] = event or {"id_event": 66, "txt_code": "PPW3-2025-2026"}
    if schedule_skips is not None:
        ctx.data["_schedule_skips"] = schedule_skips
    if source_decisions is not None:
        ctx.data["_source_decisions"] = source_decisions
    db = MagicMock()
    # ADR-103: the engine these fixtures assume, so Commit files brackets
    # with the classic PER_CATEGORY_RENUMBER module.
    db.get_type_engine.return_value = "EVF_CLASSIC_V1_2025_2026"
    db.fetch_cert_rows_for_event.return_value = cert_rows or []
    db.fetch_fencer_db.return_value = fencer_db or []
    svc = Services(db=db, config={"staging_dir": str(tmp_path)})
    with (
        patch(
            "python.pipeline.plugins.staging_formatter._fetch_event_meta",
            return_value=event_meta or {"_full_row": {}, "urls": []},
        ),
        patch(
            "python.pipeline.plugins.staging_formatter._live_tournament_rows",
            return_value=live_rows or [],
        ),
    ):
        StagingFormatter().run(ctx, svc)
    md = [p for p in tmp_path.glob("*.md") if not p.name.endswith(".diff.md")][0].read_text()
    return md


class TestRichSections:
    def test_g1_header_dumps_full_event_row_and_urls(self, tmp_path):
        """N12.2 (G1) header dumps every populated tbl_event field + URL slots."""
        meta = {
            "_full_row": {
                "txt_code": "PPW3-2025-2026",
                "txt_name": "III PPW",
                "txt_location": "Warszawa",
                "enum_status": "COMPLETED",
                "num_entry_fee": 250,
                "url_invitation": "https://inv",
            },
            "urls": [(1, "https://fencingtimelive.com/eventSchedule/ABC")],
        }
        md = _run_formatter([_bracket()], tmp_path, event_meta=meta)
        assert "txt_location" in md and "Warszawa" in md
        assert "enum_status" in md and "COMPLETED" in md
        assert "num_entry_fee" in md and "250" in md
        assert "https://fencingtimelive.com/eventSchedule/ABC" in md  # url slot

    def test_g2_committed_distinct_with_code_url_joint_totals(self, tmp_path):
        """N12.3 (G2) committed tournaments from live rows: code/url/joint/totals, deduped."""
        live = [
            {
                "id_tournament": 1,
                "txt_code": "PPW3-V2-M-EPEE-2025-2026",
                "enum_age_category": "V2",
                "enum_weapon": "EPEE",
                "enum_gender": "M",
                "dt_tournament": "2025-12-13",
                "url_results": "https://r/1",
                "bool_joint_pool_split": True,
                "int_participant_count": 19,
            },
            {
                "id_tournament": 2,
                "txt_code": "PPW3-V3-M-EPEE-2025-2026",
                "enum_age_category": "V3",
                "enum_weapon": "EPEE",
                "enum_gender": "M",
                "dt_tournament": "2025-12-13",
                "url_results": "https://r/2",
                "bool_joint_pool_split": False,
                "int_participant_count": 8,
            },
        ]
        md = _run_formatter([_bracket()], tmp_path, live_rows=live)
        assert "PPW3-V2-M-EPEE-2025-2026" in md and "https://r/1" in md
        assert "2 tournaments" in md and "27 results" in md  # totals 19+8
        assert md.count("PPW3-V2-M-EPEE-2025-2026") == 1  # deduped

    def test_g3_omitted_table_no_noise_no_standing_count(self, tmp_path):
        """N12.4 (G3) omitted brackets table; no pool_round:no noise; no standing per-weapon table."""
        b_ok = _bracket("EPEE", "M", "V2", committed={"skipped": False, "tournaments": []})
        b_pool = _bracket(
            "FOIL",
            "M",
            "COMB",
            pool_round={
                "name": "Floret kat. Veteran",
                "reason": "10M/6F minority 38%",
                "url": "https://d/FOIL",
            },
        )
        md = _run_formatter(
            [b_ok, b_pool],
            tmp_path,
            schedule_skips=[
                {"weapon": "EPEE", "name": "Turniej Amatorów", "reason": "amateur skip"}
            ],
        )
        assert "Floret kat. Veteran" in md and "https://d/FOIL" in md and "minority" in md
        assert "Turniej Amatorów" in md
        assert "pool_round: no" not in md
        assert "Per-weapon pool-round count" not in md

    def test_g4_matching_paths_quality_nullby_table(self, tmp_path):
        """N12.5 (G4) matching: method + name-resolution + BY-quality + NULL-BY table (bracket+place)."""
        matches = [
            {
                "scraped_name": "KOWALSKI Jan",
                "id_fencer": 101,
                "place": 1,
                "method": "AUTO_MATCHED",
                "confidence": 100.0,
                "governed_birth_year": 1980,
            },
            {
                "scraped_name": "NOWAK Adam",
                "id_fencer": 102,
                "place": 2,
                "method": "AUTO_MATCHED",
                "confidence": 95.0,
                "governed_birth_year": None,
            },
        ]
        fdb = [
            {
                "id_fencer": 101,
                "txt_surname": "KOWALSKI",
                "txt_first_name": "Jan",
                "int_birth_year": 1980,
                "bool_birth_year_estimated": False,
                "json_name_aliases": [],
            },
            {
                "id_fencer": 102,
                "txt_surname": "NOWAK",
                "txt_first_name": "Adam",
                "int_birth_year": None,
                "bool_birth_year_estimated": False,
                "json_name_aliases": [],
            },
        ]
        md = _run_formatter([_bracket("EPEE", "M", "V2", matches=matches)], tmp_path, fencer_db=fdb)
        assert "By method" in md and "AUTO_MATCHED" in md
        assert "MISSING" in md or "NULL" in md  # BY-quality bucket
        assert "NOWAK Adam" in md  # the NULL-BY fencer listed
        assert "EPEE" in md and "/M/V2" in md or "V2" in md  # bracket context present

    def test_g5_created_with_near_miss(self, tmp_path):
        """N12.6 (G5) created fencer shows its fuzzy near-miss candidate."""
        created = [
            {
                "scraped_name": "ZIMMERMAN Klaus",
                "nationality": "GER",
                "vcat": "V1",
                "birth_year": 1981,
                "estimated": True,
                "near_miss": {"id_fencer": 101, "name": "ZIMMERMANN Klaus", "confidence": 78.0},
            }
        ]
        md = _run_formatter([_bracket(matches=[], created=created)], tmp_path)
        assert "ZIMMERMAN Klaus" in md
        assert "ZIMMERMANN Klaus" in md and "78" in md  # near-miss candidate + score

    def test_g6_reconciled_columns(self, tmp_path):
        """N12.6 (G6) reconciled: Fencer/BY/BY-status/status-reason."""
        rec = [
            {
                "scraped_name": "POKRYWA Bartosz",
                "id_fencer": 221,
                "vcat": "V1",
                "old_birth_year": 1984,
                "new_birth_year": 1981,
                "was_confirmed": True,
            }
        ]
        md = _run_formatter([_bracket(reconciled=rec)], tmp_path)
        assert "POKRYWA Bartosz" in md and "1981" in md
        assert "estimated" in md.lower()
        assert "CONFIRMED" in md or "downgrad" in md.lower()  # status reason

    def test_g7_g8_g9_status_gaps_no_signoff(self, tmp_path):
        """N12.7 (G7/G8/G9) parse-status tally + reasons, automation-gaps, NO sign-off."""
        b_ok = _bracket(
            "EPEE",
            "M",
            "V2",
            committed={
                "skipped": False,
                "tournaments": [{"vcat": "V2", "id_tournament": 1, "n": 19}],
            },
        )
        b_pool = _bracket(
            "FOIL",
            "M",
            "COMB",
            pool_round={
                "name": "Floret kat. Veteran",
                "reason": "minority 38%",
                "url": "https://d/F",
            },
        )
        md = _run_formatter([b_ok, b_pool], tmp_path)
        assert "parse status" in md.lower() or "Bracket" in md
        assert "automation gap" in md.lower()  # G8 centerpiece
        assert "minority 38%" in md  # skip reason surfaced
        assert "Sign-off" not in md and "sign off" not in md.lower()
        assert "admin" in md.lower()  # footer admin URL


class TestSourceDecisionsRendering:
    """N13.5 — keep-rule decisions (dropped pools-only + duplicate set-aside) surface
    in the omitted + automation-gaps sections; the per-source category split renders."""

    def test_dropped_duplicate_and_split(self, tmp_path):
        from python.pipeline.core.contract import Context, Services
        from python.pipeline.plugins.staging_formatter import StagingFormatter

        rep = [
            _frag(
                "SOURCE",
                plugin="ParseSource",
                weapon="EPEE",
                gender="M",
                category_hint=None,
                n_rows=2,
                tournament_name="Szpada kat. 0-1",
                season_end_year=2026,
            ),
            _frag(
                "IDENTITY",
                plugin="ResolveFencers",
                matches=[
                    {
                        "scraped_name": "A A",
                        "id_fencer": 1,
                        "place": 1,
                        "method": "AUTO_MATCHED",
                        "confidence": 100.0,
                        "governed_birth_year": 1990,
                    },
                    {
                        "scraped_name": "B B",
                        "id_fencer": 2,
                        "place": 2,
                        "method": "AUTO_MATCHED",
                        "confidence": 100.0,
                        "governed_birth_year": 1980,
                    },
                ],
                created=[],
                reconciled=[],
                conflicts=[],
                alias_writebacks=[],
            ),
            _frag(
                "COMMIT",
                plugin="Commit",
                skipped=False,
                persisted=True,
                tournaments=[
                    {"vcat": "V0", "id_tournament": 1, "n": 1},
                    {"vcat": "V1", "id_tournament": 2, "n": 1},
                ],
                held=[],
            ),
        ]
        source_decisions = [
            {
                "name": "kat. Veteran",
                "url": "u_vet",
                "weapon": "EPEE",
                "gender": "M",
                "status": "dropped",
                "reason": "pools-only (no DE)",
                "count": 76,
                "categories": ["V0", "V1"],
                "duplicate_of": [],
            },
            {
                "name": "Men's Épée",
                "url": "u_men",
                "weapon": "EPEE",
                "gender": "M",
                "status": "skipped",
                "reason": "duplicate — categories owned by a kept source",
                "count": 18,
                "categories": ["V0"],
                "duplicate_of": [{"category": "V0", "kept": "kat. 0"}],
            },
        ]
        ctx = Context()
        ctx.data["_bracket_reports"] = [rep]
        ctx.data["event"] = {"id_event": 7, "txt_code": "PPW3-2025-2026"}
        ctx.data["_source_decisions"] = source_decisions
        db = MagicMock()
        # ADR-103: the engine these fixtures assume, so Commit files brackets
        # with the classic PER_CATEGORY_RENUMBER module.
        db.get_type_engine.return_value = "EVF_CLASSIC_V1_2025_2026"
        db.fetch_cert_rows_for_event.return_value = []
        db.fetch_fencer_db.return_value = []
        svc = Services(db=db, config={"staging_dir": str(tmp_path)})
        with (
            patch(
                "python.pipeline.plugins.staging_formatter._fetch_event_meta",
                return_value={"_full_row": {}, "urls": []},
            ),
            patch(
                "python.pipeline.plugins.staging_formatter._live_tournament_rows", return_value=[]
            ),
        ):
            StagingFormatter().run(ctx, svc)

        md = [p for p in tmp_path.glob("*.md") if not p.name.endswith(".diff.md")][0].read_text()
        # dropped pools-only + duplicate set-aside in the omitted section
        assert "kat. Veteran" in md and "pools-only" in md
        assert "Men's Épée" in md and "V0→kat. 0" in md
        # automation-gaps flag
        assert "duplicate source(s) set aside" in md
        # per-source category split with fencers + BY
        assert "Category split per source listing" in md
        assert "Szpada kat. 0-1" in md and "A A (1990)" in md and "B B (1980)" in md


# ===========================================================================
# STG.INTL / STG.DIFF.03 — the report of an international event (F9, F10 of
# doc/plans/fixes-after-munich-trial-staging-report-ophardt-reader-tools-2026-12-05.html)
# ===========================================================================

MUNICH = "PEW4fs-2026-2027"
OPHARDT_EVENT = "https://www.fencingworldwide.com/en/34654-2026/tournament/"
FTL_RESULT = "https://www.fencingtimelive.com/events/results/" + "AB" * 16


def _ophardt(cid: int) -> str:
    return f"https://www.fencingworldwide.com/en/{cid}-2026/results/"


def _match(name, id_fencer, place, *, by=None):
    """One match as ResolveFencers reports it. A match of the international
    route has no governed birth year: the category is the source bracket's."""
    return {
        "scraped_name": name,
        "id_fencer": id_fencer,
        "place": place,
        "method": "AUTO_MATCHED",
        "confidence": 100.0,
        "governed_birth_year": by,
    }


def _source_bracket(title, weapon, gender, category, cid, n, matches=()):
    """The report of one international source bracket of `n` fencers. With no
    match it is a source bracket with no fencer of ours: Commit skips it."""
    return [
        _frag(
            "SOURCE",
            weapon=weapon,
            gender=gender,
            category_hint=category,
            n_rows=n,
            tournament_name=title,
            source_url=_ophardt(cid),
            season_end_year=2027,
        ),
        _frag(
            "IDENTITY",
            matches=list(matches),
            created=[],
            reconciled=[],
            conflicts=[],
            alias_writebacks=[],
        ),
        _frag("VALIDATION", check="count", below_min=not matches, count_mismatch=False),
        _frag("VALIDATION", check="pool_round", is_pool_round=False),
        _frag(
            "COMMIT",
            skipped=not matches,
            dropped=[] if matches else ["0<1 participants"],
            tournaments=[{"vcat": category, "id_tournament": cid, "n": n}] if matches else [],
        ),
    ]


def _decision(title, weapon, gender, category, cid, n, *, status="committed", reason=""):
    return {
        "name": title,
        "url": _ophardt(cid),
        "weapon": weapon,
        "gender": gender,
        "categories": [category],
        "count": n,
        "status": status,
        "reason": reason,
        "committed_categories": [category] if status == "committed" else [],
        "duplicate_of": [],
    }


def _live(code, category, weapon, gender, n, url):
    return {
        "id_tournament": 1,
        "txt_code": code,
        "enum_age_category": category,
        "enum_weapon": weapon,
        "enum_gender": gender,
        "dt_tournament": "2026-11-29",
        "url_results": url,
        "bool_joint_pool_split": False,
        "int_participant_count": n,
    }


FOIL_V2 = ("Foil Men's O50", "FOIL", "M", "V2", 903540, 33)
SABRE_V2 = ("Sabre Men's O50", "SABRE", "M", "V2", 912306, 27)
FOIL_F_V1 = ("Foil Women's O40", "FOIL", "F", "V1", 903535, 15)


def _munich(tmp_path, *, extra_decisions=(), event_meta=None, cert_rows=None):
    """The report and the diff of an event with three Ophardt source brackets:
    two with fencers of ours (each has a row with place 3), one with none."""
    foil = [_match("KOWALSKI Jan", 80, 3), _match("NOWAK Adam", 208, 14)]
    sabre = [_match("WISNIEWSKI Piotr", 370, 3), _match("NOWAK Adam", 208, 5)]
    md = _run_formatter(
        [
            _source_bracket(*FOIL_V2, matches=foil),
            _source_bracket(*SABRE_V2, matches=sabre),
            _source_bracket(*FOIL_F_V1),
        ],
        tmp_path,
        event={"id_event": 84, "txt_code": MUNICH},
        event_meta=event_meta,
        live_rows=[
            _live("PEW4fs-V2-M-FOIL-2026-2027", "V2", "FOIL", "M", 33, _ophardt(903540)),
            _live("PEW4fs-V2-M-SABRE-2026-2027", "V2", "SABRE", "M", 27, _ophardt(912306)),
        ],
        fencer_db=[
            {"id_fencer": 80, "int_birth_year": 1970},
            {"id_fencer": 208, "int_birth_year": 1968},
            {"id_fencer": 370, "int_birth_year": 1975},
        ],
        source_decisions=[
            _decision(*FOIL_V2),
            _decision(*SABRE_V2),
            _decision(*FOIL_F_V1, status="dropped", reason="no fencer of ours"),
            *extra_decisions,
        ],
        cert_rows=cert_rows,
    )
    diff = list(tmp_path.glob("*.diff.md"))[0].read_text()
    return md, diff


def _section(md: str, heading: str) -> str:
    """One section of the report: from its heading to the next heading of its level."""
    start = md.index(f"## {heading}")
    end = md.find("\n## ", start + 1)
    return md[start : end if end != -1 else len(md)]


class TestInternationalReport:
    def test_STG_INTL_01_the_head_line_counts_the_stored_results_and_names_the_source(
        self, tmp_path
    ):
        md, _ = _munich(tmp_path)
        committed = _section(md, "Committed tournaments")
        assert (
            "**2 tournaments, 4 results stored (60 fencers in the source brackets).**" in committed
        )
        head = "| Code | V-cat | Wpn | Gen | Date | Joint | N (source) | Stored | Results URL"
        assert head in committed
        assert "| `PEW4fs-V2-M-FOIL-2026-2027` | V2 | FOIL | M | 2026-11-29 |  | 33 | 2 |" in md
        assert "| `PEW4fs-V2-M-SABRE-2026-2027` | V2 | SABRE | M | 2026-11-29 |  | 27 | 2 |" in md

    def test_STG_INTL_02_an_spws_event_keeps_its_head_line_and_the_column_results(self, tmp_path):
        live = [
            _live("PPW3-V2-M-EPEE-2025-2026", "V2", "EPEE", "M", 19, "https://r/1"),
            _live("PPW3-V3-M-EPEE-2025-2026", "V3", "EPEE", "M", 8, "https://r/2"),
        ]
        md = _run_formatter([_bracket()], tmp_path, live_rows=live)
        committed = _section(md, "Committed tournaments")
        assert "**2 tournaments, 27 results.**" in committed
        assert (
            "| Code | V-cat | Wpn | Gen | Date | Joint | Results | Results URL (url_results) |"
            in committed
        )
        assert "| `PPW3-V2-M-EPEE-2025-2026` | V2 | EPEE | M | 2026-11-29 |  | 19 |" in committed
        assert "stored" not in committed and "N (source)" not in committed

    def test_STG_INTL_03_a_source_bracket_with_no_fencer_of_ours_gives_no_gap_line(self, tmp_path):
        """D1 A: such a source bracket needs nothing. It stays in the section of
        the omitted rounds and in the international section."""
        md, _ = _munich(tmp_path)
        gaps = _section(md, "Detected automation gaps")
        assert "pools-only" not in gaps
        assert "below the minimum participant count" not in gaps
        omitted = _section(md, "Rounds present but omitted from scoring")
        assert "| FOIL | Foil Women's O40 | no fencer of ours | n=15 |" in omitted

    def test_STG_INTL_03_a_real_pools_only_round_and_a_small_spws_bracket_keep_their_lines(
        self, tmp_path
    ):
        from python.pipeline.international_sources import POOL_ROUND

        pools = _decision(
            "Foil Men's O40 O50", "FOIL", "M", "V1", 903999, 48, status="dropped", reason=POOL_ROUND
        )
        md, _ = _munich(tmp_path, extra_decisions=[pools])
        gaps = _section(md, "Detected automation gaps")
        assert "**1 pools-only round(s) dropped**" in gaps
        assert "below the minimum participant count" not in gaps

        small = _bracket(count={"below_min": True}, committed={"skipped": True, "tournaments": []})
        spws = _run_formatter([small], tmp_path / "spws")
        assert "**1 bracket(s) below the minimum participant count**" in _section(
            spws, "Detected automation gaps"
        )

    def test_STG_INTL_04_the_split_shows_the_category_the_mark_and_the_birth_year(self, tmp_path):
        """The category is the source bracket's, and the birth year is the fencer
        table's: a match of the international route has no governed birth year."""
        md, _ = _munich(tmp_path)
        split = _section(md, "Category split per source listing")
        assert "| V2 | ✅ | KOWALSKI Jan (1970)<br>NOWAK Adam (1968) |" in split
        assert "| V2 | ✅ | WISNIEWSKI Piotr (1975)<br>NOWAK Adam (1968) |" in split
        assert "no birth year" not in split and "(—)" not in split

    def test_STG_INTL_05_each_source_link_has_the_name_of_its_results_engine(self, tmp_path):
        md, _ = _munich(tmp_path)
        assert "↗ FTL" not in md and "FTL source" not in md
        split = _section(md, "Category split per source listing")
        assert f"### Foil Men's O50 — FOIL·M — [↗ Ophardt]({_ophardt(903540)})" in split
        omitted = _section(md, "Rounds present but omitted from scoring")
        assert "| Weapon | Round | Reason | Stats | Source (click to validate) |" in omitted
        assert f"| n=15 | [↗ Ophardt]({_ophardt(903535)}) |" in omitted

        # An SPWS event: the links are links of FencingTimeLive.
        skip = {
            "weapon": "EPEE",
            "name": "Turniej Amatorów",
            "reason": "amateur",
            "url": FTL_RESULT,
        }
        spws = _run_formatter([_bracket()], tmp_path / "spws", schedule_skips=[skip])
        assert f"[↗ FencingTimeLive]({FTL_RESULT})" in spws

    def test_STG_INTL_05_a_skip_keeps_its_own_link_and_never_gets_a_link_of_a_second_engine(self):
        """F13: the display record of a skip had a FencingTimeLive link made from
        its key. For Ophardt the key is the results link itself."""
        from python.pipeline import ingest_cli
        from python.pipeline.international_sources import engine_label

        waits = {
            "uuid": _ophardt(903540),
            "name": "Foil Men's O50",
            "url": _ophardt(903540),
            "weapon": "FOIL",
            "reason": "seen once",
        }
        not_final = {"uuid": "AB" * 16, "name": "Men's Epee V2", "reason": "not final"}
        evf = {"uuid": "evf:412:EPEE:M:V2", "name": "EVF EPEE M V2", "url": None, "reason": "x"}
        records = ingest_cli._ingest_source_records([], [waits, not_final, evf])
        assert [r["url"] for r in records] == [_ophardt(903540), FTL_RESULT, None]

        assert engine_label(OPHARDT_EVENT) == engine_label(_ophardt(903540)) == "Ophardt"
        assert engine_label(FTL_RESULT) == "FencingTimeLive"
        assert engine_label("https://engarde-service.com/competition/evf/x/y") == "Engarde"
        assert engine_label("https://pzszerm.pl/wyniki/1") == "pzszerm.pl"
        assert engine_label(None) == "source"

    def test_STG_INTL_06_an_ophardt_event_has_no_notice_about_the_admin_button(self, tmp_path):
        """D3 B: the tool of the button reads an Ophardt tournament page (POPURL.OPH)."""
        meta = {"_full_row": {"txt_code": MUNICH}, "urls": [(1, OPHARDT_EVENT)]}
        md, _ = _munich(tmp_path, event_meta=meta)
        assert OPHARDT_EVENT in md
        assert "Ophardt event" not in md and "populate from event URL" not in md

    def test_STG_DIFF_03_the_formatter_gives_each_row_its_tournament(self, tmp_path):
        _, diff = _munich(tmp_path)
        assert "rows joined by tournament and place" in diff
        assert "| Tournament | Place | Source | CERT | New LOCAL |" in diff
        assert "| FOIL M V2 | 3 | KOWALSKI Jan | _(missing)_ | KOWALSKI Jan (id=80) |" in diff
        assert "| FOIL M V2 | 14 | NOWAK Adam |" in diff
        assert "| SABRE M V2 | 3 | WISNIEWSKI Piotr |" in diff
        assert "| SABRE M V2 | 5 | NOWAK Adam |" in diff
        assert "| new-corrects-cert | 4 |" in diff
        assert "| three-way-disagreement | 0 |" in diff

    def test_STG_DIFF_03_a_joint_spws_listing_gives_each_row_the_category_of_its_fencer(
        self, tmp_path
    ):
        """A listing of two categories is split by birth year: the tournament of
        a row is the category of its fencer."""
        joint = [
            _frag(
                "SOURCE",
                weapon="EPEE",
                gender="M",
                category_hint=None,
                n_rows=2,
                tournament_name="Szpada kat. 0-1",
                season_end_year=2026,
            ),
            _frag(
                "IDENTITY",
                matches=[_match("A A", 1, 1, by=1990), _match("B B", 2, 1, by=1980)],
                created=[],
                reconciled=[],
                conflicts=[],
                alias_writebacks=[],
            ),
        ]
        _run_formatter([joint], tmp_path)
        diff = list(tmp_path.glob("*.diff.md"))[0].read_text()
        assert "| EPEE M V0 | 1 | A A | _(missing)_ | A A (id=1) |" in diff
        assert "| EPEE M V1 | 1 | B B | _(missing)_ | B B (id=2) |" in diff


# ===========================================================================
# STG.DIFF.04 / STG.GAP / STG.INTL.07 — three findings of the build of release 1
# (D11 A, D12 A, D13 A of
# doc/plans/fixes-after-munich-trial-release-1-build-report-2026-12-05.html)
# ===========================================================================


def _skip(name, reason, *, weapon="EPEE", uuid="AB" * 16):
    """One skipped entry of a schedule, as a reader gives it."""
    return {"uuid": uuid, "name": name, "weapon": weapon, "reason": reason}


def _gaps_of(tmp_path, skips, rounds=()):
    """The gaps and the report of an event. The source records come from the
    code of the route: the keep rule, then the builder of the source records."""
    from python.pipeline import ingest_cli

    decisions = ingest_cli._resolve_sources(list(rounds))
    records = ingest_cli._ingest_source_records(decisions, skips)
    md = _run_formatter([_bracket()], tmp_path, schedule_skips=skips, source_decisions=records)
    return _section(md, "Detected automation gaps"), md


class TestCertReferenceNote:
    def test_STG_DIFF_04_the_diff_says_that_the_cert_reference_holds_no_row_of_the_event(
        self, tmp_path
    ):
        """D11 A: with no row in the reference, each row of the run is in the
        bucket new-corrects-cert. One note line says that it names no correction."""
        from python.pipeline.plugins.staging_formatter import NO_CERT_REFERENCE

        _, diff = _munich(tmp_path)
        assert "holds no row of this event" in NO_CERT_REFERENCE
        assert "no correction" in NO_CERT_REFERENCE
        assert diff.count(f"> {NO_CERT_REFERENCE}\n") == 1
        assert "| new-corrects-cert | 4 |" in diff
        assert "| Tournament | Place | Source | CERT | New LOCAL |" in diff

    def test_STG_DIFF_04_a_reference_with_a_row_of_the_event_gets_no_such_note(self, tmp_path):
        from python.pipeline.plugins.staging_formatter import NO_CERT_REFERENCE

        cert = [{"place": 3, "fencer_name": "KOWALSKI Jan", "id_fencer": 80}]
        _, diff = _munich(tmp_path, cert_rows=cert)
        assert NO_CERT_REFERENCE not in diff
        assert "rows joined by tournament and place" in diff


class TestGapLines:
    def test_STG_GAP_01_a_skipped_entry_that_is_no_pool_round_is_no_pools_only_round(
        self, tmp_path
    ):
        """D12 A: a team event, an amateur event and a weapon of a second event
        stay in the line of the schedule-level skips and in the omitted rounds."""
        from python.pipeline.international_sources import OTHER_WEAPON
        from python.tools.scrape_ftl_event_urls import _skip_reason

        skips = [
            _skip("Team Epee Men", _skip_reason("Team Epee Men")),
            _skip("Szabla AMATOR", _skip_reason("Szabla AMATOR"), weapon="SABRE", uuid="CD" * 16),
            _skip("Foil Men's O50", OTHER_WEAPON, weapon="FOIL", uuid="EF" * 16),
        ]
        assert all(s["reason"] for s in skips)
        gaps, md = _gaps_of(tmp_path, skips)
        assert "pools-only" not in gaps
        assert "**3 schedule-level skip(s)**" in gaps
        omitted = _section(md, "Rounds present but omitted from scoring")
        for s in skips:
            assert f"| {s['name']} | {s['reason']} |" in omitted

    def test_STG_GAP_02_each_pool_round_is_in_the_line_of_the_pools_only_rounds(self, tmp_path):
        """The reason of a pool round comes from the keep rule, from the name of
        a schedule entry, or from the international reader."""
        from python.pipeline.international_sources import POOL_ROUND
        from python.tools.scrape_ftl_event_urls import _skip_reason

        no_de = {
            "name": "Szpada M kat. 2",
            "uuid": "11" * 16,
            "url": "https://r/1",
            "weapon": "EPEE",
            "gender": "M",
            "cats": ["V2"],
            "count": 12,
            "has_de": False,
        }
        skips = [
            _skip("ELIMINACJE Szpada M", _skip_reason("ELIMINACJE Szpada M")),
            _skip("Szpada Mikst", _skip_reason("Szpada Mikst"), uuid="CD" * 16),
            _skip("Foil Men's O40 O50", POOL_ROUND, weapon="FOIL", uuid="EF" * 16),
            _skip("Team Epee Men", _skip_reason("Team Epee Men"), uuid="12" * 16),
        ]
        assert all(s["reason"] for s in skips)
        gaps, _ = _gaps_of(tmp_path, skips, rounds=[no_de])
        assert "**4 pools-only round(s) dropped**" in gaps
        assert "**4 schedule-level skip(s)**" in gaps


class TestParseStatusOfAnInternationalEvent:
    def test_STG_INTL_07_the_parse_status_has_one_line_for_the_brackets_with_no_fencer_of_ours(
        self, tmp_path
    ):
        """D13 A: such a source bracket is not skipped and not faulted. It gets
        its own count and no reason line."""
        md, _ = _munich(tmp_path)
        status = _section(md, "Bracket parse status")
        assert "- ✅ clean (committed): **2**" in status
        assert "- ⊘ skipped / faulted: **0**" in status
        assert "- ➖ no fencer of ours: **1**" in status
        assert "Reasons" not in status
        assert "0<1 participants" not in status

    def test_STG_INTL_07_an_spws_bracket_below_the_minimum_keeps_its_reason_line(self, tmp_path):
        small = _bracket(
            count={"below_min": True},
            committed={"skipped": True, "dropped": ["0<1 participants"], "tournaments": []},
        )
        status = _section(_run_formatter([small], tmp_path), "Bracket parse status")
        assert "- ⊘ skipped / faulted: **1**" in status
        assert "dropped ['0<1 participants']" in status
        assert "no fencer of ours" not in status

    def test_STG_INTL_07_a_source_bracket_with_a_pending_row_keeps_its_exception_line(
        self, tmp_path
    ):
        """A PENDING row counts as a participant, and Commit refuses it
        (ADR-106 §1). That source bracket needs a person."""
        pending = {**_match("NOWAK Adam", None, 7), "method": "PENDING"}
        no_commit = _source_bracket(*FOIL_F_V1, matches=[pending])[:-1]
        md = _run_formatter([no_commit], tmp_path, event={"id_event": 84, "txt_code": MUNICH})
        status = _section(md, "Bracket parse status")
        assert "- 🔥 exception (no commit): **1**" in status
        assert "did not reach Commit" in status
        assert "no fencer of ours" not in status
