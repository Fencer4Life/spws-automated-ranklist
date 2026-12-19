"""The participation list of an event (FR-196).

Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
release 2 (rev 2, signed 2026-12-19), with D1 = A of
doc/plans/participation-list-source-facts-2026-12-19.html.

One pure function: the entries of the content validation of a run in, one pair
for each fencer and weapon out, with the counts of each weapon. The user, 19 Dec
2026: "we take each name the API gives and count (fencer, weapon) pairs
eliminating duplicates". The key of a pair is the folded name, the country and
the weapon, so the pool rounds and the brackets of one weapon give one pair. A
pair has no fencer link and no birth year.

The rules of the builder (section 06 of the plan):

1. A pair with an excluded row has the mark EXCLUDED and is not counted
   (rule 6, point P1): "do not count such positions neither for Revenue nor
   for Refund".
2. A pair with a place in one entry has no mark and is counted.
3. Else a pair with DNF or DNQ has that mark and is counted.
4. Else the pair has the mark DNS and is not counted: a DNS row, or a fencer of
   the source with no result row in any entry of the weapon (D1 A).
5. The gender is the gender of an entry that names one; a mixed pool round
   names none.
6. The age category is the own age mark of a row (I13: the mark that Fencing
   Time puts in the name), else the one category of a bracket of the pair,
   else the one category of a pool round, else empty. A pool of V0 and V1 can
   have the name of one category ("V1 Men's épée").
7. Rev 4: the pair keeps the status of Fencing Time: Scratched for a scratched
   row with no result in its entry, also when the pair is counted (a change of
   category); CheckedIn for a checked-in fencer with no result in the weapon.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from python.pipeline import content_validation as cv

MARKS = ("DNF", "DNQ", "DNS", "EXCLUDED")
STATUSES = ("Scratched", "CheckedIn")
COUNTED_MARKS = (None, "DNF", "DNQ")


@dataclass(frozen=True)
class Pair:
    """One fencer and one weapon of an event."""

    weapon: str
    name: str
    country: str | None
    gender: str | None
    category: str | None
    mark: str | None
    key: str
    url: str | None
    # Rev 4: the status of Fencing Time: Scratched, CheckedIn or None.
    status: str | None = None

    @property
    def counted(self) -> bool:
        return self.mark in COUNTED_MARKS


@dataclass(frozen=True)
class Participation:
    """The pairs of an event, in the sequence of weapon and key, and the counts
    of each weapon: names from the API, pairs, counted pairs, DNS, EXCLUDED."""

    pairs: list[Pair]
    counts: dict[str, dict[str, int]]


def _seen(entries: Iterable[cv.Entry]):
    """Each row with its entry and its kind: result, excluded or no result."""
    for e in entries:
        e = cv._walkover(e)
        for r in e.rows:
            yield e, r, "result"
        for r in e.excluded_rows:
            yield e, r, "excluded"
        for r in e.no_result_rows:
            yield e, r, "none"


def _mark(found: list[tuple[cv.Entry, cv.Row, str]]) -> str | None:
    if any(kind == "excluded" for _, _, kind in found):
        return "EXCLUDED"
    results = [r for _, r, kind in found if kind == "result"]
    if any(r.place is not None for r in results):
        return None
    texts = {r.place_text.strip().upper() for r in results}
    for mark in ("DNF", "DNQ"):
        if mark in texts:
            return mark
    return "DNS"


def _status(found: list[tuple[cv.Entry, cv.Row, str]]) -> str | None:
    """Rev 4: Scratched for a scratched row with no result in its entry, also
    when the pair is counted. CheckedIn for a checked-in row with no result in
    the weapon. Scratched wins."""
    texts = {r.place_text.strip() for _, r, kind in found if kind == "none"}
    if "Scratched" in texts:
        return "Scratched"
    if "CheckedIn" in texts and _mark(found) == "DNS":
        return "CheckedIn"
    return None


def _one(values: Iterable[str | None]) -> str | None:
    return next((v for v in values if v), None)


def build(entries: Iterable[cv.Entry], pools: Collection[str] = ()) -> Participation:
    """The pairs and the counts of the entries of one run. `pools` are the
    uuids of the entries that the content validation calls a pool round."""
    by_key: dict[tuple[str, str], list[tuple[cv.Entry, cv.Row, str]]] = defaultdict(list)
    names: dict[str, int] = defaultdict(int)
    for e, r, kind in _seen(entries):
        if e.weapon is None:
            continue
        names[e.weapon] += 1
        by_key[(e.weapon, r.key)].append((e, r, kind))

    pairs = []
    for (weapon, key), found in sorted(by_key.items()):
        # The name is the text of the API: a result row before the other kinds.
        ordered = sorted(found, key=lambda x: x[2] != "result")
        first_entry, first_row, _ = ordered[0]
        single = [e for e, _, _ in found if len(e.categories) == 1]
        # I13: a bracket before a pool round; Python's sort is stable.
        single.sort(key=lambda e: e.uuid in pools)
        own = _one(f"V{r.age_mark}" if r.age_mark else None for _, r, _ in found)
        pairs.append(
            Pair(
                weapon=weapon,
                name=first_row.name,
                country=(first_row.country or "").strip().upper() or None,
                gender=_one(e.gender for e, _, _ in found),
                category=own or (single[0].categories[0] if single else None),
                mark=_mark(found),
                key=key,
                url=(single[0] if single else first_entry).url,
                status=_status(found),
            )
        )

    counts: dict[str, dict[str, int]] = {}
    for weapon in sorted(names):
        of = [p for p in pairs if p.weapon == weapon]
        counts[weapon] = {
            "names": names[weapon],
            "pairs": len(of),
            "counted": sum(p.counted for p in of),
            "dns": sum(p.mark == "DNS" for p in of),
            "excluded": sum(p.mark == "EXCLUDED" for p in of),
            "scratched": sum(p.status == "Scratched" for p in of),
        }
    return Participation(pairs, counts)


def rows(pairs: Iterable[Pair]) -> list[dict]:
    """The rows of the plan operation replace_event_participants: the fields of
    tbl_event_participant, no fencer and no birth year."""
    return [
        {
            "weapon": p.weapon,
            "name": p.name,
            "country": p.country,
            "gender": p.gender,
            "category": p.category,
            "mark": p.mark,
            "key": p.key,
            "url": p.url,
            "status": p.status,
        }
        for p in pairs
    ]
