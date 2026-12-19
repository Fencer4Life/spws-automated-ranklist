"""TG.01–07 — a Telegram message either arrives or the run log says why not.

Telegram refuses a message whose formatting it cannot parse with HTTP 400 "can't
parse entities": an HTML message holding a tag it does not know (a traceback's
``<module>``, a Cloudflare error page quoted in an exception), a legacy-Markdown
message with a lone ``_``. The senders never read the reply. Two pipeline messages
were refused every time they were sent: ``notify_evf_promoted`` ("promoted to
EVF_PUBLISHED") and ``notify_event_commit`` on a PEW cascade ("txt_code → …").
``python/telegram.py`` reads the reply, sends a refused formatting again as plain
text, and prints any other refusal to stderr with Telegram's reason.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from python.telegram import LIMIT, plain, send_message

ROOT = Path(__file__).resolve().parents[2]
PARSE_ERROR = {
    "ok": False,
    "error_code": 400,
    "description": "Bad Request: can't parse entities: Can't find end of the entity starting at byte offset 31",
}


class FakePost:
    """Records each call and answers with the next queued response."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, url: str, **kwargs: Any) -> httpx.Response:
        self.calls.append({"url": url, **kwargs})
        answer = self.responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _ok() -> httpx.Response:
    return httpx.Response(200, json={"ok": True, "result": {}})


def test_TG_01_an_accepted_message_is_sent_once_with_its_formatting() -> None:
    post = FakePost(_ok())
    assert send_message("tok", "42", "<b>done</b>", post=post) is True
    assert len(post.calls) == 1
    assert post.calls[0]["data"] == {"chat_id": "42", "text": "<b>done</b>", "parse_mode": "HTML"}


def test_TG_02_refused_formatting_is_sent_again_as_plain_text(
    capsys: pytest.CaptureFixture[str],
) -> None:
    post = FakePost(httpx.Response(400, json=PARSE_ERROR), _ok())
    text = "❌ <b>capture failed</b>\nRuntimeError: Management API error (502): <html><body>Bad gateway</body></html> &amp; more"
    assert send_message("tok", "42", text, post=post) is True
    retry = post.calls[1]["data"]
    assert "parse_mode" not in retry
    assert retry["text"].startswith("❌ capture failed\nRuntimeError: Management API error (502):")
    assert "<b>" not in retry["text"] and "& more" in retry["text"]
    assert "can't parse entities" in capsys.readouterr().err


def test_TG_03_a_markdown_message_with_a_lone_underscore_still_arrives() -> None:
    post = FakePost(httpx.Response(400, json=PARSE_ERROR), _ok())
    text = "*SPWS Scraper Alert*\nℹ️ PEW7-2025-2026: EVF parity passed — promoted to EVF_PUBLISHED."
    assert send_message("tok", "42", text, parse_mode="Markdown", post=post) is True
    assert post.calls[1]["data"] == {"chat_id": "42", "text": text}


def test_TG_04_any_other_refusal_is_reported_and_not_retried(
    capsys: pytest.CaptureFixture[str],
) -> None:
    post = FakePost(
        httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"})
    )
    assert send_message("tok", "42", UNSENT, post=post) is False
    assert len(post.calls) == 1
    err = capsys.readouterr().err
    assert "chat not found" in err
    # I163: the run log gets the status, the reason and the line count, never the
    # text, which can name fencers and entries (TGLOG.01's line form).
    assert "(400: Bad Request: chat not found)" in err
    assert "(the message has 2 lines)" in err
    assert "ZZPRZYKŁAD" not in err and "PEW5efs" not in err

    # The same when the plain-text retry of a refused formatting is refused too.
    retry = FakePost(
        httpx.Response(400, json=PARSE_ERROR),
        httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"}),
    )
    assert send_message("tok", "42", UNSENT, post=retry) is False
    err = capsys.readouterr().err
    assert "(the message has 2 lines)" in err
    assert "ZZPRZYKŁAD" not in err and "PEW5efs" not in err


def test_TG_05_a_network_failure_never_breaks_the_run(capsys: pytest.CaptureFixture[str]) -> None:
    post = FakePost(httpx.ConnectError("boom for bot tok-secret"))
    assert send_message("tok-secret", "42", UNSENT, post=post) is False
    err = capsys.readouterr().err
    assert "boom" in err and "tok-secret" not in err
    # I163: no text of the message in the run log, only its line count.
    assert "(the message has 2 lines)" in err
    assert "ZZPRZYKŁAD" not in err and "PEW5efs" not in err


def test_TG_06_a_message_is_cut_to_telegrams_limit() -> None:
    post = FakePost(_ok())
    assert send_message("tok", "42", "x" * (LIMIT + 50), parse_mode=None, post=post) is True
    assert len(post.calls[0]["data"]["text"]) == LIMIT
    assert plain("a &lt;b&gt; <i>c</i>", "HTML") == "a <b> c"


def test_TG_07_every_message_sender_goes_through_python_telegram() -> None:
    """Only python/telegram.py posts to sendMessage (sendDocument raises on refusal)."""
    senders = [
        str(p.relative_to(ROOT))
        for p in sorted((ROOT / "python").rglob("*.py"))
        if "tests" not in p.parts
        and p.name != "telegram.py"
        and "sendMessage" in p.read_text(encoding="utf-8")
        and "api.telegram.org" in p.read_text(encoding="utf-8")
    ]
    assert senders == []


# ---------------------------------------------------------------------------
# TGLOG.01–03 (I158; plan doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html,
# option A signed 2026-11-30). With a missing secret, a message that is not sent
# leaves one line in the run log and no part of the message: a job log of this
# repository is public, and the EVF read's message names entries (FR-179).
# The name below is invented.
# ---------------------------------------------------------------------------
UNSENT = "PROD PEW5efs-2026-2027: 412 ZZPRZYKŁAD Anna → GER\nsecond line"
UNSENT_LINE = (
    "[Telegram] not sent: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is empty (the message has 2 lines)"
)


def test_TGLOG_01_the_line_counts_the_lines_and_shows_no_text() -> None:
    from python.telegram import unsent_line

    assert unsent_line(UNSENT) == UNSENT_LINE
    assert unsent_line("one") == (
        "[Telegram] not sent: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is empty (the message has 1 line)"
    )
    assert unsent_line("") == (
        "[Telegram] not sent: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is empty (the message has 0 lines)"
    )


@pytest.mark.parametrize(("bot", "chat"), [("", "CHAT"), ("TOK", ""), ("", "")])
def test_TGLOG_02_supabase_telegram_without_a_secret_prints_no_part_of_the_message(
    bot: str, chat: str, capsys: pytest.CaptureFixture[str]
) -> None:
    from python.scrapers._supabase import _telegram

    _telegram(bot, chat, UNSENT)
    out = capsys.readouterr()
    assert out.out + out.err == UNSENT_LINE + "\n"
    assert "ZZPRZYKŁAD" not in out.out + out.err


def test_TGLOG_03_scrape_tournament_notify_without_a_secret_prints_no_part_of_the_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from python.tools.scrape_tournament import telegram_notify

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    telegram_notify(UNSENT)
    out = capsys.readouterr()
    assert out.out + out.err == UNSENT_LINE + "\n"
    assert "ZZPRZYKŁAD" not in out.out + out.err


# --------------------------------------------------------------------------
# TGFMT.01 (I29; plan doc/plans/promote-waits-for-fencer-sends-plan-2026-12-18.html,
# D4 A) — the pipeline's alert goes as plain text in one request. On 18 Dec
# 2026 the refusal of a promote named the finding `fencer.id_taken`; legacy
# Markdown read its `_` as the start of an entity, Telegram refused the first
# request and the line came only on the second request.
# --------------------------------------------------------------------------


def test_TGFMT_01_an_alert_with_an_underscore_goes_as_plain_text_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import python.telegram as telegram
    from python.scrapers.base import send_telegram_alert

    calls: list[dict[str, Any]] = []

    def fake_send(token: str, chat: str, text: str, **kwargs: Any) -> bool:
        calls.append({"text": text, **kwargs})
        return True

    monkeypatch.setattr(telegram, "send_message", fake_send)
    line = "[precondition] fencer.id_taken: PROD has fencer 901 (NOWY901 Jan)"
    send_telegram_alert("t", "c", "Promote refused: PEW9efs-2099-2100", error=line)
    (call,) = calls
    assert call.get("parse_mode", "absent") is None
    assert "fencer.id_taken" in call["text"] and "NOWY901 Jan" in call["text"]
    assert "*" not in call["text"] and "```" not in call["text"]
