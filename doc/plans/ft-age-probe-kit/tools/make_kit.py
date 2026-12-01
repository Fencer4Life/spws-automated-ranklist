"""Make the probe kit of the plan doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html.

37 small FIE XML files for Fencing Time. Every file has the same three invented fencers and
the root of the files that the seed export writes today (the control file, number 01).
Each other file changes ONE thing, named in manifest.json:

    P1  the root Categorie            (files 01-24)
    P2  a custom name or a short name (files 25-28)
    P3  an empty Sexe                 (file 29)
    P4  birth dates of the fencers    (files 30-31)
    P5  the ages in the title         (files 32-37)

Run:  python3 make_kit.py
Writes ../files/*.xml, ../manifest.json and ../ft-age-probe-kit.zip.
"""

import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
FILES = KIT / "files"

# The same three invented fencers in every file: Fencing Time keeps each fencer it
# imports in its database for good (guide, pages 41 and 45), so the kit adds three.
# Each Nom carries a category marker as the real files do. The birth dates are for P4 only.
FENCERS = [
    (990001, "ZZPROBA (2)", "Alfa", "M", "15.03.1961"),
    (990002, "ZZPROBB (3)", "Beta", "M", "02.07.1962"),
    (990003, "ZZPROBC (3)", "Gamma", "F", "20.11.1960"),
]

NEUTRAL_TITLE = "PROBE KIT"


def one(text: str) -> str:
    return quoteattr(text)


def make_xml(
    file_id: str,
    *,
    categorie: str | None = "V",
    sexe: str = "M",
    title: str = NEUTRAL_TITLE,
    alt_name: str | None = None,
    short_title: str | None = None,
    birth_dates: bool = False,
) -> str:
    """One BaseCompetitionIndividuelle file. categorie None leaves the attribute out."""
    root: list[tuple[str, str]] = [
        ("Championnat", "SPWS"),
        ("ID", file_id),
        ("Arme", "E"),
        ("Sexe", sexe),
        ("Domaine", "N"),
        ("Federation", "POL"),
    ]
    if categorie is not None:
        root.append(("Categorie", categorie))
    if short_title is not None:
        root.append(("TitreCourt", short_title))
    root += [("TitreLong", title), ("Date", ""), ("DateFichierXML", "")]
    if alt_name is not None:
        root.append(("AltName", alt_name))
    root_text = "".join(f" {k}={one(v)}" for k, v in root)

    tireurs = []
    for n, (fid, nom, prenom, fsexe, born) in enumerate(FENCERS, 1):
        pairs = [("ID", str(fid)), ("Nom", nom), ("Prenom", prenom)]
        if birth_dates:
            pairs.append(("DateNaissance", born))
        pairs += [
            ("Sexe", fsexe),
            ("Club", ""),
            ("Nation", "POL"),
            ("Licence", ""),
            ("Statut", "N"),
            ("Classement", str(n)),
        ]
        tireurs.append("<Tireur" + "".join(f" {k}={one(v)}" for k, v in pairs) + " />")
    body = f"<BaseCompetitionIndividuelle{root_text}><Tireurs>{''.join(tireurs)}</Tireurs></BaseCompetitionIndividuelle>"
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE BaseCompetitionIndividuelle>\n{body}'


# (group, slug, what changes, what to look at, make_xml options)
SPECS: list[tuple[str, str, str, str, dict]] = []


def add(group: str, slug: str, change: str, look: str, **opts) -> None:
    SPECS.append((group, slug, change, look, opts))


P1_LOOK = "The age category in the import window"
add("P1", "V", 'Categorie="V" (the control: what every file of ours says today)', P1_LOOK, categorie="V")
for code in ("V40", "V50", "V60", "V70", "V80"):
    add("P1", code, f'Categorie="{code}"', P1_LOOK, categorie=code)
for code in ("VET", "VABC", "GV", "GRVET"):
    add("P1", code, f'Categorie="{code}"', P1_LOOK, categorie=code)
for n in range(5):
    add("P1", f"V{n}", f'Categorie="V{n}"', P1_LOOK, categorie=f"V{n}")
add("P1", "S", 'Categorie="S"', P1_LOOK, categorie="S")
add("P1", "empty", 'Categorie="" (empty)', P1_LOOK, categorie="")
add("P1", "absent", "no Categorie attribute", P1_LOOK, categorie=None)
for name in ("Vet-40", "Vet-50", "Vet-60", "Vet-70"):
    add("P1", name, f'Categorie="{name}" (the name Fencing Time shows)', P1_LOOK, categorie=name)
for name in ("Vet-80", "Vet-Combined"):
    add("P1", name, f'Categorie="{name}" (an addition for the combined category)', P1_LOOK, categorie=name)

NAME_LOOK = "The name of the event in the list of events"
add("P2", "AltName-ascii", 'AltName="ALTNAME TEST"', NAME_LOOK, alt_name="ALTNAME TEST")
add("P2", "TitreCourt-ascii", 'TitreCourt="SHORTNAME TEST"', NAME_LOOK, short_title="SHORTNAME TEST")
add("P2", "AltName-polish", 'AltName="SZPADA MĘŻCZYZN V2" (Polish letters)', NAME_LOOK, alt_name="SZPADA MĘŻCZYZN V2")
add("P2", "AltName-english", "AltName=\"Vet-60 Men's Epee\" (an apostrophe)", NAME_LOOK, alt_name="Vet-60 Men's Epee")

add("P3", "Sexe-empty", 'Sexe="" (empty), with two men and one woman in the file', "The gender in the import window", sexe="")

BORN_LOOK = "The age category in the import window. The three fencers are 64 to 66 years old in 2026."
add("P4", "birth-dates-V", 'Categorie="V" and a birth date on each fencer', BORN_LOOK, birth_dates=True)
add("P4", "birth-dates-absent", "no Categorie and a birth date on each fencer", BORN_LOOK, categorie=None, birth_dates=True)

TITLE_LOOK = "The age category in the import window"
for ages in ("40-49", "50-59", "60-69", "70+"):
    add("P5", f"title-{ages.replace('+', 'plus')}", f'TitreLong="Championnats du monde Vétérans {ages}"', TITLE_LOOK, title=f"Championnats du monde Vétérans {ages}")
add("P5", "title-Vet-60", 'TitreLong="Vet-60"', TITLE_LOOK, title="Vet-60")
add("P5", "title-V60", 'TitreLong="V60"', TITLE_LOOK, title="V60")


def main() -> None:
    FILES.mkdir(parents=True, exist_ok=True)
    for old in FILES.glob("*.xml"):
        old.unlink()
    manifest = []
    for number, (group, slug, change, look, opts) in enumerate(SPECS, 1):
        file_id = f"{number:02d}_{group}_{slug}"
        (FILES / f"{file_id}.xml").write_text(make_xml(file_id, **opts), encoding="utf-8")
        manifest.append({"n": number, "id": file_id, "group": group, "change": change, "look": look})
    (KIT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    zip_path = KIT / "ft-age-probe-kit.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(FILES.glob("*.xml")):
            z.write(f, arcname=f.name)
    print(f"{len(manifest)} files, {zip_path.stat().st_size} bytes zipped")


if __name__ == "__main__":
    main()
