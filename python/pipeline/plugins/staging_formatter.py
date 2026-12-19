"""StagingFormatter — the terminal shaper of the staging report (ADR-075).

Option B: every plugin serializes its own fragment to the `report` channel as it
runs; this ONE plugin shapes the accumulated fragments into the per-event files:

  - `doc/staging/<EVENT>.<ts>.md`       — the **automation report** (G9 framing):
    the gaps the fully-automated pipeline detected that may need admin intervention
    (the pipeline already committed — ADR-074, no sign-off, no gate).
  - `doc/staging/<EVENT>.<ts>.diff.md`  — the 3-way diff (Source/CERT/New LOCAL).

Richness parity with the OLD pipeline's `.md` is reached by (a) **reusing the OLD
pure DB-reader helpers** (`_fetch_event_meta`, `_live_tournament_rows`,
`_check_pool_round_count`, `_classify_alias_pair`) for live/reference data, and
(b) iterating **per bracket** (each `report` in `_bracket_reports` is one bracket)
so bracket context attaches to matches/faults/counts. The legacy pctx is NOT used.

It is the ONLY plugin that touches the filesystem, runs at EVENT scope only (the
CLI seeds `_bracket_reports`), and is informational/post-commit.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from python.pipeline.core.contract import Context, PluginKind, Services
from python.pipeline.md_writer import (
    write_for_event,  # module-level (N15: md_target routing + test patch seam)
)
from python.pipeline.plugins.base import BasePlugin

# Reused OLD pure helpers (DB-read / pure — no pctx). Imported at call sites in
# tests via this module's namespace, so they are referenced as module globals.
from python.tools.phase5_runner import (  # noqa: E402
    _check_pool_round_count,
    _classify_alias_pair,
    _fetch_event_meta,
    _live_tournament_rows,
)


class Section:
    SOURCE = "SOURCE"
    EVENT = "EVENT"
    IDENTITY = "IDENTITY"
    STRUCTURE = "STRUCTURE"
    VALIDATION = "VALIDATION"
    COMMIT = "COMMIT"
    REACTION = "REACTION"


ADMIN_URL = "http://localhost:5173/?admin=1"


def _utc_stamp() -> str:
    """Sortable, colon-free UTC stamp: YYYYMMDD-HHMMSSZ (lexical == chronological)."""
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _norm(s) -> str:
    return (s or "").strip().casefold()


def _is_stored(mm) -> bool:
    """A match that the run stores: it names a fencer, and it is not EXCLUDED
    or PENDING (the rule of the international section, ADR-106 §1)."""
    from python.pipeline.international_report import NOT_STORED

    return mm.get("id_fencer") is not None and mm.get("method") not in NOT_STORED


def _no_fencer_of_ours(m, b) -> bool:
    """A source bracket of an international event of which the run stores no
    row (ADR-113). It needs nothing from a person, so the gaps do not count it
    (STG.INTL.03, D1 A)."""
    return bool(m["international"]) and not any(_is_stored(mm) for mm in b["matches"])


def _skipped_with_no_fencer(m, b) -> bool:
    """A source bracket of an international event whose commit was skipped with
    the count 0: no row resolved to one of our fencers. It is the rule of the
    route (`ingest_cli._no_fencer_of_ours`). A PENDING row counts as a
    participant, so its source bracket is not one of these (STG.INTL.07, D13 A)."""
    committed = b.get("committed") or {}
    return (
        bool(m["international"])
        and bool(committed.get("skipped"))
        and any(str(x).startswith("0<") for x in committed.get("dropped") or [])
    )


def _is_pool_round(reason) -> bool:
    """The reason of a pool round. The keep rule, the name of a schedule entry
    and the international reader each name the pool in the reason. A team
    event, a weapon of a second event and each other reason do not
    (STG.GAP.01-02, D12 A)."""
    return "pool" in (reason or "").casefold()


# D11 A: the CERT reference with no row of the event. The column CERT of the
# diff reads the schema `cert_ref` (STG.DIFF.04).
NO_CERT_REFERENCE = (
    "The CERT reference (`cert_ref`) holds no row of this event. Thus the column CERT "
    "is empty, and each row of the run is in the bucket `new-corrects-cert`. "
    "That bucket names no correction of CERT here."
)


def _source_link(url) -> str:
    """The link to a source, with the name of its results engine (STG.INTL.05)."""
    from python.pipeline.international_sources import engine_label

    return f"[↗ {engine_label(url)}]({url})"


def _tournament_label(b, mm) -> str:
    """The tournament of one row of the diff (STG.DIFF.03): the weapon, the
    gender and the category of its source listing. A joint listing has no
    category of its own; its row has the category of the fencer."""
    category = b["category"]
    if category == "COMB":
        category = _vcat_of(mm.get("governed_birth_year"), b.get("season_end")) or "?"
    return f"{b['weapon']} {b['gender']} {category}"


# ---------------------------------------------------------------------------
# Per-bracket model — each report in `_bracket_reports` is ONE bracket.
# ---------------------------------------------------------------------------


def _bracket_model(report) -> dict:
    src, ident = {}, {}
    pool_round, count = None, None
    committed = None
    for f in report:
        p = f.payload
        if f.section == Section.SOURCE:
            src = p
        elif f.section == Section.IDENTITY:
            ident = p
        elif f.section == Section.COMMIT:
            committed = p
        elif f.section == Section.VALIDATION:
            if p.get("check") == "pool_round" and p.get("is_pool_round"):
                pool_round = p
            elif p.get("check") == "count":
                count = p
    weapon = src.get("weapon") or "?"
    gender = src.get("gender") or "?"
    category = src.get("category_hint") or "COMB"
    return {
        "label": f"{weapon}/{gender}/{category}",
        "weapon": weapon,
        "gender": gender,
        "category": category,
        "source_name": src.get("tournament_name"),
        "source_url": src.get("source_url"),
        "season_end": src.get("season_end_year"),
        "matches": ident.get("matches", []),
        "created": ident.get("created", []),
        "reconciled": ident.get("reconciled", []),
        "conflicts": ident.get("conflicts", []),
        "alias_writebacks": ident.get("alias_writebacks", []),
        # ADR-111: only the PZSz admission reports its skipped rows; None elsewhere.
        "pzsz_skipped": ident.get("skipped"),
        "committed": committed,
        "pool_round": pool_round,
        "count": count,
    }


# ---------------------------------------------------------------------------
# Section renderers — each takes the assembled model and returns markdown.
# ---------------------------------------------------------------------------

# tbl_event columns that are huge operational JSONB rendered in their own sections —
# never dump them into the human-readable event-header field table (N13.5).
_HEADER_SKIP = {"json_ingest_sources", "json_source_overrides"}


def _render_header(m) -> str:
    full = (m["event_meta"] or {}).get("_full_row") or {}
    lines = ["| Field | Value |", "|---|---|"]
    for k in sorted(full.keys()):
        v = full[k]
        if v is None or v == "" or v == [] or k in _HEADER_SKIP:
            continue
        lines.append(f"| `{k}` | {v} |")
    urls = (m["event_meta"] or {}).get("urls") or []
    if urls:
        lines += ["", f"**Source URL slots ({len(urls)}):**", ""]
        for slot, url in urls:
            lines.append(f"- slot {slot}: {url}")
    return "\n".join(lines) if len(lines) > 2 else "_No event metadata._"


def _render_automation_gaps(m) -> str:
    """G8 — the centerpiece: everything that may need admin intervention."""
    gaps: list[str] = []
    pr = m["pool_rounds"]
    if pr:
        gaps.append(
            f"- **{len(pr)} bracket(s) omitted as pool-rounds** — see *Brackets present "
            f"but omitted*: {', '.join(b.get('name') or b['weapon'] for b in pr)}"
        )
    if m["schedule_skips"]:
        gaps.append(
            f"- **{len(m['schedule_skips'])} schedule-level skip(s)** "
            f"(present on the event page, never ingested)."
        )
    set_aside = [d for d in m["source_decisions"] if d.get("status") == "skipped"]
    if set_aside:
        gaps.append(
            f"- **{len(set_aside)} duplicate source(s) set aside** — another round "
            f"already covers their categories; review + toggle in the accordion: "
            f"{', '.join(d.get('name', '?') for d in set_aside)}"
        )
    # The status dropped has more than one reason: a pool round, a source
    # bracket with no fencer of ours (ADR-113), a team event, a weapon of a
    # second event. The line counts a pool round only (STG.INTL.03, D1 A;
    # STG.GAP.01-02, D12 A).
    dropped = [
        d
        for d in m["source_decisions"]
        if d.get("status") == "dropped" and _is_pool_round(d.get("reason"))
    ]
    if dropped:
        gaps.append(
            f"- **{len(dropped)} pools-only round(s) dropped** (no DE — qualification phase)."
        )
    notes = m["weapon_notes"]
    if notes:
        gaps.append(
            f"- **{len(notes)} bracket(s) took the weapon their title names**, not the "
            "one the source declared (WPN.TITLE): "
            + "; ".join(f"{n['name']} — {n['note']}" for n in notes)
        )
    exceptions = [(b["name"], e) for b in m["source_exceptions"] for e in b["exceptions"]]
    if exceptions:
        gaps.append(
            f"- **Source exceptions: {len(exceptions)} row(s) whose source repeats the name "
            "in both name cells** (NAME.CELLS). Each is read by the readings of the whole "
            "name; exactly one fit is stored, anything else waits as PENDING: "
            + "; ".join(
                f'{name}, place {e.get("place")}: "{e.get("printed")}" read as '
                + " or ".join(e.get("readings") or ["nothing"])
                for name, e in exceptions
            )
        )
    disagreements = [(b["name"], d) for b in m["source_disagreements"] for d in b["disagreements"]]
    if disagreements:
        gaps.append(
            f"- **Source disagreements: {len(disagreements)}** — what a source states twice "
            "and disagrees on, or a bracket that does not add up; the reader's choice is "
            "unchanged (SRC.CONS): "
            + "; ".join(f"{name} — {d['kind']}: {d['detail']}" for name, d in disagreements)
        )
    dups = [c for c in m["created"] if c.get("near_miss") and (c["near_miss"].get("name"))]
    if dups:
        gaps.append(
            f"- **{len(dups)} newly-created fencer(s) have a close existing match** "
            f"(possible duplicate / missed link — see *New fencers created*)."
        )
    if m["null_by"]:
        gaps.append(
            f"- **{len(m['null_by'])} fencer(s) with NULL birth year** — V-cat undefined "
            f"(see *Fencer matching*)."
        )
    if m["estimated_by"]:
        gaps.append(
            f"- **{len(m['estimated_by'])} fencer(s) with an estimated birth year** "
            f"— V-cat may be wrong."
        )
    bad_aliases = [v for v in m["alias_verdicts"] if v["verdict"] == "❌"]
    if bad_aliases:
        gaps.append(
            f"- **{len(bad_aliases)} suspected wrong alias link(s)** "
            f"(different person? — see *Fencer matching → alias verdicts*)."
        )
    below = [
        b
        for b in m["brackets"]
        if (b.get("count") or {}).get("below_min") and not _no_fencer_of_ours(m, b)
    ]
    if below:
        gaps.append(f"- **{len(below)} bracket(s) below the minimum participant count** (dropped).")
    mism = [b for b in m["brackets"] if (b.get("count") or {}).get("count_mismatch")]
    if mism:
        gaps.append(
            f"- **{len(mism)} bracket(s) with a URL↔data count mismatch** (accepted, flag)."
        )
    to_check = _pzsz_rows_to_check(m["brackets"])
    if to_check:
        gaps.append(
            f"- **{len(to_check)} PZSz row(s) to check** — skipped, but the name is a fencer "
            "of ours (ADR-111; see the PZSz senior field below): "
            + "; ".join(
                f"{b.get('source_name') or b['label']}, place {s.get('place')}: "
                f"{s.get('scraped_name')} — {s.get('reason')} — "
                + ", ".join(
                    f"#{n.get('id_fencer')} born {n.get('birth_year') or '—'}"
                    for n in s["namesakes"]
                )
                for b, s in to_check
            )
        )
    if not gaps:
        return "_No automation gaps detected — nothing needs admin attention._"
    return (
        "These items the automation could not fully resolve. The event is **already committed**; "
        "fix any that matter in the admin UI and recompute self-heals.\n\n" + "\n".join(gaps)
    )


def _render_created(m) -> str:
    created = m["created"]
    if not created:
        return "_No new fencers created._"
    lines = [
        "| Name | Nat | V-cat | calc BY | flag | source | closest existing (why not linked) |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in created:
        by = c.get("birth_year")
        flag = (
            "🔴 missing" if by is None else ("🟡 estimated" if c.get("estimated") else "confirmed")
        )
        nm = c.get("near_miss") or {}
        near = (
            f"{nm.get('name')} (#{nm.get('id_fencer')}, conf {nm.get('confidence')})"
            if nm.get("name")
            else "_(no close match)_"
        )
        lines.append(
            f"| {c.get('scraped_name', '?')} | {c.get('nationality', '?')} "
            f"| {c.get('vcat') or '—'} | {by if by is not None else '—'} | {flag} "
            f"| FTL | {near} |"
        )
    return "\n".join(lines)


def _render_reconciled(m) -> str:
    rec = m["reconciled"]
    if not rec and not m["conflicts"]:
        return "_No birth-year reconciliations._"
    lines: list[str] = []
    if rec:
        lines += ["| Fencer | BY | BY status | status reason |", "|---|---:|---|---|"]
        for r in rec:
            anchor = r.get("anchor", "band midpoint")
            if anchor == "declared at registration":
                # DECL.RF.07: the fencer's own year, written confirmed.
                lines.append(
                    f"| {r.get('scraped_name', '?')} (#{r.get('id_fencer')}) "
                    f"| {r.get('new_birth_year')} | confirmed | declared at registration "
                    f"(old BY {r.get('old_birth_year')}), fits {r.get('vcat')} |"
                )
                continue
            reason = (
                f"conflicted with V-cat {r.get('vcat')} (old BY {r.get('old_birth_year')}) "
                f"→ reconciled to {r.get('vcat')} {anchor}"
                if anchor == "lower edge"
                else f"conflicted with V-cat {r.get('vcat')} (old BY {r.get('old_birth_year')}) "
                f"→ reconciled to {anchor}"
            )
            if r.get("was_confirmed"):
                reason += "; ⚠ was CONFIRMED → downgraded to estimated"
            lines.append(
                f"| {r.get('scraped_name', '?')} (#{r.get('id_fencer')}) "
                f"| {r.get('new_birth_year')} | estimated | {reason} |"
            )
    for c in m["conflicts"]:
        if c.get("reason") in ("namesakes_undecided", "category_gap"):
            # NAMESAKE.10: an identity the birth year could not decide waits for
            # a person; say why and who is on the roster.
            roster = ", ".join(
                f"#{n.get('id_fencer')} born {n.get('birth_year') or '?'}"
                for n in c.get("namesakes") or []
            )
            lines.append(
                f"- ⛔ waits: {c.get('scraped_name')} ({c.get('second_vcat') or 'no category'}): "
                f"{c.get('note')} — roster: {roster}"
            )
            continue
        who = c.get("scraped_name")
        if c.get("id_fencer") is not None:
            who = f"{who} (#{c.get('id_fencer')})"
        if c.get("reason") == "declared_vs_bracket":
            # DECL.RF.06: the entry list and the results disagree; neither year is taken.
            lines.append(
                f"- ⚠ conflict: {who} declared {c.get('declared_birth_year')} "
                f"({c.get('first_vcat')}) at registration but fenced {c.get('second_vcat')}; "
                "neither year taken"
            )
            continue
        lines.append(f"- ⚠ conflict: {who} {c.get('first_vcat')} vs {c.get('second_vcat')}")
    return "\n".join(lines)


def _render_matching(m) -> str:
    matches = m["matches_flat"]  # list of (match_dict, bracket_label)
    if not matches:
        return "_No matches._"
    by_id = m["fencer_by_id"]

    # By method
    by_method: dict[str, int] = {}
    for mm, _ in matches:
        by_method[mm.get("method", "?")] = by_method.get(mm.get("method", "?"), 0) + 1
    total = sum(1 for mm, _ in matches if mm.get("id_fencer") is not None)
    lines = [
        f"- **Total matches with id_fencer:** {total}",
        "",
        "### By method",
        "",
        "| Method | Count |",
        "|---|---:|",
    ]
    for k in sorted(by_method):
        lines.append(f"| `{k}` | {by_method[k]} |")

    # Name resolution paths
    alias_new = len(m["alias_writebacks"])
    alias_existing = 0
    for mm, _ in matches:
        f = by_id.get(mm.get("id_fencer"))
        if not f:
            continue
        aliases = [_norm(a) for a in (f.get("json_name_aliases") or [])]
        if _norm(mm.get("scraped_name")) in aliases:
            alias_existing += 1
    canonical = max(total - alias_new - alias_existing, 0)
    lines += [
        "",
        "### Name resolution",
        "",
        "| Path | Count |",
        "|---|---:|",
        f"| ✅ matched via canonical name | {canonical} |",
        f"| 🔗 matched via existing alias | {alias_existing} |",
        f"| 🆕 new alias would be added | {alias_new} |",
    ]

    # Alias verdicts
    if m["alias_verdicts"]:
        lines += [
            "",
            "**Alias verdicts:**",
            "",
            "| Verdict | Scraped | Resolved canonical | Reason |",
            "|---|---|---|---|",
        ]
        for v in m["alias_verdicts"]:
            lines.append(
                f"| {v['verdict']} | `{v['scraped']}` | {v['canonical']} | {v['reason']} |"
            )

    # Birth-year quality
    confirmed = est = missing = 0
    for mm, _ in matches:
        if mm.get("id_fencer") is None:
            continue
        f = by_id.get(mm.get("id_fencer")) or {}
        if f.get("int_birth_year") is None and mm.get("governed_birth_year") is None:
            missing += 1
        elif f.get("bool_birth_year_estimated"):
            est += 1
        else:
            confirmed += 1
    lines += [
        "",
        "### Birth-year quality",
        "",
        "| Path | Count |",
        "|---|---:|",
        f"| ✅ known + confirmed | {confirmed} |",
        f"| 🟡 estimated | {est} |",
        f"| 🚨 MISSING (NULL) — V-cat undefined | {missing} |",
    ]

    if m["null_by"]:
        lines += [
            "",
            "**🚨 Fencers with NULL birth year:**",
            "",
            "| Fencer | id_fencer | Bracket | Place |",
            "|---|---:|---|---:|",
        ]
        for r in m["null_by"]:
            lines.append(f"| {r['name']} | {r['id_fencer']} | {r['bracket']} | {r['place']} |")
    if m["estimated_by"]:
        lines += [
            "",
            "**🟡 Fencers with estimated birth year:**",
            "",
            "| Fencer | Estimated BY | Bracket | Place |",
            "|---|---:|---|---:|",
        ]
        for r in m["estimated_by"]:
            lines.append(f"| {r['name']} | {r['by']} | {r['bracket']} | {r['place']} |")
    return "\n".join(lines)


def _render_committed(m) -> str:
    rows = m["live_rows"]
    if not rows:
        return "_No committed tournaments found._"
    # Map each committed category → the FTL source round it came from. For a category
    # split out of a BRACKET this is the combined round's URL (so the operator can open
    # one link and validate the whole split against FTL). Built from the keep-rule's
    # source decisions; `url_results`/`txt_source_url_used` stay admin-managed (often blank).
    src_url: dict = {}
    for d in m["source_decisions"]:
        if d.get("status") != "committed" or not d.get("url"):
            continue
        for cat in d.get("committed_categories", []):
            src_url[(d.get("weapon"), d.get("gender"), cat)] = d["url"]

    total_results = sum(r.get("int_participant_count") or 0 for r in rows)
    # STG.INTL.01: int_participant_count of an international tournament is N of
    # its source bracket (ADR-105), not the stored results. The stored results
    # are the stored matches of the source bracket of that tournament.
    stored: dict = {}
    if m["international"]:
        for b in m["brackets"]:
            key = (b["weapon"], b["gender"], b["category"])
            stored[key] = stored.get(key, 0) + sum(1 for mm in b["matches"] if _is_stored(mm))
    # N14 (ADR-073): the link column is the value persisted to tbl_tournament.url_results.
    # A URL from this run's keep-rule (src_url) was (re)written; a URL only on the live
    # row (admin/XML/EVF) was preserved, not written. Count populated rows for a summary.
    populated = 0
    body: list[str] = []
    for r in rows:
        joint = "✓" if r.get("bool_joint_pool_split") else ""
        written = src_url.get(
            (r.get("enum_weapon"), r.get("enum_gender"), r.get("enum_age_category"))
        )
        url = written or r.get("url_results") or r.get("txt_source_url_used")
        if url:
            populated += 1
            link = f"[↗ results]({url})" + ("" if written else " _(preserved)_")
        else:
            link = ""
        kept = stored.get((r.get("enum_weapon"), r.get("enum_gender"), r.get("enum_age_category")))
        counts = f"| {r.get('int_participant_count', '?')} "
        if m["international"]:
            counts += f"| {'—' if kept is None else kept} "
        body.append(
            f"| `{r.get('txt_code', '?')}` | {r.get('enum_age_category', '?')} "
            f"| {r.get('enum_weapon', '?')} | {r.get('enum_gender', '?')} "
            f"| {r.get('dt_tournament', '?')} | {joint} "
            f"{counts}| {link} |"
        )
    urls = f"Tournament URLs populated: {populated}/{len(rows)} (web sources)."
    if m["international"]:
        lines = [
            f"**{len(rows)} tournaments, {sum(stored.values())} results stored "
            f"({total_results} fencers in the source brackets).** {urls}",
            "",
            "| Code | V-cat | Wpn | Gen | Date | Joint | N (source) | Stored "
            "| Results URL (url_results) |",
            "|---|---|---|---|---|---|---:|---:|---|",
        ]
    else:
        lines = [
            f"**{len(rows)} tournaments, {total_results} results.** {urls}",
            "",
            "| Code | V-cat | Wpn | Gen | Date | Joint | Results | Results URL (url_results) |",
            "|---|---|---|---|---|---|---:|---|",
        ]
    lines.extend(body)
    return "\n".join(lines)


def _render_omitted(m) -> str:
    """G3 / N13 — sources present on the event page but NOT scored: pools-only rounds
    (dropped), duplicate sources (set aside by the keep-rule), and schedule skips."""
    from python.pipeline.international_sources import skip_url

    rows = []
    seen = set()
    # N13 keep-rule decisions: dropped (pools-only) + skipped (duplicate) sources.
    for d in m["source_decisions"]:
        if d.get("status") in ("dropped", "skipped"):
            dup = d.get("duplicate_of") or []
            extra = ""
            if dup:
                extra = " — duplicate of " + ", ".join(
                    f"{x.get('category')}→{x.get('kept')}" for x in dup
                )
            rows.append(
                (
                    d.get("weapon") or "?",
                    d.get("name") or "?",
                    (d.get("reason") or "") + extra,
                    f"n={d.get('count')}" if d.get("count") is not None else "",
                    d.get("url") or "",
                )
            )
            seen.add(d.get("name"))  # dedup by round name (URL may differ/none)
    # Pool-rounds detected mid-flow (gender-mix) not already covered above.
    for b in m["pool_rounds"]:
        if b.get("name") in seen:
            continue
        rows.append(
            (
                b.get("weapon", "?"),
                b.get("name") or "?",
                b.get("reason") or "pool round",
                "",
                b.get("url") or "",
            )
        )
        seen.add(b.get("name"))
    for s in m["schedule_skips"]:
        if s.get("name") in seen:
            continue
        url = skip_url(s) or ""
        rows.append((s.get("weapon", "?"), s.get("name", "?"), s.get("reason", "skip"), "", url))
        seen.add(s.get("name"))
    if not rows:
        return "_No sources omitted — every discovered round was ingested._"
    lines = [
        "These rounds were **present but omitted from scoring**:",
        "",
        "| Weapon | Round | Reason | Stats | Source (click to validate) |",
        "|---|---|---|---|---|",
    ]
    for w, name, reason, stats, url in rows:
        link = _source_link(url) if url else ""
        lines.append(f"| {w} | {name} | {reason} | {stats} | {link} |")
    for warn in _check_pool_round_count(m["pool_rounds"]):
        lines += ["", f"> {warn}"]
    return "\n".join(lines)


def _render_source_split(m) -> str:
    """N13.5 — per ingested source listing, one row per resulting category with the
    fencers + birth year, marked committed ✅ / set-aside ⚠ (owned by another source)."""
    if not m["brackets"]:
        return "_No ingested sources._"
    from collections import defaultdict

    out: list[str] = []
    for b in m["brackets"]:
        if b.get("pzsz_skipped") is not None:
            out += _render_pzsz_field(b)
            continue
        by_vcat: dict = defaultdict(list)
        # STG.INTL.04: an international source bracket has one category, its
        # own (ADR-105), and its match has no governed birth year. The birth
        # year shown is the year of the fencer table.
        international = bool(m["international"])
        for mm in b["matches"]:
            vcat = (
                b["category"]
                if international
                else _vcat_of(mm.get("governed_birth_year"), b.get("season_end"))
            )
            by_vcat[vcat].append(mm)
        committed_vcats = {t.get("vcat") for t in (b.get("committed") or {}).get("tournaments", [])}
        name = b.get("source_name") or b["label"]
        link = f" — {_source_link(b['source_url'])}" if b.get("source_url") else ""

        def birth_year(mm, international=international):
            if international:
                fencer = m["fencer_by_id"].get(mm.get("id_fencer")) or {}
                return fencer.get("int_birth_year") or mm.get("governed_birth_year") or "—"
            return mm.get("governed_birth_year") or "—"

        out += [
            f"### {name} — {b['weapon']}·{b['gender']}{link}",
            "",
            "| Category | committed? | fencers (BY) |",
            "|---|---|---|",
        ]
        for v in sorted(by_vcat, key=lambda x: (x is None, x or "")):
            if v is None:
                mark = "🚨 no birth year"
            elif v in committed_vcats:
                mark = "✅"
            else:
                mark = "⚠ set-aside"
            # One fencer per line (<br> inside the cell) — comma-runs are unreadable.
            fencers = "<br>".join(
                f"{mm.get('scraped_name')} ({birth_year(mm)})" for mm in by_vcat[v]
            )
            out.append(f"| {v or '—'} | {mark} | {fencers} |")
        out.append("")
    return "\n".join(out)


def _pzsz_rows_to_check(brackets) -> list[tuple[dict, dict]]:
    """ADR-111 (I135, Q2 A): every skipped row of a PZSz field that names a
    fencer of ours, a namesake of another birth year too, with its bracket."""
    return [(b, s) for b in brackets for s in b.get("pzsz_skipped") or [] if s.get("namesakes")]


def count_rows_to_check(bracket_reports) -> int:
    """The number of PZSz rows to check in one event's reports, for the
    Telegram caption (I135): the skipped rows that name a fencer of ours."""
    return sum(
        1
        for report in bracket_reports
        for f in report
        if f.section == Section.IDENTITY
        for s in f.payload.get("skipped") or []
        if s.get("namesakes")
    )


def _render_pzsz_field(b) -> list[str]:
    """ADR-111: a PZSz senior field is one competition, never split by
    category. Its rows are the stored veterans, then every skipped starter
    with the start list's birth year and the reason — namesakes first, as the
    admission ordered them."""
    name = b.get("source_name") or b["label"]
    link = f" — {_source_link(b['source_url'])}" if b.get("source_url") else ""
    stored = [mm for mm in b["matches"] if mm.get("id_fencer") is not None]
    skipped = b["pzsz_skipped"]
    out = [
        f"### {name} — {b['weapon']}·{b['gender']} — PZSz senior field{link}",
        "",
        f"Stored **{len(stored)}**, skipped **{len(skipped)}** (surname, first name and the "
        "start list's birth year must match one fencer of ours).",
        "",
        "| Place | Name | Start-list BY | Outcome | Ours |",
        "|---|---|---|---|---|",
    ]
    for mm in stored:
        out.append(
            f"| {mm.get('place')} | {mm.get('scraped_name')} | {mm.get('governed_birth_year')} "
            f"| ✅ stored | #{mm.get('id_fencer')} |"
        )
    for s in skipped:
        ours = ", ".join(
            f"#{n.get('id_fencer')} born {n.get('birth_year') or '—'}"
            for n in s.get("namesakes") or []
        )
        out.append(
            f"| {s.get('place')} | {s.get('scraped_name')} | "
            f"{s.get('start_list_birth_year') or '—'} | {s.get('reason')} | {ours or '—'} |"
        )
    out.append("")
    return out


def _vcat_of(birth_year, season_end):
    if birth_year is None or season_end is None:
        return None
    from python.pipeline.stages import vcat_for_age

    return vcat_for_age(season_end - birth_year)


def _render_parse_status(m) -> str:
    """G7 — tally over the brackets + per-affected skip/exception reasons."""
    from python.pipeline.international_report import NO_FENCER_OF_OURS

    clean = skipped = empty = exception = none_of_ours = 0
    reasons: list[str] = []
    for b in m["brackets"]:
        committed = b.get("committed")
        pr = b.get("pool_round")
        cnt = b.get("count") or {}
        label = b["label"]
        if pr:
            skipped += 1
            reasons.append(f"- ⊘ {label}: pool round — {pr.get('reason')}")
        elif _skipped_with_no_fencer(m, b):
            # It needs nothing from a person: its own count, no reason line.
            none_of_ours += 1
        elif committed and committed.get("skipped"):
            skipped += 1
            reasons.append(f"- ⊘ {label}: dropped {committed.get('dropped')}")
        elif cnt.get("below_min"):
            skipped += 1
            reasons.append(f"- ⊘ {label}: below minimum participants")
        elif committed and (committed.get("tournaments") or committed.get("persisted")):
            clean += 1
        elif not b["matches"]:
            empty += 1
        else:
            exception += 1
            reasons.append(f"- 🔥 {label}: did not reach Commit (no committed outcome recorded)")
    lines = [
        f"- ✅ clean (committed): **{clean}**",
        f"- ⊘ skipped / faulted: **{skipped}**",
        f"- ⊝ empty (no fencers): **{empty}**",
        f"- 🔥 exception (no commit): **{exception}**",
    ]
    if none_of_ours:
        lines.append(f"- ➖ {NO_FENCER_OF_OURS}: **{none_of_ours}**")
    if reasons:
        lines += ["", "**Reasons:**", *reasons]
    return "\n".join(lines)


def _render_footer(m) -> str:
    return (
        f"_Automation report (ADR-075). The pipeline has **already committed** — full automation, "
        f"no sign-off. Review the **Detected automation gaps** above; correct any that matter in the "
        f"admin UI ({ADMIN_URL}) and recompute self-heals._"
    )


# The TEMPLATE — ordered (heading, renderer). Gaps summary up top (G8/G9 framing),
# then the detailed sections. No sign-off (G9).
STAGING_TEMPLATE = [
    ("## Event", _render_header),
    ("## Detected automation gaps", _render_automation_gaps),
    ("## New fencers created", _render_created),
    ("## Birth-year reconciliations", _render_reconciled),
    ("## Fencer matching", _render_matching),
    ("## Committed tournaments", _render_committed),
    ("## Category split per source listing", _render_source_split),
    ("## Rounds present but omitted from scoring", _render_omitted),
    ("## Bracket parse status", _render_parse_status),
    ("", _render_footer),
]


def _assemble(
    event_code,
    db,
    bracket_reports,
    schedule_skips,
    source_decisions=None,
    weapon_notes=None,
    source_exceptions=None,
    source_disagreements=None,
) -> dict:
    brackets = [_bracket_model(r) for r in bracket_reports]

    matches_flat = [(mm, b["label"]) for b in brackets for mm in b["matches"]]
    created = [c for b in brackets for c in b["created"]]
    reconciled = [r for b in brackets for r in b["reconciled"]]
    conflicts = [c for b in brackets for c in b["conflicts"]]
    alias_writebacks = [a for b in brackets for a in b["alias_writebacks"]]
    pool_rounds = [b["pool_round"] for b in brackets if b["pool_round"]]

    fencer_by_id = {}
    try:
        for f in (db.fetch_fencer_db() if db is not None else []) or []:
            fencer_by_id[f["id_fencer"]] = f
    except Exception:
        pass

    # Alias verdicts (reuse the OLD pure classifier).
    alias_verdicts = []
    for a in alias_writebacks:
        verdict, reason = _classify_alias_pair(a.get("scraped") or "", a.get("canonical") or "")
        alias_verdicts.append(
            {
                "verdict": verdict,
                "reason": reason,
                "scraped": a.get("scraped"),
                "canonical": a.get("canonical"),
            }
        )

    # NULL-BY / estimated-BY — deduped by id_fencer, first bracket+place kept.
    null_by, estimated_by = [], []
    seen_null, seen_est = set(), set()
    for mm, label in matches_flat:
        fid = mm.get("id_fencer")
        if fid is None:
            continue
        f = fencer_by_id.get(fid) or {}
        by = f.get("int_birth_year")
        if by is None and mm.get("governed_birth_year") is None:
            if fid not in seen_null:
                seen_null.add(fid)
                null_by.append(
                    {
                        "name": mm.get("scraped_name"),
                        "id_fencer": fid,
                        "bracket": label,
                        "place": mm.get("place"),
                    }
                )
        elif f.get("bool_birth_year_estimated"):
            if fid not in seen_est:
                seen_est.add(fid)
                estimated_by.append(
                    {
                        "name": mm.get("scraped_name"),
                        "by": by if by is not None else mm.get("governed_birth_year"),
                        "bracket": label,
                        "place": mm.get("place"),
                    }
                )

    try:
        event_meta = _fetch_event_meta(db, event_code) if db is not None else {}
    except Exception:
        event_meta = {}
    try:
        live_rows = _live_tournament_rows(db, event_code) if db is not None else []
    except Exception:
        live_rows = []

    from python.pipeline.stages import _is_international_intake

    return {
        "event_code": event_code,
        # ADR-113: an event of EVF or the FIE. Its tournament holds N of the
        # source bracket, and its category is the category of that bracket.
        "international": _is_international_intake({"txt_code": event_code}),
        "brackets": brackets,
        "matches_flat": matches_flat,
        "created": created,
        "reconciled": reconciled,
        "conflicts": conflicts,
        "alias_writebacks": alias_writebacks,
        "alias_verdicts": alias_verdicts,
        "pool_rounds": pool_rounds,
        "schedule_skips": schedule_skips or [],
        "source_decisions": source_decisions or [],
        "weapon_notes": weapon_notes or [],
        "source_exceptions": source_exceptions or [],
        "source_disagreements": source_disagreements or [],
        "fencer_by_id": fencer_by_id,
        "null_by": null_by,
        "estimated_by": estimated_by,
        "event_meta": event_meta,
        "live_rows": live_rows,
    }


def participation_lines(participation: dict | None) -> list[str]:
    """FR-196: the counts of the participation list of each weapon, or the line
    that the registration is off on PROD. No name."""
    if not participation:
        return []
    head = "**Participation list (FR-196):**"
    if not participation.get("registration_on_prod"):
        return [f"{head} {participation.get('line') or 'no list'}"]
    return [head] + [
        f"- {w}: {c['names']} names from the API, {c['pairs']} pairs, {c['counted']} counted, "
        f"{c['dns']} DNS, {c['excluded']} EXCLUDED, {c.get('scratched', 0)} scratched"
        for w, c in (participation.get("weapons") or {}).items()
    ]


def linked_entries_lines(linked: int | None) -> list[str]:
    """FR-198 (D1 A): the count of entries that the apply linked to their
    fencer; no line when the run has no answer of the apply."""
    if linked is None:
        return []
    return [f"**Entries linked to their fencer (FR-198):** {linked}"]


def render_staging_md(
    event_code,
    db,
    bracket_reports,
    schedule_skips,
    stamp,
    source_decisions=None,
    extra_sections=None,
    weapon_notes=None,
    source_exceptions=None,
    source_disagreements=None,
    linked_entries=None,
    participation=None,
) -> str:
    """The report. `extra_sections` are lines rendered before the footer: an
    EVF or FIE event's international section (ADR-113). `weapon_notes` are the
    brackets whose title's weapon overrode the declared one (WPN.TITLE);
    `source_exceptions` the rows whose source repeated the name in both name
    cells (NAME.CELLS, G41 A); `source_disagreements` what each bracket's
    source states twice and disagrees on (SRC.CONS, G42 A)."""
    m = _assemble(
        event_code,
        db,
        bracket_reports,
        schedule_skips,
        source_decisions,
        weapon_notes,
        source_exceptions,
        source_disagreements,
    )
    lines = [f"# Automation report — {event_code}", "", f"_Generated {stamp} (UTC)_", ""]
    for heading, renderer in STAGING_TEMPLATE:
        if not heading and extra_sections:
            lines += [*extra_sections, ""]
        if not heading and (linked := linked_entries_lines(linked_entries)):
            lines += [*linked, ""]
        if not heading and (part := participation_lines(participation)):
            lines += [*part, ""]
        if heading:
            lines += [heading, ""]
        lines += [renderer(m), ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The plugin
# ---------------------------------------------------------------------------


class StagingFormatter(BasePlugin):
    name = "StagingFormatter"
    kind = PluginKind.MUTATOR
    reads = frozenset({"event"})
    effects = frozenset({"docs"})

    def applies(self, ctx: Context) -> bool:
        return ctx.get("_bracket_reports") is not None

    def run(self, ctx: Context, svc: Services) -> None:
        reports = ctx.get("_bracket_reports") or []
        event = ctx.get("event") or {}
        event_code = event.get("txt_code") or ctx.params.get("event_code") or "EVENT"
        staging_dir = (svc.config or {}).get("staging_dir")
        # N15: md_target routes where the full report lands. Default local (back-compat);
        # CERT/PROD runs pass "storage" so the .md survives the ephemeral runner + is
        # browsable. The raw supabase client (for storage upload) lives on the connector.
        md_target = (svc.config or {}).get("md_target", "local")
        stamp = _utc_stamp()
        db = svc.db
        sb = getattr(db, "_sb", None)

        # --- the .md (template) ---
        md = render_staging_md(
            event_code,
            db,
            reports,
            ctx.get("_schedule_skips"),
            stamp,
            source_decisions=ctx.get("_source_decisions"),
            extra_sections=ctx.get("_international_section"),
            weapon_notes=ctx.get("_weapon_notes"),
            source_exceptions=ctx.get("_source_exceptions"),
            source_disagreements=ctx.get("_source_disagreements"),
            linked_entries=ctx.get("_linked_entries"),
            participation=ctx.get("_participation"),
        )
        write_for_event(
            event_code,
            md,
            target=md_target,
            staging_dir=staging_dir,
            supabase_client=sb,
            timestamp=stamp,
        )

        # --- the .diff.md (3-way diff, reused verbatim) ---
        from python.pipeline.three_way_diff import (
            build_diff,
            confidence_histogram,
            render_markdown,
            write_diff,
        )

        # STG.DIFF.03: each row names its tournament. The tournaments of an
        # event have the same places, so the join is by tournament and place.
        placed = [(b, mm) for b in map(_bracket_model, reports) for mm in b["matches"]]
        matches = [mm for _, mm in placed]
        source_rows = [
            {
                "fencer_name": mm["scraped_name"],
                "place": mm["place"],
                "tournament": _tournament_label(b, mm),
            }
            for b, mm in placed
        ]
        new_rows = [
            {**row, "id_fencer": mm["id_fencer"]}
            for row, mm in zip(source_rows, matches, strict=True)
        ]
        cert_rows = (
            db.fetch_cert_rows_for_event(event_code)
            if db is not None and hasattr(db, "fetch_cert_rows_for_event")
            else []
        )
        diff_rows = build_diff(source_rows, cert_rows, new_rows)
        hist = confidence_histogram(
            [SimpleNamespace(confidence=mm.get("confidence") or 0.0) for mm in matches]
        )
        diff_md = render_markdown(
            event_code,
            diff_rows,
            hist,
            notes=[
                "Aggregated across all brackets; rows joined by tournament and place "
                "(ADR-075 informational diff).",
                *([] if cert_rows else [NO_CERT_REFERENCE]),
            ],
        )
        from pathlib import Path

        # ADR-119 G19 B: the diff names fencers, so its file is written only where
        # a local file is wanted; "none" and "storage" keep it in memory for Telegram.
        if md_target in ("local", "both"):
            write_diff(
                event_code, diff_md, Path(staging_dir) if staging_dir else None, timestamp=stamp
            )

        # N15: expose the rendered bytes so the caller (ingest_event_from_url) can send
        # the exact full + diff documents to Telegram without re-rendering.
        ctx.data["_rendered_md"] = md
        ctx.data["_rendered_diff"] = diff_md
        ctx.data["_staging_stamp"] = stamp
        # I135: the caption says how many PZSz rows to check before the file is open.
        ctx.data["_rows_to_check"] = count_rows_to_check(reports)

        self.report(ctx, Section.REACTION, staging_md=True, staging_diff=True, timestamp=stamp)
