"""NOTIFY.EVENT.* (plan ftl-results-api-reader rev 14, Q24 A, I115): the Telegram message
of the post-commit flow of an event.

The post-commit flow of the event (`ingest_cli._fire_staging_report`) gives the bracket
reports and no `committed`, so `Notify` sent "event committed: []" after each manual
ingest. The message now gives the event and the number of its committed tournaments,
from the COMMIT fragment of each bracket report. A bracket's own post-commit run keeps
its message (N10.6).
"""

from __future__ import annotations

from unittest.mock import MagicMock

from python.pipeline.core.contract import Context, ReportFragment, Services
from python.pipeline.plugins.post_commit import Notify


def _bracket(*categories: str, skipped: bool = False) -> list[ReportFragment]:
    payload = (
        {"skipped": True, "dropped": ["Floret Kobiet V4"]}
        if skipped
        else {
            "skipped": False,
            "tournaments": [{"vcat": v, "n": 3} for v in categories],
            "vcat_groups": list(categories),
        }
    )
    return [ReportFragment("Commit", None, "COMMIT", payload)]


def _sent(ctx: Context) -> list[str]:
    notifier = MagicMock()
    Notify().run(ctx, Services(notifier=notifier))
    return [c.args[0] for c in notifier.send.call_args_list]


def _event_ctx(*reports: list[ReportFragment]) -> Context:
    ctx = Context()
    ctx.data["event"] = {"id_event": 1, "txt_code": "PPW1-2026-2027"}
    ctx.data["_bracket_reports"] = list(reports)
    return ctx


def test_NOTIFY_EVENT_01_the_message_counts_the_committed_tournaments():
    ctx = _event_ctx(_bracket("V0", "V1"), _bracket("V2"), _bracket(skipped=True))
    assert _sent(ctx) == ["PPW1-2026-2027: 3 tournaments committed"]


def test_NOTIFY_EVENT_02_one_tournament():
    assert _sent(_event_ctx(_bracket("V3"))) == ["PPW1-2026-2027: 1 tournament committed"]


def test_NOTIFY_EVENT_03_a_bracket_keeps_its_message():
    ctx = Context()
    ctx.data["event"] = {"id_event": 1, "txt_code": "PPW1-2026-2027"}
    ctx.data["committed"] = {"skipped": False, "vcat_groups": ["V1"]}
    assert _sent(ctx) == ["event committed: ['V1']"]
