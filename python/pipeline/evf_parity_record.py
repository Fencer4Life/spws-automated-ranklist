"""The check records of the daily EVF parity check (FR-207, ADR-053).

One file for each event, ``<folder>/<season code>/<event code>.json``: what the last
comparison with EVF found, and the fingerprint of the PROD results that it compared.
The repository is public, so a record holds no name of a fencer and no result.

Tests: python/tests/test_evf_parity_record.py.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields
from datetime import date
from pathlib import Path
from typing import Any

OUTCOMES = ("not_compared", "matched", "differs", "accepted")
SETTLED = ("matched", "accepted")
_DATES = ("opened_on", "first_reported", "settled_on", "notice_on", "read_blocked_on")


class DamagedRecord(ValueError):
    """A file of the record folder is not a valid check record."""


@dataclass
class CheckRecord:
    event: str
    season: str
    opened_on: date  # the event is in scope for the days of the check from here too
    outcome: str = "not_compared"
    reason: str | None = None  # why the outcome is not_compared
    prod_fingerprint: str | None = None  # the PROD results of the last good comparison
    difference_fingerprint: str | None = None
    differences: int = 0
    evf_event: int | None = None
    first_reported: date | None = None
    settled_on: date | None = None
    settled_by: str | None = None  # the GitHub login that accepted
    notice_on: date | None = None  # the day of the last-day notice
    message_due: str | None = None  # the kind of a message that Telegram refused
    read_blocked_on: date | None = None  # EVF gave its bot-check page on this day

    def settled(self, fingerprint: str) -> bool:
        """True while PROD holds the results that the settled comparison saw."""
        return self.outcome in SETTLED and self.prod_fingerprint == fingerprint


def _sha256(rows: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(rows)).encode("utf-8")).hexdigest()


def prod_fingerprint(rows: list[dict[str, Any]]) -> str:
    """One value for the results that PROD holds for an event, in any sequence."""

    def number(value: Any) -> str:
        return "" if value is None else f"{float(value):.4f}"

    return _sha256(
        json.dumps(
            [r["w"], r["g"], r["v"], number(r["n"]), number(r["p"]), r["surname"], number(r["pts"])]
        )
        for r in rows
    )


def difference_fingerprint(lines: list[str]) -> str:
    """One value for the difference lines of an event, in any sequence."""
    return _sha256(line.strip() for line in lines)


def _load(path: Path) -> CheckRecord:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    if data.get("outcome") not in OUTCOMES:
        raise ValueError("unknown outcome")
    if data.get("event") != path.stem or data.get("season") != path.parent.name:
        raise ValueError("the event or the season is not the one of the path")
    known = {f.name for f in fields(CheckRecord)}
    values = {k: v for k, v in data.items() if k in known}
    for name in _DATES:
        if values.get(name) is not None:
            values[name] = date.fromisoformat(values[name])
    if values.get("opened_on") is None:
        raise ValueError("no opened_on")
    return CheckRecord(**values)


def read_records(folder: Path) -> dict[str, CheckRecord]:
    """Every record of the folder by event code. A damaged file is never read as an
    event with no record or as a settled one: it raises, with its path."""
    records: dict[str, CheckRecord] = {}
    for path in sorted(folder.glob("*/*.json")):
        try:
            records[path.stem] = _load(path)
        except (ValueError, TypeError) as exc:
            where = path.relative_to(folder).as_posix()
            raise DamagedRecord(f"{where} is not a valid check record") from exc
    return records


def write_record(folder: Path, record: CheckRecord) -> None:
    data = {k: str(v) if isinstance(v, date) else v for k, v in asdict(record).items()}
    path = folder / record.season / f"{record.event}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
