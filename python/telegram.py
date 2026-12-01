"""Send a Telegram message, and know whether it arrived.

Every Telegram message sender under python/ goes through ``send_message``
(python/tests/test_telegram_send.py TG.07). Telegram refuses a message whose
formatting it cannot parse with HTTP 400 "can't parse entities": an HTML message
holding a tag it does not know (a traceback's ``<module>``, an error page quoted in
an exception), a legacy-Markdown message with a lone ``_`` (``EVF_PUBLISHED``,
``txt_code``). The senders never read the reply, so such an alert was lost without
trace. Now a refused formatting is sent again as plain text, and any other refusal
is printed to stderr with Telegram's reason. Nothing here raises: an alert never
breaks the run that sends it.
"""

from __future__ import annotations

import html
import re
import sys
from collections.abc import Callable

import httpx

API = "https://api.telegram.org/bot{token}/sendMessage"
LIMIT = 4096  # Telegram's longest message, in characters
_HTML_TAG = re.compile(
    r"</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre|tg-spoiler|span|a|blockquote)(?:\s[^>]*)?>",
    re.IGNORECASE,
)

Post = Callable[..., httpx.Response]


def unsent_line(text: str) -> str:
    """The one run-log line for a message not sent because a secret is missing.

    It names the missing secret and counts the message's lines, and it shows no
    part of the message: a job log of this repository is public, and a message
    can name fencers and entries (I158; TGLOG.01–03).
    """
    return f"[Telegram] not sent: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is empty {_size(text)}"


def _size(text: str) -> str:
    """How long a message is, for the run log, with no word of it (I158, I163)."""
    n = len(text.splitlines())
    return f"(the message has {n} line{'' if n == 1 else 's'})"


def plain(text: str, parse_mode: str | None) -> str:
    """The text as Telegram would have shown it, without the markup it refused."""
    if parse_mode and parse_mode.upper() == "HTML":
        return html.unescape(_HTML_TAG.sub("", text))
    return text


def _reason(resp: httpx.Response) -> str:
    try:
        body: object = resp.json()
    except ValueError:
        return resp.text[:200]
    if isinstance(body, dict):
        description = body.get("description")
        if description:
            return str(description)
    return resp.text[:200]


def send_message(
    bot_token: str,
    chat_id: str,
    text: str,
    *,
    parse_mode: str | None = "HTML",
    timeout: float = 10.0,
    post: Post | None = None,
) -> bool:
    """Send ``text``; return whether Telegram accepted it, in its formatting or as plain text."""
    send = post or httpx.post
    url = API.format(token=bot_token)
    data = {"chat_id": chat_id, "text": text[:LIMIT]}
    if parse_mode:
        data["parse_mode"] = parse_mode
    try:
        resp = send(url, data=data, timeout=timeout)
        if resp.status_code == 200:
            return True
        reason = _reason(resp)
        if parse_mode and resp.status_code == 400 and "parse" in reason.lower():
            print(
                f"[Telegram] formatting refused ({reason}); sending it as plain text",
                file=sys.stderr,
            )
            resp = send(
                url,
                data={"chat_id": chat_id, "text": plain(text, parse_mode)[:LIMIT]},
                timeout=timeout,
            )
            if resp.status_code == 200:
                return True
            reason = _reason(resp)
        # I163: the status, Telegram's reason and the size, never the text. A job
        # log of this repository is public, and a message can name people.
        print(
            f"[Telegram] not delivered ({resp.status_code}: {reason}) {_size(text)}",
            file=sys.stderr,
        )
    except Exception as exc:  # noqa: BLE001 -- an alert must never break the run that sends it
        detail = f"{type(exc).__name__}: {exc}".replace(bot_token, "***") if bot_token else str(exc)
        print(f"[Telegram] not delivered ({detail}) {_size(text)}", file=sys.stderr)
    return False
