"""The listings that the Final Results API does not give, from local files.

Plan: doc/plans/budapest-listings-from-screenshots-2026-11-29.html (rev 2, signed
29 Nov 2026). A listing of Fencing Time without the status Finished is absent from
the Final Results API (I79). Its rows come from a JSON file that the operator writes
from a screenshot of its final ranking. The file stays on this computer, in
``local-inputs/ftl/<the ID of the Tournament Events List>/`` of the checkout. Git
ignores the folder, because the rows name fencers and the repository is public.

Each file holds the title of the listing, the URL of its results page as the
operator pasted it, and its rows::

    {"title": "Vet-50 Women's Foil",
     "url": "https://www.fencingtimelive.com/events/results/<ID>",
     "results": [{"place": 1, "name": "SURNAME Name", "country": "HUN"}, ...]}

The URL is the evidence of the results (the user, 29 Nov 2026): the route writes it
into ``tbl_tournament.url_results`` as it is, and no tool reads it. A file with no
URL still gives its rows, with a problem for the admin. A refusal names the file,
never a fencer.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from python.pipeline.core.contract import SourceRefused
from python.pipeline.ir import ParsedTournament

DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "local-inputs" / "ftl"
ROOT = DEFAULT_ROOT
SOURCE = "file"
_ID = re.compile(r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{32})(?![0-9A-Fa-f])")


@dataclass
class LocalListing:
    """One local file: the listing it gives, and what is wrong with it."""

    title: str
    url: str | None
    uuid: str
    file: str
    parsed: ParsedTournament
    problems: list[str] = field(default_factory=list)


def _refuse(message: str) -> SourceRefused:
    return SourceRefused("local_file", message)


def tournament_id(url: str | None) -> str | None:
    """The FTL tournament ID in a URL, in upper case, or None."""
    found = _ID.search(url or "")
    return found.group(1).upper() if found else None


def _read(path: Path) -> LocalListing:
    from python.scrapers import file_import

    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise _refuse(f"The local file {path.name} is not JSON ({type(e).__name__}).") from e
    if not isinstance(data, dict):
        raise _refuse(f"The local file {path.name} is not a JSON object.")
    title = str(data.get("title") or "").strip()
    if not title:
        raise _refuse(f"The local file {path.name} has no title of its listing.")
    url = str(data.get("url") or "").strip() or None
    problems: list[str] = []
    if url is None:
        uuid = f"file:{path.stem}"
        problems.append(
            f"The local file {path.name} ({title}) has no URL of its results page. "
            "Its rows are read, and its tournament gets no URL."
        )
    else:
        found = tournament_id(url)
        if found is None:
            raise _refuse(
                f"The URL of the local file {path.name} ({title}) names no tournament ID."
            )
        uuid = found
    try:
        parsed = file_import.parse(raw, path.name, source_url=url)
    except (KeyError, TypeError, ValueError) as e:
        raise _refuse(
            f"The rows of the local file {path.name} ({title}) cannot be read ({type(e).__name__})."
        ) from e
    return LocalListing(title, url, uuid, path.name, parsed, problems)


def read_folder(schedule_uuid: str, *, root: Path | None = None) -> list[LocalListing]:
    """The local files of one Tournament Events List, in the order of their names.
    No folder gives no listing. Two files of one tournament are refused."""
    folder = (root or ROOT) / str(schedule_uuid).upper()
    if not folder.is_dir():
        return []
    listings = [_read(path) for path in sorted(folder.glob("*.json"))]
    seen: dict[str, str] = {}
    for listing in listings:
        if listing.uuid in seen:
            raise _refuse(
                f"The local files {seen[listing.uuid]} and {listing.file} give one tournament "
                f"({listing.uuid}). Keep one of them."
            )
        seen[listing.uuid] = listing.file
    return listings
