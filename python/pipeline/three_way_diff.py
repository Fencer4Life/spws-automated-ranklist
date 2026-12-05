"""
Phase 3 (ADR-050) 3-way diff — Source / CERT / New LOCAL.

The verification mechanism for the rebuild. For each event being re-ingested
in Phase 5, this module compares three views of the same event's results:

  Source     — what the upstream parser produces NOW (parsed IR)
  CERT       — what cert_ref schema records (point-in-time copy of CERT/PROD;
               note: CERT/PROD share LOCAL's drift per
               project_cert_prod_not_baseline.md — REFERENCE only, not baseline)
  New LOCAL  — what the new pipeline draft tables produce

Per-row classification (4 buckets):
  all-three-agree         — all three match (could be all-correct or all-share-bug)
  new-corrects-cert       — Source = New LOCAL ≠ CERT (new pipeline removed bug)
  source-changed-only     — New LOCAL = CERT ≠ Source (upstream changed; missed)
  three-way-disagreement  — all three differ (red alert)

Plus a confidence-distribution histogram for matcher tuning visibility.
Renders to markdown at doc/staging/<event_code>.diff.md.

Tests: python/tests/test_three_way_diff.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Row identity / equality
# ---------------------------------------------------------------------------


def _normalize_name(name: str | None) -> str:
    return (name or "").strip().lower()


def _rows_equal(a: dict | None, b: dict | None) -> bool:
    """Two rows are equal when they have the same place and the same fencer.
    The fencer ids decide when the two rows have one each. If one row has no
    id, the names decide: a source row has a name and no id, and the stored
    row that came from it has that name and the id (STG.DIFF.02). Two missing
    rows are equal."""
    if a is None or b is None:
        return a is None and b is None
    if a.get("place", 0) != b.get("place", 0):
        return False
    id_a, id_b = a.get("id_fencer"), b.get("id_fencer")
    if id_a is not None and id_b is not None:
        return id_a == id_b
    return _normalize_name(a.get("fencer_name")) == _normalize_name(b.get("fencer_name"))


# ---------------------------------------------------------------------------
# Bucket classifier
# ---------------------------------------------------------------------------


def classify(source: dict | None, cert: dict | None, new_local: dict | None) -> str:
    """Return the 4-bucket label for one row (a tournament and a place) across
    the three sources. A source row has a name and no fencer id, so it can be
    equal to two rows that name two fencers with one name. The three rows
    agree only when each pair is equal."""
    s_eq_c = _rows_equal(source, cert)
    s_eq_n = _rows_equal(source, new_local)
    c_eq_n = _rows_equal(cert, new_local)

    if s_eq_c and s_eq_n and c_eq_n:
        return "all-three-agree"
    if s_eq_n:
        return "new-corrects-cert"
    if c_eq_n:
        return "source-changed-only"
    return "three-way-disagreement"


# ---------------------------------------------------------------------------
# DiffRow + builder
# ---------------------------------------------------------------------------


@dataclass
class DiffRow:
    """One row in the 3-way diff. The tournament and the place are the join
    key; sources are dicts or None. `tournament` is None for the rows of a
    caller that gives one tournament and names none."""

    place: int
    source: dict | None
    cert: dict | None
    new_local: dict | None
    bucket: str
    tournament: str | None = None


def _take(pool: list[dict], row: dict | None) -> dict | None:
    """Remove and return the first row of `pool` equal to `row`, or None."""
    if row is None:
        return None
    for i, other in enumerate(pool):
        if _rows_equal(row, other):
            return pool.pop(i)
    return None


def _triples(sources: list[dict], certs: list[dict], news: list[dict]) -> list[list[Any]]:
    """The rows of one tournament and one place as (source, CERT, new) triples.
    A place has more than one row on a side when it is tied (the two losers of
    the semi-finals have place 3). Equal rows pair first. Then a row with no
    equal row fills the first empty cell of its side, as the join by place
    always did for a place with one row on each side."""
    certs, news = list(certs), list(news)
    triples: list[list[Any]] = [[s, _take(certs, s), _take(news, s)] for s in sources]
    for c in certs:
        free = [t for t in triples if t[1] is None]
        slot = next((t for t in free if _rows_equal(c, t[2])), free[0] if free else None)
        if slot is None:
            triples.append([None, c, _take(news, c)])
        else:
            slot[1] = c
    for n in news:
        slot = next((t for t in triples if t[2] is None), None)
        if slot is None:
            triples.append([None, None, n])
        else:
            slot[2] = n
    return triples


def build_diff(
    source_rows: list[dict],
    cert_rows: list[dict],
    draft_rows: list[dict],
) -> list[DiffRow]:
    """Build the diff: the three sources joined by tournament and place.

    A row names its tournament in the key `tournament` (STG.DIFF.01). The rows
    of all tournaments of an event have the same places, so a join by place
    only kept one row for each place. A row with no `tournament` is in the
    group of the rows with none: a caller with one tournament names none."""
    groups: dict[tuple[str, int], dict[str, list[dict]]] = {}
    for side, rows in (("source", source_rows), ("cert", cert_rows), ("new_local", draft_rows)):
        for r in rows:
            key = (str(r.get("tournament") or ""), r["place"])
            groups.setdefault(key, {"source": [], "cert": [], "new_local": []})[side].append(r)

    out: list[DiffRow] = []
    for tournament, place in sorted(groups):
        group = groups[(tournament, place)]
        for s, c, n in _triples(group["source"], group["cert"], group["new_local"]):
            out.append(
                DiffRow(
                    place=place,
                    source=s,
                    cert=c,
                    new_local=n,
                    bucket=classify(s, c, n),
                    tournament=tournament or None,
                )
            )
    return out


# ---------------------------------------------------------------------------
# Confidence histogram
# ---------------------------------------------------------------------------

# Bin edges. A confidence c falls into bin b iff b.lo ≤ c < b.hi.
_HIST_BINS = (
    ("0-50", 0.0, 50.0),
    ("50-60", 50.0, 60.0),
    ("60-70", 60.0, 70.0),
    ("70-80", 70.0, 80.0),
    ("80-90", 80.0, 90.0),
    ("90-95", 90.0, 95.0),
    ("95-100", 95.0, 100.001),  # inclusive of 100
)


def confidence_histogram(matches: list) -> dict[str, int]:
    """Bucket StageMatchResult.confidence values into 7 bins.

    Returns a dict with all bin keys present (zero count if empty), so the
    rendered histogram is consistent across events.
    """
    h: dict[str, int] = {name: 0 for name, _, _ in _HIST_BINS}
    for m in matches:
        c = m.confidence
        for name, lo, hi in _HIST_BINS:
            if lo <= c < hi:
                h[name] += 1
                break
    return h


# ---------------------------------------------------------------------------
# Markdown renderer
# ---------------------------------------------------------------------------

_BUCKET_ORDER = (
    "all-three-agree",
    "new-corrects-cert",
    "source-changed-only",
    "three-way-disagreement",
)


def _row_summary(row: dict | None) -> str:
    """One-line cell text for a row."""
    if row is None:
        return "_(missing)_"
    name = row.get("fencer_name", "?")
    fid = row.get("id_fencer")
    return f"{name} (id={fid})" if fid is not None else name


def render_markdown(
    event_code: str,
    diff_rows: list[DiffRow],
    histogram: dict[str, int],
    *,
    notes: list[str] | None = None,
) -> str:
    """Render the full markdown diff for one event."""
    lines: list[str] = [
        f"# 3-way diff — {event_code}",
        "",
        "Source = parsed IR (current upstream) · "
        "CERT = `cert_ref.tbl_*` (reference only, not baseline) · "
        "New LOCAL = draft tables (new pipeline output)",
        "",
    ]
    if notes:
        for n in notes:
            lines.append(f"> {n}")
        lines.append("")

    # Bucket summary
    lines.append("## Bucket summary")
    lines.append("")
    lines.append("| Bucket | Count |")
    lines.append("|---|---:|")
    counts = {b: 0 for b in _BUCKET_ORDER}
    for r in diff_rows:
        counts[r.bucket] = counts.get(r.bucket, 0) + 1
    for b in _BUCKET_ORDER:
        lines.append(f"| {b} | {counts.get(b, 0)} |")
    lines.append("")

    # Per-bucket detail (skip empty buckets, except agree bucket goes last).
    # The column Tournament shows when a row names its tournament.
    named = any(r.tournament for r in diff_rows)
    for b in _BUCKET_ORDER:
        rows = [r for r in diff_rows if r.bucket == b]
        if not rows:
            continue
        lines.append(f"## {b} ({len(rows)})")
        lines.append("")
        if named:
            lines.append("| Tournament | Place | Source | CERT | New LOCAL |")
            lines.append("|---|---:|---|---|---|")
        else:
            lines.append("| Place | Source | CERT | New LOCAL |")
            lines.append("|---:|---|---|---|")
        for r in rows:
            lines.append(
                (f"| {r.tournament or '—'} " if named else "") + f"| {r.place} "
                f"| {_row_summary(r.source)} "
                f"| {_row_summary(r.cert)} "
                f"| {_row_summary(r.new_local)} |"
            )
        lines.append("")

    # Match confidence histogram
    lines.append("## Match confidence distribution")
    lines.append("")
    lines.append("| Range | Count |")
    lines.append("|---|---:|")
    for name, _, _ in _HIST_BINS:
        lines.append(f"| {name} | {histogram.get(name, 0)} |")
    lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def _project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    return here.parent.parent.parent


def write_diff(
    event_code: str,
    content: str,
    staging_dir: Path | None = None,
    *,
    timestamp: str | None = None,
) -> Path:
    """Write the markdown diff to <staging_dir>/<event_code>[.<ts>].diff.md.

    Default staging_dir: <project_root>/doc/staging/. Created if missing.
    An optional `timestamp` stem (ADR-075) lets reruns be kept + compared; the
    default preserves `<event_code>.diff.md`.
    """
    if staging_dir is None:
        staging_dir = _project_root() / "doc" / "staging"
    staging_dir = Path(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{event_code}.{timestamp}" if timestamp else event_code
    path = staging_dir / f"{stem}.diff.md"
    path.write_text(content)
    return path
