"""The content validation of the ingest (ADR-130): the content of a source
decides what an entry is.

The content of an entry is its fencers and their places. A field of the source
and the name of the entry are hints. `validate` gets each entry that a run
read, and gives a `Report`:

    C2  the kind of each entry: no place, pool round, or results
    C3  the place pattern agrees with the kind (the second sign, EVF only)
    C4  each fencer with a place has a final place in a kept entry
    C5  no fencer has a final place in two kept entries
    C6  the count of the results agrees with the competitor count
    C7  the hints agree with the name (a warning, never a finding)
    C8  the age marks of the fencers against the category of the entry

A finding stops the run before a write (`ContentFindings`). A warning never
stops a run. The module is pure: it reads no source and no database. A reader
gives the content of an entry (`content(uuid)` of the reader contract,
python/scrapers/ftl_source.py), and `describe` makes the entry from it.

The weapon and the gender of an entry come from its name, as the route reads
them. The checks compare only entries of the same weapon and gender, so a
fencer who fences two weapons has no effect. A name with no gender word (the
pool round of all fencers of an SPWS event) agrees with each gender.

The public lines of a report (`lines`, `summary_text`, the text of a finding)
name an entry and a count, never a fencer. The record (`to_record`) holds names,
as the run record holds the rows of each listing.

Each organizer has one row in `ORGANIZER_RULES` (ADR-130 §3, amendment of
20 Dec 2026). The count at place 3 is a rule of EVF only. A pool round of an
SPWS event holds all fencers of its weapon. PZSz and FIE have no pool round.

Plan: doc/plans/ingest-content-validation-plan-2026-12-16.html (rev 2, signed
16 Dec 2026). ADR-130, signed 17 Dec 2026. Fix I9: plan
doc/plans/spws-pool-round-rule-fix-plan-2026-12-20.html (rev 9, signed
20 Dec 2026).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from python.pipeline.core.contract import ListingRefused
from python.pipeline.promotion.lifecycle import NOT_FINAL_PREFIX

# The kind of an entry (C2).
NO_PLACE = "no place"
POOL_ROUND = "pool round"
RESULTS = "results"

# How the run knows a pool round of an organizer (ADR-130 §3).
POOL_BY_SMALLER_ENTRIES = "smaller entries"  # rule C2
POOL_HOLDS_THE_WEAPON = "all fencers of the weapon"  # C2, and the SPWS rule
NO_POOL_ROUND = "no pool round"


@dataclass(frozen=True)
class OrganizerRule:
    """The format of the competitions of one organizer. `third` is the count of
    fencers at place 3 of an entry with results; None when the count says
    nothing (a bout for place 3, or a format that differs)."""

    pool_round: str
    third: int | None


EVF_RULE = OrganizerRule(POOL_BY_SMALLER_ENTRIES, 2)
# One row for each organizer (the user, 20 Dec 2026). An organizer with no row
# gets the rule of EVF, the strictest rule, and a warning (D8 A).
ORGANIZER_RULES: Mapping[str, OrganizerRule] = {
    "EVF": EVF_RULE,
    "SPWS": OrganizerRule(POOL_HOLDS_THE_WEAPON, None),
    "PZSz": OrganizerRule(NO_POOL_ROUND, None),
    "FIE": OrganizerRule(NO_POOL_ROUND, None),
}

# What the run does with an entry. A pool round and an entry with no place
# have their kind as their state.
KEPT = "kept"
WAITS = "waits"
ADMIN_SKIP = "skipped by the administrator"
NOT_KEPT = "not kept"
OPEN = "open finding"

CONTENT = "content"
PAGE_POOL_ROUND = "pool round (no direct elimination round on its results page)"
WAITS_REASON = (
    f"{NOT_FINAL_PREFIX} (the places of a pool round, and its direct elimination "
    "is not in the source yet)"
)
# A direct elimination of four or more fencers has two fencers at place 3.
MIN_PLACED_FOR_THE_PATTERN = 4
NO_RESULT_TEXTS = ("DNF", "DNS", "DNQ")
ANSWER = "Answer in the event form of Admin: skip the link, or process it. Then ingest again."

_FIELD_GENDER = {"mens": "M", "men": "M", "womens": "F", "women": "F", "mixed": None}
_FIELD_WEAPON = {"epee": "EPEE", "épée": "EPEE", "foil": "FOIL", "saber": "SABRE", "sabre": "SABRE"}
_AGE_NUMBER = re.compile(r"(\d{2})")
_STROKES = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "đ": "d", "ß": "ss"})
_DROP = str.maketrans("", "", "'’`.")


def fold(text: object) -> str:
    """A name as the checks compare it: small letters, no diacritic, one space."""
    plain = unicodedata.normalize("NFKD", str(text or "").translate(_STROKES))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(plain.translate(_DROP).casefold().split())


@dataclass(frozen=True)
class Row:
    """One fencer of an entry: the name with no age mark, the place (None for no
    place), the place text of the source, the country and the age mark."""

    name: str
    place: int | None
    place_text: str = ""
    country: str | None = None
    age_mark: str | None = None

    @property
    def key(self) -> str:
        """The fencer across the entries of one event: the name and the country."""
        return f"{fold(self.name)}|{(self.country or '').strip().upper()}"


@dataclass(frozen=True)
class Entry:
    """One entry of a source with its content. `gender` is None for a name
    with no gender word. `keepable` is False for a name that the route cannot
    file (a skip rule of the name, or a name not understood): `skip_reason`
    says which. `hints` are the fields of the source; an absent key is no hint."""

    uuid: str
    name: str
    url: str
    weapon: str | None
    gender: str | None
    categories: tuple[str, ...]
    rows: tuple[Row, ...]
    names_a_category: bool = True
    competitors: int | None = None
    hints: Mapping[str, Any] = field(default_factory=dict)
    keepable: bool = True
    skip_reason: str | None = None
    # A page of the source lists the rounds of this entry, and no round is a
    # direct elimination (the old reader, and the page rule of ADR-076).
    no_direct_elimination: bool = False
    # ADR-066, ADR-130 §7: the one fencer of the entry had an empty place, and
    # has place 1.
    walkover: bool = False
    # FR-196: the rows that the source marks excluded, and the fencers of the
    # source with no result row (D1 A). The participation list reads them; no
    # verdict does.
    excluded_rows: tuple[Row, ...] = ()
    no_result_rows: tuple[Row, ...] = ()

    @property
    def placed(self) -> frozenset[str]:
        return frozenset(r.key for r in self.rows if r.place is not None)


@dataclass
class Verdict:
    """What the validation says about one entry."""

    entry: Entry
    kind: str = RESULTS
    state: str = KEPT
    reason: str = ""
    covered_by: list[str] = field(default_factory=list)
    category: str | None = None
    marks: dict[str, int] = field(default_factory=dict)
    other_marks: list[str] = field(default_factory=list)
    answered: str | None = None
    # The SPWS rule: the fencers of a pool round with no row in a different
    # entry, and an entry alone in its weapon whose name has a pool sign.
    without_a_bracket: int = 0
    alone_in_its_weapon: bool = False
    alone_with_a_pool_sign: bool = False

    @property
    def placed(self) -> int:
        return len([r for r in self.entry.rows if r.place is not None])

    @property
    def third(self) -> int:
        return len([r for r in self.entry.rows if r.place == 3])

    def to_record(self) -> dict:
        e = self.entry
        return {
            "uuid": e.uuid,
            "name": e.name,
            "url": e.url,
            "kind": self.kind,
            "state": self.state,
            "reason": self.reason,
            "weapon": e.weapon,
            "gender": e.gender,
            "categories": list(e.categories),
            "category": self.category,
            "fencers": len(e.rows),
            "placed": self.placed,
            "third": self.third,
            "competitors": e.competitors,
            "covered_by": list(self.covered_by),
            "marks": dict(self.marks),
            "other_marks": list(self.other_marks),
            "pol": [r.name for r in e.rows if _is_pol(r)] if self.state == KEPT else [],
            "hints": dict(e.hints),
            "answered": self.answered,
            "walkover": e.walkover,
        }


@dataclass
class Report:
    """The report of one validation: a verdict for each entry in the sequence
    of the source, the findings and the warnings."""

    verdicts: list[Verdict]
    findings: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings

    @property
    def kept(self) -> list[Verdict]:
        return [v for v in self.verdicts if v.state == KEPT]

    def verdict(self, uuid: str) -> Verdict:
        return next(v for v in self.verdicts if v.entry.uuid == uuid)

    def has(self, uuid: str) -> bool:
        return any(v.entry.uuid == uuid for v in self.verdicts)

    def summary(self) -> dict:
        states = Counter(v.state for v in self.verdicts)
        return {
            "entries": len(self.verdicts),
            "kept": states[KEPT],
            "pool_rounds": states[POOL_ROUND],
            "no_place": states[NO_PLACE],
            "waiting": states[WAITS],
            "findings": len(self.findings),
            "warnings": len(self.warnings),
        }

    def to_record(self) -> dict:
        return {
            "entries": [v.to_record() for v in self.verdicts],
            "findings": [dict(f) for f in self.findings],
            "warnings": [dict(w) for w in self.warnings],
            "summary": self.summary(),
        }

    def summary_text(self) -> str:
        """The summary for Telegram and the log: counts, and each finding."""
        s = self.summary()
        head = (
            f"Content validation: {s['entries']} entries read. {s['kept']} with results, "
            f"{s['pool_rounds']} pool round(s), {s['no_place']} with no place, "
            f"{s['waiting']} waiting. Findings: {s['findings']}. Warnings: {s['warnings']}"
        )
        kinds = Counter(w.get("hint") or w["check"] for w in self.warnings)
        if kinds:
            head += " (" + ", ".join(f"{n} {k}" for k, n in kinds.items()) + ")"
        return "\n".join([head + ".", *(f"[{f['check']}] {f['text']}" for f in self.findings)])

    def lines(self) -> list[str]:
        """One line for each entry and each finding. No line names a fencer."""
        out = [
            f"  {v.state}: {v.entry.name!r}" + (f": {v.reason}" if v.reason else "")
            for v in self.verdicts
        ]
        out += [f"  FINDING [{f['check']}] {f['text']}" for f in self.findings]
        return out


class ContentFindings(ListingRefused):
    """The content validation has one or more findings: the run stops before a
    write (ADR-130 §8). The message names entries and counts, never a fencer."""

    def __init__(self, report: Report):
        text = report.summary_text()
        public = f"the content validation has {len(report.findings)} finding(s): " + "; ".join(
            sorted({f"[{f['check']}] {f['name']!r}" for f in report.findings})
        )
        super().__init__(CONTENT, f"{text}\nNothing was written. {ANSWER}", public=public)
        self.report = report


def require_no_findings(report: Report | None) -> None:
    """Stop the run when the report has a finding."""
    if report is not None and report.findings:
        raise ContentFindings(report)


def join(reports: Sequence[Report | None]) -> Report | None:
    """The reports of the sources of one event as one report; None for none."""
    given = [r for r in reports if r is not None]
    if not given:
        return None
    return Report(
        [v for r in given for v in r.verdicts],
        [f for r in given for f in r.findings],
        [w for r in given for w in r.warnings],
    )


def describe(
    listing: Mapping[str, Any],
    content: Mapping[str, Any],
    *,
    url: str | None = None,
    skip_reason: str | None = None,
) -> Entry:
    """One entry from its row of the list and its content of the reader. The
    name gives the weapon, the gender and the age categories, by the name
    reader of the route. `skip_reason` is the skip rule of the name, if one."""
    from python.scrapers.ftl_source import FTL_RESULTS
    from python.tools.scrape_ftl_event_urls import name_facts

    name = str(listing.get("name") or "")
    uuid = str(listing["uuid"])
    facts = name_facts(name)
    return Entry(
        uuid=uuid,
        name=name,
        url=url or f"{FTL_RESULTS}{uuid}",
        weapon=facts.weapon,
        gender=facts.gender_word,
        categories=facts.categories,
        names_a_category=facts.names_a_category,
        rows=tuple(
            Row(
                name=str(r.get("name") or ""),
                place=r.get("place"),
                place_text=str(r.get("place_text") or ""),
                country=r.get("country") or None,
                age_mark=r.get("age_mark") or None,
            )
            for r in content.get("rows") or []
        ),
        competitors=content.get("competitors"),
        hints=dict(content.get("hints") or {}),
        excluded_rows=_side_rows(content.get("excluded_rows")),
        no_result_rows=_side_rows(content.get("no_result_rows")),
        keepable=facts.parsed and skip_reason is None,
        skip_reason=skip_reason or (None if facts.parsed else "unparseable name"),
        no_direct_elimination=bool(content.get("no_direct_elimination")),
    )


def _side_rows(rows: Any) -> tuple[Row, ...]:
    """FR-196: a list of the content that is not a row for the validation."""
    return tuple(
        Row(
            name=str(r.get("name") or ""),
            place=None,
            place_text=str(r.get("place_text") or ""),
            country=r.get("country") or None,
            age_mark=r.get("age_mark") or None,
        )
        for r in rows or []
    )


def _walkover(e: Entry) -> Entry:
    """ADR-066, ADR-130 §7: the one fencer of an entry with an empty place has
    place 1, as the parser gives it. A place text ("DNF") is no walkover."""
    if len(e.rows) != 1 or e.rows[0].place is not None or e.rows[0].place_text.strip():
        return e
    return replace(e, rows=(replace(e.rows[0], place=1),), walkover=True)


def _is_pol(row: Row) -> bool:
    return row.place is not None and (row.country or "").strip().upper() in ("POL", "PL")


def _same_group(a: Entry, b: Entry) -> bool:
    """The same weapon and gender. An unknown weapon or a name with no gender
    word agrees with each."""
    weapon = a.weapon is None or b.weapon is None or a.weapon == b.weapon
    gender = a.gender is None or b.gender is None or a.gender == b.gender
    return weapon and gender


def _finding(check: str, e: Entry, text: str, **more: Any) -> dict:
    return {"check": check, "uuid": e.uuid, "name": e.name, "text": text, **more}


def _no_place_reason(e: Entry) -> str:
    texts = sorted({r.place_text.strip().upper() for r in e.rows} & set(NO_RESULT_TEXTS))
    said = f"the place text is {', '.join(texts)}" if texts else "no place text"
    return f"no result (no fencer of {len(e.rows)} has a place: {said})"


def _kinds(entries: Sequence[Entry], skip: set[str], process: set[str]) -> dict[str, Verdict]:
    """C2. The entries are taken from the smallest, so each entry that can
    prove a pool round has its kind first. Only an entry with results gives a
    final place."""
    verdicts = {e.uuid: Verdict(e) for e in entries}
    order = sorted((e for e in entries if e.url not in skip), key=lambda e: len(e.placed))
    for e in order:
        v = verdicts[e.uuid]
        if e.no_direct_elimination:
            v.kind = POOL_ROUND
            continue
        if not e.placed:
            v.kind = NO_PLACE
            continue
        holders = [
            o
            for o in entries
            if o is not e
            and o.url not in skip
            and verdicts[o.uuid].kind == RESULTS
            and o.placed
            and len(o.placed) < len(e.placed)
            and _same_group(o, e)
        ]
        final: set[str] = set().union(*(o.placed for o in holders)) if holders else set()
        if e.url not in process and e.placed <= final:
            v.kind = POOL_ROUND
            v.covered_by = [o.name for o in holders if o.placed & e.placed]
        else:
            v.kind = RESULTS
    return verdicts


def _pattern_agrees(v: Verdict, rule: OrganizerRule = EVF_RULE) -> bool:
    """C3. Fewer than four placed fencers say nothing. An organizer with no
    count at place 3 says nothing too."""
    if rule.third is None or v.placed < MIN_PLACED_FOR_THE_PATTERN:
        return True
    return v.third == (1 if v.kind == POOL_ROUND else rule.third)


def _same_weapon(a: Entry, b: Entry) -> bool:
    return a.weapon is None or b.weapon is None or a.weapon == b.weapon


def _pool_sign(e: Entry) -> bool:
    """The name says that the entry is most probably a pool round: it gives no
    age category, or it has a word for both genders. A sign, never the answer:
    the fencers give the answer (the user, 20 Dec 2026)."""
    from python.tools.scrape_ftl_event_urls import GENDER_FEMALE, GENDER_MALE, MIKST_PATTERN

    both = bool(GENDER_FEMALE.search(e.name)) and bool(
        GENDER_MALE.search(GENDER_FEMALE.sub(" ", e.name))
    )
    return not e.names_a_category or both or bool(MIKST_PATTERN.search(e.name))


def _spws_kinds(entries: Sequence[Entry], verdicts: dict[str, Verdict], skip: set[str]) -> None:
    """The SPWS rule (the user, 20 Dec 2026): the pool round of a weapon holds
    all fencers of the weapon. The rule reads the fencers and the weapon, never
    the gender: the gender field and the gender word of the name can be wrong.

    An entry is a pool round when it holds each fencer with a place of two or
    more smaller entries of its weapon. With one other entry, or with an entry
    of the same fencers, the name must have a pool sign too. A fencer of the pool round with no row in a different
    entry has no result (D5 B): `Verdict.without_a_bracket` counts them.

    An entry alone in its weapon says that the source is not complete, because
    an SPWS event has a pool round for each weapon. It waits while the event is
    open, with each name (D9 A). After the end of the event, it is a finding
    when its name has a pool sign (D4 A), and it holds results if not."""
    live = [e for e in entries if e.url not in skip and e.placed]
    for e in live:
        v = verdicts[e.uuid]
        others = [o for o in live if o is not e and _same_weapon(o, e)]
        if not others:
            v.alone_in_its_weapon = v.kind == RESULTS
            v.alone_with_a_pool_sign = v.kind == RESULTS and _pool_sign(e)
            continue
        inside = set().union(*(o.placed for o in others))
        if not inside <= e.placed:
            continue
        # The pool round is larger than each bracket. Two entries with the same
        # fencers, or one bracket only, do not say which one is the pool round:
        # then the name must have a pool sign too.
        larger = all(len(e.placed) > len(o.placed) for o in others)
        if not (larger and len(others) >= 2) and not _pool_sign(e):
            continue
        rows = set().union(
            *({r.key for r in (*o.rows, *o.excluded_rows, *o.no_result_rows)} for o in others)
        )
        v.kind = POOL_ROUND
        v.covered_by = [o.name for o in others]
        v.without_a_bracket = len(e.placed - rows)


def validate(
    entries: Iterable[Entry],
    *,
    event_over: bool,
    overrides: Mapping[str, Any] | None = None,
    international: bool = True,
    organizer: str = "EVF",
) -> Report:
    """The report for the entries of one source. `event_over` is False while a
    listing that is not final holds its event open (lifecycle.holds_open): then
    an entry with the pool pattern and no proof waits. `overrides` is the answer
    of the administrator, {"skip": [link], "process": [link]}. The domestic
    route gives `international=False`: its keep rule gives one source for each
    category (ADR-076), and a category comes from the birth year. `organizer`
    is the code of the organizer of the event: it gives the row of
    `ORGANIZER_RULES`."""
    rule = ORGANIZER_RULES.get(organizer, EVF_RULE)
    entries = [_walkover(e) for e in entries]
    overrides = overrides or {}
    skip = {str(u) for u in overrides.get("skip") or []}
    process = {str(u) for u in overrides.get("process") or []}
    verdicts = _kinds(entries, skip, process)
    if rule.pool_round == POOL_HOLDS_THE_WEAPON:
        _spws_kinds(entries, verdicts, skip)
    report = Report([verdicts[e.uuid] for e in entries])
    if organizer not in ORGANIZER_RULES:  # D8 A
        report.warnings.append(
            {
                "check": "organizer",
                "uuid": None,
                "name": None,
                "hint": "organizer",
                "text": f"The organizer {organizer!r} has no rule. The run used the rule of EVF.",
            }
        )

    for v in report.verdicts:
        e = v.entry
        if e.url in skip:
            v.kind, v.state, v.reason, v.answered = RESULTS, ADMIN_SKIP, ADMIN_SKIP, "skip"
            continue
        if e.url in process and e.keepable and e.weapon is not None:
            v.state, v.answered = KEPT, "process"
            continue
        if v.kind == NO_PLACE:
            v.state, v.reason = NO_PLACE, _no_place_reason(e)
            continue
        if v.kind == POOL_ROUND and rule.pool_round == NO_POOL_ROUND:
            v.state = OPEN
            v.reason = f"a pool round by its fencers, and {organizer} has no pool round"
            report.findings.append(
                _finding(
                    "C2",
                    e,
                    f"{e.name!r} is a pool round by its fencers, and an event of {organizer} "
                    f"has no pool round. {ANSWER}",
                )
            )
            continue
        if v.kind == POOL_ROUND and e.no_direct_elimination:
            v.state, v.reason = POOL_ROUND, PAGE_POOL_ROUND
            continue
        if v.kind == POOL_ROUND:
            v.state = POOL_ROUND
            v.reason = (
                f"pool round ({v.placed} fencers, each with a final place in: "
                f"{', '.join(v.covered_by)})"
            )
            if v.without_a_bracket:  # D5 B
                v.reason = f"pool round ({v.placed} fencers, in: {', '.join(v.covered_by)})"
                report.warnings.append(
                    _finding(
                        "C4",
                        e,
                        f"{e.name!r}: {v.without_a_bracket} fencer(s) of the pool round have no "
                        "row in a different entry of the weapon, and get no result.",
                        hint="pool",
                        count=v.without_a_bracket,
                    )
                )
            if not _pattern_agrees(v, rule):
                report.findings.append(
                    _finding(
                        "C3",
                        e,
                        f"{e.name!r} is a pool round by its fencers, and it has {v.third} "
                        f"fencers at place 3. A pool round has one. {ANSWER}",
                    )
                )
            continue
        if v.alone_in_its_weapon and not event_over:  # D9 A
            v.state, v.reason = WAITS, WAITS_REASON
            continue
        if v.alone_with_a_pool_sign:  # D4 A
            v.state = OPEN
            v.reason = "alone in its weapon, and the name says a pool round"
            report.findings.append(
                _finding(
                    "C3",
                    e,
                    f"{e.name!r} is the one entry of its weapon ({v.placed} fencers with a "
                    "place), and its name says a pool round. The source has no direct "
                    f"elimination of the weapon. {ANSWER}",
                )
            )
            continue
        if not _pattern_agrees(v, rule):
            if v.third == 1 and not event_over:
                v.state, v.reason = WAITS, WAITS_REASON
                continue
            v.state = OPEN
            v.reason = "the place pattern disagrees with the kind"
            report.findings.append(
                _finding(
                    "C3",
                    e,
                    f"{e.name!r} holds results by its fencers ({v.placed} with a place, and "
                    f"not each of them in a smaller entry), and it has {v.third} fencer(s) at "
                    "place 3. An entry with results has two. It can be a pool round whose "
                    f"direct elimination is absent from the source. {ANSWER}",
                )
            )
            continue
        if not (e.keepable and e.weapon is not None):
            v.state, v.reason = NOT_KEPT, e.skip_reason or "the name gives no weapon"
            continue
        v.state = KEPT

    kept = report.kept
    covered_elsewhere = [v.entry for v in report.verdicts if v.state in (WAITS, OPEN, ADMIN_SKIP)]
    for v in report.verdicts:  # C4
        if v.state != NOT_KEPT:
            continue
        e = v.entry
        holders = [k.entry for k in kept if _same_group(k.entry, e)]
        holders += [o for o in covered_elsewhere if _same_group(o, e)]
        final: set[str] = set().union(*(o.placed for o in holders)) if holders else set()
        lost = e.placed - final
        if lost:
            report.findings.append(
                _finding(
                    "C4",
                    e,
                    f"{e.name!r} holds results, and the run cannot keep it ({v.reason}). "
                    f"{len(lost)} of its {v.placed} fencers with a place have no final place "
                    f"in a kept entry. {ANSWER}",
                    count=len(lost),
                )
            )
    if international:  # C5
        for i, a in enumerate(kept):
            for b in kept[i + 1 :]:
                if not _same_group(a.entry, b.entry):
                    continue
                twice = a.entry.placed & b.entry.placed
                if twice:
                    report.findings.append(
                        _finding(
                            "C5",
                            a.entry,
                            f"{len(twice)} fencer(s) have a final place in {a.entry.name!r} and "
                            f"in {b.entry.name!r}. One of the two is not a result. {ANSWER}",
                            count=len(twice),
                            other=b.entry.name,
                        )
                    )
    for v in report.verdicts:
        e = v.entry
        if v.state == ADMIN_SKIP:
            continue
        if e.competitors is not None and e.competitors != len(e.rows):  # C6
            text = (
                f"{e.name!r}: the source gives {e.competitors} competitors and "
                f"{len(e.rows)} result rows."
            )
            if v.state == KEPT and v.answered is None:
                report.findings.append(_finding("C6", e, f"{text} {ANSWER}"))
            else:
                report.warnings.append(_finding("C6", e, text, hint="count"))
        if e.walkover:
            report.warnings.append(
                _finding(
                    "walkover",
                    e,
                    f"{e.name!r}: one fencer with an empty place gets place 1 (a walkover).",
                    hint="walkover",
                )
            )
        report.warnings.extend(_hint_warnings(e))  # C7
        if international and v.state == KEPT:  # C8
            _age_marks(v, report)
    return report


def _hint_warnings(e: Entry) -> list[dict]:
    """C7. The fields of the source against the name. An absent key is no hint."""
    out = []
    hints = e.hints
    if "gender" in hints:
        said = str(hints.get("gender") or "").strip().lower()
        if said in _FIELD_GENDER and _FIELD_GENDER[said] != e.gender:
            out.append(
                _finding(
                    "C7",
                    e,
                    f"{e.name!r}: the field gender says {hints.get('gender')!r}, and the name "
                    f"says {e.gender or 'no gender'}.",
                    hint="gender",
                )
            )
    if "weapon" in hints and e.weapon is not None:
        said = _FIELD_WEAPON.get(str(hints.get("weapon") or "").strip().lower())
        if said is not None and said != e.weapon:
            out.append(
                _finding(
                    "C7",
                    e,
                    f"{e.name!r}: the field weapon says {hints.get('weapon')!r}, and the name "
                    f"says {e.weapon}.",
                    hint="weapon",
                )
            )
    if "age" in hints:
        text = str(hints.get("age") or "").strip()
        if not text:
            out.append(_finding("C7", e, f"{e.name!r}: the field age is empty.", hint="age"))
        else:
            said = _age_category(text)
            if said is not None and e.names_a_category and said not in e.categories:
                out.append(
                    _finding(
                        "C7",
                        e,
                        f"{e.name!r}: the field age says {text!r} ({said}), and the name says "
                        f"{', '.join(e.categories)}.",
                        hint="age",
                    )
                )
    return out


def _age_category(text: str) -> str | None:
    """The age category of an age field ("Vet-50" is V2), or None for a text
    with no age."""
    from python.tools.scrape_ftl_event_urls import _vet_age_to_vcat

    m = _AGE_NUMBER.search(text)
    return _vet_age_to_vcat(m.group(1)) if m else None


def _age_marks(v: Verdict, report: Report) -> None:
    """C8 and D3 A: the category of a kept entry is the youngest category that
    its name gives. The report names each fencer with a different age mark."""
    e = v.entry
    v.category = min(e.categories) if e.names_a_category and e.categories else None
    marks = Counter(f"V{r.age_mark}" for r in e.rows if r.age_mark is not None)
    v.marks = dict(sorted(marks.items()))
    if v.category is None:
        return
    v.other_marks = [
        r.name for r in e.rows if r.age_mark is not None and f"V{r.age_mark}" != v.category
    ]
    if v.other_marks:
        report.warnings.append(
            _finding(
                "C8",
                e,
                f"{e.name!r} is stored under {v.category}, and {len(v.other_marks)} of its "
                f"fencers have a different age mark ({', '.join(f'{n} {k}' for k, n in v.marks.items())}).",
                hint="age marks",
                count=len(v.other_marks),
            )
        )
