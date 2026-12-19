"""FTP.01-19: the workflow "fencer to PROD" (ADR-129 release 2, C8 and C9, D13 A).

A save, a merge or a delete of a fencer on CERT goes to PROD. The send reads
CERT, asks PROD for a dry run, applies, and writes the state on CERT. All names
are invented.

FTP.14-19 (ADR-129, amendment of 2026-12-18; plan
promote-waits-for-fencer-sends-plan-2026-12-18, D1 A): the ingest again starts
only after the last new fencer of the run is done. On 18 Dec 2026 seven saves
started seven ingests again, five stopped red, and the first send said "Then
send promote." while six fencers still waited.
"""

from __future__ import annotations

from typing import Any

import pytest

from python.pipeline.promotion import fencer_to_prod as ftp

FENCER = {
    "id_fencer": 381,
    "txt_surname": "GRABOWIECKI",
    "txt_first_name": "Sławomir",
    "int_birth_year": 1973,
    "bool_birth_year_estimated": False,
    "enum_gender": "M",
    "txt_nationality": "POL",
    "json_name_aliases": ["GRABOWIECKI Slawomir"],
}


class Cert:
    def __init__(
        self,
        row: dict | None,
        fencer: dict | None = None,
        runs: list[dict] | None = None,
        waits: list[dict] | None = None,
    ):
        self.row = row
        self._fencer = fencer
        self.runs = runs or []
        #: The new fencers of the event that still wait after this send.
        self.waits = waits or []
        self.finished: list[tuple[int, str, str | None]] = []
        self.asked: list[int] = []

    def send_row(self, id_fencer: int) -> dict | None:
        return self.row

    def fencer(self, id_fencer: int) -> dict | None:
        return self._fencer

    def finish(self, id_fencer: int, state: str, reason: str | None) -> None:
        self.finished.append((id_fencer, state, reason))

    def runs_to_ingest_again(self, id_fencer: int) -> list[dict]:
        self.asked.append(id_fencer)
        return self.runs

    def waiting_fencers(self, event_code: str) -> list[dict]:
        return list(self.waits)


class Prod:
    def __init__(self, *answers: Any):
        self.answers = list(answers)
        self.calls: list[tuple[str, dict, bool, str | None]] = []

    def call(self, action: str, payload: dict, dry_run: bool, admin: str | None) -> dict:
        self.calls.append((action, payload, dry_run, admin))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _row(action: str, payload: dict | None = None) -> dict:
    return {
        "id_fencer": 381,
        "txt_action": action,
        "txt_state": "SENDING",
        "jsonb_payload": payload or {},
        "txt_admin": "admin-1",
    }


WRITTEN = {"status": "written", "did": "updated", "dry_run": False}
DRY = {"status": "written", "did": "updated", "dry_run": True}


def test_ftp01_a_save_sends_the_fencer_of_cert():
    """FTP.01: the payload of a save is the fencer of CERT, with his aliases as the names he had."""
    cert, prod, said = Cert(_row("SAVE"), FENCER), Prod(DRY, WRITTEN), []
    out = ftp.send(381, cert=cert, prod=prod, notify=said.append)
    assert prod.calls[0][1] == {
        "id_fencer": 381,
        "surname": "GRABOWIECKI",
        "first_name": "Sławomir",
        "birth_year": 1973,
        "estimated": False,
        "gender": "M",
        "nationality": "POL",
        "previous_names": ["GRABOWIECKI Slawomir"],
    }
    assert out.state == "WRITTEN"


def test_ftp02_a_dry_run_comes_first_then_the_apply():
    """FTP.02: PROD gets a dry run, then the apply, both with the administrator of CERT."""
    cert, prod = Cert(_row("SAVE"), FENCER), Prod(DRY, WRITTEN)
    ftp.send(381, cert=cert, prod=prod, notify=lambda _m: None)
    assert [(c[0], c[2], c[3]) for c in prod.calls] == [
        ("SAVE", True, "admin-1"),
        ("SAVE", False, "admin-1"),
    ]


def test_ftp03_the_state_on_cert_is_written():
    """FTP.03: after the apply the send row of CERT says WRITTEN, with what PROD did."""
    cert = Cert(_row("SAVE"), FENCER)
    ftp.send(381, cert=cert, prod=Prod(DRY, WRITTEN), notify=lambda _m: None)
    assert cert.finished == [(381, "WRITTEN", "updated")]


def test_ftp04_a_refusal_writes_nothing_and_names_the_reason():
    """FTP.04: a refused dry run stops the send. CERT gets REFUSED with the code and the reason, and Telegram a message."""
    refused = {
        "status": "refused",
        "code": "ID_OTHER_PERSON",
        "reason": "PROD has INNY Karol under the id 381",
        "dry_run": True,
    }
    cert, prod, said = Cert(_row("SAVE"), FENCER), Prod(refused), []
    out = ftp.send(381, cert=cert, prod=prod, notify=said.append)
    assert len(prod.calls) == 1
    assert cert.finished == [
        (381, "REFUSED", "ID_OTHER_PERSON: PROD has INNY Karol under the id 381")
    ]
    assert out.state == "REFUSED"
    assert "GRABOWIECKI Sławomir" in said[0] and "INNY Karol" in said[0]


def test_ftp05_a_plain_update_sends_no_message():
    """FTP.05: a save that only updates PROD is quiet. The row of the fencer shows the state."""
    said: list[str] = []
    ftp.send(381, cert=Cert(_row("SAVE"), FENCER), prod=Prod(DRY, WRITTEN), notify=said.append)
    assert said == []


def test_ftp06_a_new_fencer_on_prod_names_the_events_to_ingest_again():
    """FTP.06: when the save creates the fencer on PROD, each CERT run that made him and is not promoted is ingested again."""
    created = {"status": "written", "did": "created", "dry_run": False}
    runs = [{"txt_event_code": "PEW9efs-2099-2100", "int_season_end_year": 2100}]
    cert, said = Cert(_row("SAVE"), FENCER, runs), []
    out = ftp.send(
        381, cert=cert, prod=Prod({**created, "dry_run": True}, created), notify=said.append
    )
    assert out.ingest_again == [("PEW9efs-2099-2100", 2100)]
    assert "PEW9efs-2099-2100" in said[0]


def test_ftp07_an_update_ingests_nothing_again():
    """FTP.07: a fencer that PROD has already needs no new CERT ingest."""
    runs = [{"txt_event_code": "PEW9efs-2099-2100", "int_season_end_year": 2100}]
    out = ftp.send(
        381, cert=Cert(_row("SAVE"), FENCER, runs), prod=Prod(DRY, WRITTEN), notify=lambda _m: None
    )
    assert out.ingest_again == []


def test_ftp08_a_merge_sends_the_payload_that_cert_kept():
    """FTP.08: CERT no longer has the entry that went, so the send row holds what PROD needs."""
    payload = {
        "survivor": {
            "id_fencer": 212,
            "surname": "GRABOWIECKI",
            "first_name": "Sławomir",
            "previous_names": [],
        },
        "duplicate": {
            "id_fencer": 381,
            "surname": "GRABOWIECKI",
            "first_name": "Slawomir",
            "previous_names": [],
        },
    }
    merged = {"status": "written", "did": "merged", "dry_run": False}
    cert, prod, said = Cert(_row("MERGE", payload)), Prod({**merged, "dry_run": True}, merged), []
    ftp.send(212, cert=cert, prod=prod, notify=said.append)
    assert prod.calls[1][:3] == ("MERGE", payload, False)
    assert cert.finished == [(212, "WRITTEN", "merged")]
    assert "GRABOWIECKI Slawomir" in said[0]


def test_ftp09_a_delete_sends_the_payload_that_cert_kept():
    """FTP.09: the same for a delete."""
    payload = {
        "id_fencer": 382,
        "surname": "MROCZKOWSKA",
        "first_name": "Irena",
        "previous_names": [],
        "event_code": "PEW9efs-2099-2100",
    }
    deleted = {"status": "written", "did": "deleted", "dry_run": False}
    cert, prod = Cert(_row("DELETE", payload)), Prod({**deleted, "dry_run": True}, deleted)
    ftp.send(382, cert=cert, prod=prod, notify=lambda _m: None)
    assert prod.calls[1][:3] == ("DELETE", payload, False)
    assert cert.finished == [(382, "WRITTEN", "deleted")]


def test_ftp10_no_send_row_is_an_error():
    """FTP.10: the workflow sends only what the Admin page recorded."""
    with pytest.raises(ftp.SendError):
        ftp.send(381, cert=Cert(None, FENCER), prod=Prod(), notify=lambda _m: None)


def test_ftp11_a_save_of_a_fencer_that_cert_does_not_have_is_refused():
    """FTP.11: a save with no fencer on CERT asks PROD nothing."""
    cert, prod = Cert(_row("SAVE"), None), Prod()
    out = ftp.send(381, cert=cert, prod=prod, notify=lambda _m: None)
    assert prod.calls == []
    assert out.state == "REFUSED"
    assert cert.finished[0][1] == "REFUSED"


def test_ftp12_a_failed_apply_marks_the_send_and_raises():
    """FTP.12: when the call of PROD fails, CERT says REFUSED with the reason, and the run fails."""
    cert = Cert(_row("SAVE"), FENCER)
    with pytest.raises(RuntimeError):
        ftp.send(381, cert=cert, prod=Prod(DRY, RuntimeError("no answer")), notify=lambda _m: None)
    assert cert.finished == [(381, "REFUSED", "RUN_FAILED: RuntimeError: no answer")]


def test_ftp13_taking_a_delete_back_sends_the_name_that_cert_kept():
    """FTP.13: "allow to make again" goes to PROD with the name of the send row."""
    payload = {"id_fencer": 382, "surname": "MROCZKOWSKA", "first_name": "Irena"}
    allowed = {"status": "written", "did": "allowed", "dry_run": False}
    cert, prod, said = Cert(_row("ALLOW", payload)), Prod({**allowed, "dry_run": True}, allowed), []
    ftp.send(382, cert=cert, prod=prod, notify=said.append)
    assert prod.calls[1][:3] == ("ALLOW", payload, False)
    assert cert.finished == [(382, "WRITTEN", "allowed")]
    assert "MROCZKOWSKA Irena" in said[0]


# ---------------------------------------------------------------------------
# FTP.14-19: one ingest again, after the last new fencer of the run
# ---------------------------------------------------------------------------

RUN = [{"txt_event_code": "PEW9efs-2099-2100", "int_season_end_year": 2100}]
CREATED = {"status": "written", "did": "created", "dry_run": False}
OTHER = {"id_fencer": 383, "name": "ZIELONKA Marta"}


def _created() -> Prod:
    return Prod({**CREATED, "dry_run": True}, CREATED)


def test_ftp14_a_save_while_a_fencer_of_the_run_waits_starts_no_ingest():
    """FTP.14: fencer 381 goes to PROD, fencer 383 of the same run still waits.
    The state is WRITTEN, no ingest again starts, and the line names 383."""
    cert, said = Cert(_row("SAVE"), FENCER, RUN, waits=[OTHER]), []
    out = ftp.send(381, cert=cert, prod=_created(), notify=said.append)
    assert out.state == "WRITTEN" and cert.finished == [(381, "WRITTEN", "created")]
    assert out.ingest_again == []
    assert out.waiting == {"PEW9efs-2099-2100": ["ZIELONKA Marta"]}
    assert "ZIELONKA Marta" in said[0] and "1 new fencer" in said[0]


def test_ftp15_the_last_save_starts_one_ingest_again():
    """FTP.15: no fencer of the run waits after this save: one ingest again."""
    cert, said = Cert(_row("SAVE"), FENCER, RUN, waits=[]), []
    out = ftp.send(381, cert=cert, prod=_created(), notify=said.append)
    assert out.ingest_again == [("PEW9efs-2099-2100", 2100)]
    assert out.waiting == {}
    assert "PEW9efs-2099-2100" in said[0]


def test_ftp16_a_delete_of_the_last_new_fencer_starts_the_ingest_again():
    """FTP.16 (I31): the last new fencer is deleted on CERT. PROD never had him
    (did = nothing). Today this starts no ingest; now it starts one."""
    payload = {
        "id_fencer": 382,
        "surname": "MROCZKOWSKA",
        "first_name": "Irena",
        "previous_names": [],
        "event_code": "PEW9efs-2099-2100",
    }
    nothing = {"status": "written", "did": "nothing", "dry_run": False}
    cert, said = Cert(_row("DELETE", payload), None, RUN), []
    out = ftp.send(
        382, cert=cert, prod=Prod({**nothing, "dry_run": True}, nothing), notify=said.append
    )
    assert cert.asked == [382]
    assert out.ingest_again == [("PEW9efs-2099-2100", 2100)]
    assert said and "PEW9efs-2099-2100" in said[0]


def test_ftp17_a_merge_of_the_last_new_fencer_starts_the_ingest_again():
    """FTP.17 (I31): the new fencer 381 is merged into the known fencer 212.
    The run made 381, so the duplicate decides."""
    payload = {
        "survivor": {"id_fencer": 212, "surname": "GRABOWIECKI", "first_name": "Sławomir"},
        "duplicate": {"id_fencer": 381, "surname": "GRABOWIECKI", "first_name": "Slawomir"},
    }
    nothing = {"status": "written", "did": "nothing", "dry_run": False}
    cert = Cert(_row("MERGE", payload), None, RUN)
    out = ftp.send(
        212, cert=cert, prod=Prod({**nothing, "dry_run": True}, nothing), notify=lambda _m: None
    )
    assert cert.asked == [381]
    assert out.ingest_again == [("PEW9efs-2099-2100", 2100)]


def test_ftp18_no_line_of_a_send_says_send_promote():
    """FTP.18 (I30): the promote follows the ingest by itself (D2 A). No line
    of a send tells the administrator to send it."""
    for waits in ([OTHER], []):
        said: list[str] = []
        ftp.send(
            381, cert=Cert(_row("SAVE"), FENCER, RUN, waits), prod=_created(), notify=said.append
        )
        assert said and all("send promote" not in m.lower() for m in said)


def test_ftp19_seven_saves_of_one_run_give_one_ingest_again():
    """FTP.19: the case of 18 Dec 2026 with invented fencers 901-907 of one
    run. Six sends name the fencers that still wait; the seventh starts the
    one ingest again."""
    ids = list(range(901, 908))
    names = {i: f"NOWY{i} Jan" for i in ids}
    starts, lines = [], []
    for n, i in enumerate(ids):
        still = [{"id_fencer": j, "name": names[j]} for j in ids[n + 1 :]]
        fencer = {**FENCER, "id_fencer": i, "txt_surname": f"NOWY{i}", "txt_first_name": "Jan"}
        row = {**_row("SAVE"), "id_fencer": i}
        out = ftp.send(i, cert=Cert(row, fencer, RUN, still), prod=_created(), notify=lines.append)
        starts.append(out.ingest_again)
    assert starts == [[]] * 6 + [[("PEW9efs-2099-2100", 2100)]]
    assert len(lines) == 7
    assert "6 new fencers" in lines[0] and "NOWY907 Jan" in lines[0]
