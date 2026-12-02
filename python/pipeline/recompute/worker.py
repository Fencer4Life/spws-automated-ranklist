"""Debounced recompute worker (ADR-072, design §8).

Drains `tbl_recompute_queue` and runs `RECOMPUTE_DOMESTIC` per affected event —
but only once the roster has been **quiet ≥ DEBOUNCE_WINDOW** since the last
master-data edit, so a `DEDUP_SWEEP` touching many fencers coalesces into one
rerun per event instead of dozens. Convergent: the queue dedups by id_event and
recompute is idempotent, so the loop settles to a fixpoint.

Invoked every 15 minutes by recompute-drain.yml (CERT) and recompute-drain-prod.yml
(PROD), GitHub Actions crons. Pure enough to unit-test:
the clock, the flow runner, and the DB are all injected.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime

# Module-level so a scheduled `main()` run can build a live connector, and tests
# can monkeypatch it. The heavy `supabase` import stays lazy inside the factory.
from python.pipeline.db_connector import create_db_connector
from python.pipeline.joined_brackets import PER_CATEGORY_RENUMBER

DEBOUNCE_WINDOW_SECONDS = 120  # ~2 min (design §11 knob)


def _default_run_recompute(id_event: int, *, db, svc=None) -> None:
    """Run RECOMPUTE_DOMESTIC for one event via the single entry point."""
    from python.pipeline.core.contract import Services
    from python.pipeline.engine.flows import Flow, FlowParams
    from python.pipeline.run import run_flow

    svc = svc or Services(db=db, config={})
    cfg = dict(svc.config or {})
    cfg["id_event"] = id_event
    before = _stored_places(db, id_event)
    ctx = run_flow(
        FlowParams(Flow.RECOMPUTE_DOMESTIC, id_event=id_event),
        svc=Services(db=db, config=cfg, notifier=svc.notifier),
    )
    _check_joining(id_event, db=db, notifier=svc.notifier)
    committed = _committed_of(ctx)
    _report_moves(id_event, committed, db=db, notifier=svc.notifier)
    _check_places(id_event, committed, before, db=db, notifier=svc.notifier)


# Lines of one Telegram message that name a fencer or a tournament. Longer
# lists end with a count, so one message stays readable.
_MESSAGE_LINES = 15


def _committed_of(ctx) -> dict:
    """The `committed` record of a finished flow, or {} when there is none."""
    try:
        committed = ctx.get("committed")
    except Exception:
        return {}
    return committed if isinstance(committed, dict) else {}


def _event_code(db, id_event: int) -> str:
    try:
        event = db.find_event_by_id(id_event)
    except Exception:
        event = None
    code = event.get("txt_code") if isinstance(event, dict) else None
    return code or f"event {id_event}"


def _send(notifier, text: str) -> None:
    """One Telegram message. A lost message never fails a recompute, and the
    log names the error class only: a Telegram error can carry the bot's address."""
    if notifier is None:
        return
    try:
        notifier.warning(text)
    except Exception as e:
        print(f"  (message not sent: {type(e).__name__})")


def _report_moves(id_event: int, committed: dict, *, db, notifier) -> None:
    """FR-183: one message for the SPWS event when a recompute filed results
    under another V-cat. The message names the fencer id, both tournament codes
    and the place. The job log is public: it holds the count only. Reports only;
    never raises."""
    try:
        moved = committed.get("moved")
        if not isinstance(moved, list) or not moved:
            return
        print(f"  event {id_event}: moved {len(moved)} result(s) to another V-cat")
        code = _event_code(db, id_event)
        noun = "result" if len(moved) == 1 else "results"
        lines = [f"Recompute of {code} moved {len(moved)} {noun} to another V-cat."]
        for mv in moved[:_MESSAGE_LINES]:
            lines.append(
                f"Fencer {mv['id_fencer']}, place {mv['place']}: "
                f"{mv.get('from_tournament') or mv.get('from_vcat')} -> "
                f"{mv.get('to_tournament') or mv.get('to_vcat')}."
            )
        if len(moved) > _MESSAGE_LINES:
            lines.append(f"And {len(moved) - _MESSAGE_LINES} more.")
        lines.append("The places of both tournaments were renumbered. Check them.")
        _send(notifier, "\n".join(lines))
    except Exception as e:
        print(f"  (move report skipped for event {id_event}: {type(e).__name__})")


def _stored_places(db, id_event: int) -> dict | None:
    """The stored places of the event, per tournament: {id_tournament: {code, places}}.
    None when they cannot be read."""
    try:
        rows = db.fetch_event_results(id_event)
    except Exception:
        return None
    if not isinstance(rows, list):
        return None
    out: dict = {}
    for r in rows:
        if r.get("place") is None:
            continue
        entry = out.setdefault(
            r.get("id_tournament"), {"code": r.get("tournament_code"), "places": []}
        )
        entry["places"].append(r["place"])
    return out


def _place_issues(before: dict, after: dict) -> list[str]:
    """One line per anomaly: a place missing below the highest place, and a place
    held by several results that the tournament did not repeat before."""
    lines: list[str] = []
    for tid, info in sorted(after.items(), key=lambda kv: str(kv[1]["code"])):
        label = info["code"] or f"tournament {tid}"
        counts = Counter(info["places"])
        previous = Counter(before.get(tid, {}).get("places", []))
        lines.extend(
            f"{label}: no place {p}." for p in range(1, max(counts) + 1) if p not in counts
        )
        lines.extend(
            f"{label}: place {p} is held by {c} results (new)."
            for p, c in sorted(counts.items())
            if c > 1 and previous.get(p, 0) < 2
        )
    return lines


def _check_places(id_event: int, committed: dict, before: dict | None, *, db, notifier) -> None:
    """FR-183: after a recompute of classic brackets, report a gap in the places
    and a repeated place the tournament did not have before. The 2026/27 engine
    keeps the joined places, and an international result keeps its source
    place, so both can hold gaps and ties by design: they are not checked.
    Reports only; never raises."""
    try:
        if committed.get("skipped") or committed.get("module") != PER_CATEGORY_RENUMBER:
            return
        if before is None:
            return
        after = _stored_places(db, id_event)
        if not after:
            return
        issues = _place_issues(before, after)
        if not issues:
            return
        print(f"  event {id_event}: place check found {len(issues)} issue(s)")
        lines = [f"Place check after the recompute of {_event_code(db, id_event)}:"]
        lines.extend(issues[:_MESSAGE_LINES])
        if len(issues) > _MESSAGE_LINES:
            lines.append(f"And {len(issues) - _MESSAGE_LINES} more.")
        _send(notifier, "\n".join(lines))
    except Exception as e:
        print(f"  (place check skipped for event {id_event}: {type(e).__name__})")


def _check_joining(id_event: int, *, db, notifier) -> None:
    """ADR-104 §7: a recompute can move a fencer between categories, so the
    event's joining is checked against § 2 again. Reports only; never raises."""
    from python.pipeline.joined_brackets import joining_check

    try:
        event = db.find_event_by_id(id_event) or {"id_event": id_event}
        joining_check.run_joining_check(db, notifier, event)
    except Exception as e:
        print(f"  (joining check skipped for event {id_event}: {e})")


def report_identity_overrides(db, *, notifier=None) -> int:
    """Announce every CONFIRMED birth year overwritten through the public form.

    Returns the number of alerts actually sent.

    These are PROPOSALS, not completed changes. A public caller cannot alter a
    confirmed birth year at all (migration 20260912000003) — `ADOPT_DECLARED` is
    a parameter rather than a click, so the server cannot tell a fencer pressing
    the button from a crafted RPC call, and the capability was removed instead
    of narrowed. What the caller can do is ask, and this is the asking reaching
    somebody who can answer.

    That makes the alert load-bearing rather than informational: until it is
    read, a genuine fencer's correction sits unapplied.

    Deliberately quiet otherwise: populating a NULL or correcting an estimate
    raises nothing. An alert that fires routinely is an alert nobody reads, and
    the one that matters would then arrive into a muted channel.

    The claim is what stamps the rows, so it happens even with no notifier
    configured (LOCAL has no Telegram token) — otherwise a developer's machine
    would accumulate a backlog that PROD then re-reports.
    """
    rows = db.claim_identity_override_alerts()
    if not rows:
        return 0

    sent = 0
    for r in rows:
        if notifier is None:
            continue
        try:
            notifier.warning(
                "Birth-year change PROPOSED from a public registration — "
                "nothing has been changed yet: "
                f"{r['txt_surname']} {r['txt_first_name']} (fencer #{r['id_fencer']}) "
                f"{r['int_birth_year_before']} -> {r['int_birth_year_after']}. "
                f"Approve or reject proposal #{r['id_override']}."
            )
            sent += 1
        except Exception:
            # The recompute is the load-bearing work here. Losing an alert is
            # bad; losing the self-heal that keeps the ranking consistent
            # because Telegram was down is worse.
            continue
    return sent


def drain_recompute_queue(
    db,
    *,
    now: datetime | None = None,
    debounce_window: int = DEBOUNCE_WINDOW_SECONDS,
    run_recompute: Callable[..., None] | None = None,
    svc=None,
) -> list[int]:
    """Drain the queue if quiet long enough; recompute each affected event once.

    Returns the list of id_events recomputed (empty if still within the debounce
    window or the queue is empty — the quiescent state).
    """
    now = now or datetime.now(UTC)
    watermark = db.recompute_watermark()
    if watermark is not None:
        if isinstance(watermark, str):
            watermark = datetime.fromisoformat(watermark.replace("Z", "+00:00"))
        if (now - watermark).total_seconds() < debounce_window:
            return []  # not quiet yet — hold for the next tick

    events = db.claim_recompute_batch()
    if not events:
        return []  # quiescent

    run = run_recompute or _default_run_recompute
    for id_event in events:
        run(id_event, db=db, svc=svc)
    db.mark_recompute_done(events)
    return events


def main(argv: list[str] | None = None) -> int:
    """CLI entry for the scheduled self-heal drain (ADR-072, Step C scheduling).

    Invoked by `recompute-drain.yml` against CERT and `recompute-drain-prod.yml`
    against PROD, on GitHub Actions crons (the repo's established scheduler
    pattern; the worker's own DEBOUNCE_WINDOW coalesces bursts, so a coarse cron
    is fine). LOCAL stays manual.
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Drain the recompute queue once if the roster is quiescent."
    )
    parser.add_argument(
        "--drain", action="store_true", help="Drain the queue once (required — the only action)."
    )
    parser.add_argument(
        "--debounce",
        type=int,
        default=DEBOUNCE_WINDOW_SECONDS,
        help="Seconds of roster quiet required before draining.",
    )
    args = parser.parse_args(argv)
    if not args.drain:
        parser.error("nothing to do; pass --drain")

    db = create_db_connector()

    # Reported BEFORE the drain and independently of it. An override always
    # enqueues a recompute, but the debounce can hold that queue for several
    # ticks — and the operator should not learn that a confirmed birth year was
    # rewritten only once the roster happens to go quiet.
    notifier = _build_notifier()
    overrides = report_identity_overrides(db, notifier=notifier)
    if overrides:
        print(f"reported {overrides} confirmed-birth-year override(s)")

    events = drain_recompute_queue(db, debounce_window=args.debounce)
    if events:
        print(f"recomputed {len(events)} event(s): {events}")
    else:
        print("queue quiescent (nothing drained)")
    return 0


def _build_notifier():
    """Telegram notifier from the environment, or None where it is unconfigured.

    None is the normal LOCAL case, not an error: the overrides are still claimed
    and printed, they simply are not pushed anywhere.
    """
    import os

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return None
    from python.pipeline.notifications import TelegramNotifier

    return TelegramNotifier(token, chat_id)


if __name__ == "__main__":
    raise SystemExit(main())
