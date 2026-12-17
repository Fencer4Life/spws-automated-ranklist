"""A test event with the structure of an EVF circuit event whose fields are wrong.

ADR-130 (the content validation of the ingest). The structure is that of the
event that showed the defect: 35 entries, 23 with results, 8 pool rounds and 4
entries of one fencer with the place text "DNF". 29 entries have a field
`gender` that disagrees with the name, 14 a field `weapon` that disagrees, and
22 an empty field `age`. Each name of a fencer is invented: the generator makes
it from letters, and no row comes from a source.

`bodies()` gives the answers of the Final Results API for the event, for
httpx.MockTransport. `SPEC` is the list of the entries.
"""

from __future__ import annotations

T = "ABCDEF0123456789ABCDEF0123456789"
SCHEDULE = f"https://www.fencingtimelive.com/tournaments/eventSchedule/{T}#today"
RESULTS = "https://www.fencingtimelive.com/events/results/"

# The fencers of each weapon, gender and age category.
GROUPS = {
    ("EPEE", "M"): {"V0": 8, "V1": 27, "V2": 38, "V3": 23, "V4": 7},
    ("EPEE", "F"): {"V0": 1, "V1": 8, "V2": 14, "V3": 5, "V4": 1},
    ("FOIL", "M"): {"V0": 2, "V1": 13, "V2": 15, "V3": 10, "V4": 3},
    ("FOIL", "F"): {"V1": 1, "V2": 5, "V3": 2, "V4": 1},
    ("SABRE", "M"): {"V0": 3, "V1": 6, "V2": 15, "V3": 6, "V4": 9},
    ("SABRE", "F"): {"V1": 6, "V2": 8, "V3": 1, "V4": 1},
}

RES, POOL, DNF = "results", "pool round", "no place"

# name, field gender, field weapon, field age, kind, weapon, gender, the age
# categories of its fencers, the difference of the competitor count.
SPEC = [
    ("V2 Men’s épée", "Mens", "Epee", "Vet-50", RES, "EPEE", "M", ["V2"], 0),
    ("V3 Men’s épée direct", "Mixed", "Foil", None, RES, "EPEE", "M", ["V3"], 0),
    ("V4 Men’s épée direct", "Mixed", "Foil", None, RES, "EPEE", "M", ["V4"], 0),
    ("V0 Women’s épée direct", "Mixed", "Foil", None, DNF, "EPEE", "F", ["V0"], 0),
    ("V1 Women’s épée direct", "Mixed", "Foil", None, RES, "EPEE", "F", ["V1", "V0"], 0),
    ("V2 Women’s épée direct", "Mixed", "Foil", None, RES, "EPEE", "F", ["V2"], 0),
    ("V3 Women’s épée direct", "Mixed", "Foil", None, RES, "EPEE", "F", ["V3", "V4"], 0),
    ("V4 Women’s épée direct", "Mixed", "Foil", None, DNF, "EPEE", "F", ["V4"], 0),
    ("V1 Men’s épée", "Mixed", "Epee", "Vet-40", POOL, "EPEE", "M", ["V1", "V0"], 1),
    ("V0 Men's épée direct", "Mixed", "Foil", None, RES, "EPEE", "M", ["V0"], 0),
    ("V1 Men's épée direct", "Mixed", "Foil", None, RES, "EPEE", "M", ["V1"], 0),
    ("V3-4 Men’s épée", "Mixed", "Epee", "Vet-70", POOL, "EPEE", "M", ["V3", "V4"], 1),
    (
        "V0-4 Women’s épée",
        "Mixed",
        "Epee",
        "Vet-70",
        POOL,
        "EPEE",
        "F",
        ["V0", "V1", "V2", "V3", "V4"],
        0,
    ),
    ("V0 V1 Men’s foil", "Mixed", "Foil", "Vet-40", POOL, "FOIL", "M", ["V1", "V0"], 0),
    ("V2 Men’s foil", "Mens", "Foil", "Vet-50", RES, "FOIL", "M", ["V2"], 0),
    ("V0 Men's foil direct eloimination", "Mixed", "Foil", None, RES, "FOIL", "M", ["V0"], 0),
    ("V1 Men's foil direct eloimination", "Mixed", "Foil", None, RES, "FOIL", "M", ["V1"], 0),
    ("V3-4 Men’s foil", "Mixed", "Foil", "Vet-70", POOL, "FOIL", "M", ["V3", "V4"], 0),
    (
        "V1-4 Women’s foil",
        "Mixed",
        "Foil",
        "Vet-70",
        POOL,
        "FOIL",
        "F",
        ["V1", "V2", "V3", "V4"],
        0,
    ),
    ("V4 Men’s foil direct", "Mixed", "Foil", None, RES, "FOIL", "M", ["V4"], 0),
    ("V4 Women’s foil direct", "Mixed", "Foil", None, DNF, "FOIL", "F", ["V4"], 0),
    ("V3-4 Women’s foil direct", "Mixed", "Foil", None, RES, "FOIL", "F", ["V3", "V4"], 0),
    ("V1-2 Women’s foil direct", "Mixed", "Foil", None, RES, "FOIL", "F", ["V2", "V1"], 0),
    ("V1 Women’s foil direct", "Mixed", "Foil", None, DNF, "FOIL", "F", ["V1"], 0),
    ("V3 Men’s foil direct", "Mens", "Foil", None, RES, "FOIL", "M", ["V3"], 0),
    ("V0-1 Men's Sabre", "Mixed", "Saber", "Vet-40", POOL, "SABRE", "M", ["V1", "V0"], 0),
    ("V2 Men's Sabre", "Mens", "Saber", "Vet-50", RES, "SABRE", "M", ["V2"], 0),
    ("V2-4 Women's Sabre", "Mixed", "Saber", "Vet-70", POOL, "SABRE", "F", ["V2", "V3", "V4"], 0),
    ("V1 Women's Sabre", "Mixed", "Foil", None, RES, "SABRE", "F", ["V1"], 0),
    ("V0 Men's sabre", "Mixed", "Foil", None, RES, "SABRE", "M", ["V0"], 0),
    ("V1 Men's sabre", "Mixed", "Foil", None, RES, "SABRE", "M", ["V1"], 0),
    ("V4 Men's Sabre", "Mens", "Saber", "Vet-70", RES, "SABRE", "M", ["V4"], 0),
    ("V3 Men's Sabre", "Mens", "Saber", "Vet-60", RES, "SABRE", "M", ["V3"], 0),
    ("V2 Women's Sabre", "Mixed", "Foil", None, RES, "SABRE", "F", ["V2"], 0),
    ("V3-4 Women's Sabre", "Mixed", "Foil", None, RES, "SABRE", "F", ["V3", "V4"], 0),
]

# The entries whose first fencer has no age mark in the surname.
NO_MARK = {"V2 Men’s épée", "V2 Women’s épée direct"}
COUNTRIES = ("POL", "GER", "POL", "HUN", "CZE", "POL", "GBR", "ITA")
FIRST = {"M": ("Jan", "Piotr", "Adam", "Marek"), "F": ("Anna", "Ewa", "Maria", "Zofia")}


def uuid_of(index: int) -> str:
    return f"{index + 1:02X}" * 16


def _letters(n: int) -> str:
    out = ""
    while True:
        out = "abcdefghijklmnopqrstuvwxyz"[n % 26] + out
        n = n // 26 - 1
        if n < 0:
            return out


def fencers() -> dict[tuple[str, str, str], list[dict]]:
    """The invented fencers of each weapon, gender and age category."""
    out: dict[tuple[str, str, str], list[dict]] = {}
    serial = 0
    for (weapon, gender), cats in GROUPS.items():
        for cat, count in cats.items():
            group = []
            for i in range(count):
                group.append(
                    {
                        "surname": f"Zmyślon{_letters(serial)}",
                        "first": FIRST[gender][i % 4],
                        "country": COUNTRIES[serial % len(COUNTRIES)],
                        "cat": cat,
                    }
                )
                serial += 1
            out[(weapon, gender, cat)] = group
    return out


def _places(count: int, kind: str) -> list[str]:
    if kind == DNF:
        return ["DNF"] * count
    if kind == POOL or count < 4:
        return [str(i + 1) for i in range(count)]
    return ["1", "2", "3T", "3T", *(str(i + 1) for i in range(4, count))]


def entry_rows(spec: tuple) -> list[dict]:
    """The fencers of one entry with their place texts, in the sequence of the places."""
    name, _fg, _fw, _fa, kind, weapon, gender, cats, _delta = spec
    people = [f for cat in cats for f in fencers()[(weapon, gender, cat)]]
    rows = []
    for i, (f, place) in enumerate(zip(people, _places(len(people), kind), strict=True)):
        marked = not (name in NO_MARK and i == 0)
        last = f"{f['surname']} ({f['cat'][1]})" if marked else f["surname"]
        rows.append({"last": last, "first": f["first"], "country": f["country"], "place": place})
    return rows


def bodies(*, only: set[str] | None = None, change=None) -> dict:
    """The answers of the API for the event. `only` keeps the entries with
    these names. `change(name, entry, rows)` can change one entry."""
    listed = []
    out: dict = {}
    for index, spec in enumerate(SPEC):
        name, f_gender, f_weapon, f_age, _kind, _w, _g, _cats, delta = spec
        if only is not None and name not in only:
            continue
        uuid = uuid_of(index)
        rows = entry_rows(spec)
        entry = {
            "event_id": uuid,
            "name": name,
            "age": f_age,
            "gender": f_gender,
            "weapon": f_weapon,
            "date": "2026-12-12",
            "time": "09:00",
            "size": len(rows) + delta,
            "started": True,
            "finished": True,
            "is_team": False,
        }
        if change is not None:
            change(name, entry, rows)
        listed.append(entry)
        out[f"/v2/events/{uuid}/fencers"] = [
            {
                "competitor_id": f"c{index}-{i}",
                "id": f"x{index}-{i}",
                "first_name": r["first"],
                "last_name": r["last"],
                "country": r["country"],
            }
            for i, r in enumerate(rows)
        ]
        out[f"/v2/events/{uuid}/results"] = [
            {"competitor_id": f"c{index}-{i}", "place": r["place"], "excluded": False}
            for i, r in enumerate(rows)
        ]
    out[f"/v2/tournaments/{T}/events"] = listed
    return out


def uuid_by_name(name: str) -> str:
    return uuid_of(next(i for i, s in enumerate(SPEC) if s[0] == name))


def names_of(kind: str) -> list[str]:
    return [s[0] for s in SPEC if s[4] == kind]
