"""GAS.SRC / GAS.HELP: the Telegram bot has one Apps Script source, and its help matches it.

The live Apps Script project runs `scripts/gas_telegram_bot.js` verbatim (pasted
over the project's Code.gs). These checks keep the help a true list of what the bot
does: every command documented once, every documented command handled, every
workflow it starts declaring the inputs it sends, and every line naming where it acts.
"""

import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
BOT = ROOT / "scripts" / "gas_telegram_bot.js"
WORKFLOWS = ROOT / ".github" / "workflows"
SKIP_DIRS = {".git", "node_modules", ".venv", "graphify-out", "archive", "dist", ".svelte-kit"}


def _source() -> str:
    return BOT.read_text(encoding="utf-8")


def _handled(src: str) -> list[str]:
    return re.findall(r"^\s*case '([a-z0-9-]+)':", src, re.M)


def _help_lines(src: str) -> list[str]:
    m = re.search(r"case 'help':\s*return \[(.*?)\]\.join", src, re.S)
    assert m, "the help block was not found"
    return re.findall(r"^\s*'((?:[^'\\]|\\.)*)',?\s*$", m.group(1), re.M)


def _help_entries(src: str) -> list[tuple[str, str]]:
    """(command, description) for each `<pre>command …</pre>` line and the line after it."""
    lines = _help_lines(src)
    entries = []
    for i, line in enumerate(lines):
        m = re.match(r"<pre>([a-z0-9-]+)\b.*</pre>$", line)
        if m:
            entries.append((m.group(1), lines[i + 1] if i + 1 < len(lines) else ""))
    return entries


def _dispatches(src: str) -> list[tuple[str, list[str]]]:
    calls = re.findall(
        r"triggerGitHubWorkflow\([^;]*?'([\w.-]+\.yml)'\s*,\s*(\{[^}]*\})", src, re.S
    )
    return [(wf, re.findall(r"(\w+)\s*:", inputs)) for wf, inputs in calls]


def _declared_inputs(workflow: str) -> list[str]:
    y = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    on = y.get("on", y.get(True)) or {}
    dispatch = (on.get("workflow_dispatch") if isinstance(on, dict) else None) or {}
    return list((dispatch.get("inputs") or {}).keys())


def _apps_script_sources() -> list[Path]:
    found = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            if name.endswith(".gs"):
                found.append(p)
            elif name.endswith(".js") and "function checkTelegramCommands(" in p.read_text(
                encoding="utf-8", errors="ignore"
            ):
                found.append(p)
    return sorted(found)


def test_one_apps_script_source():
    """GAS.SRC.01: scripts/gas_telegram_bot.js is the only Apps Script source."""
    assert BOT.exists()
    assert _apps_script_sources() == [BOT]


def test_source_keeps_the_live_behaviour():
    """GAS.SRC.02: re-ingest on CERT, the PROD refusal naming promote, exact codes."""
    src = _source()
    assert "'ingest-event.yml'" in src
    assert "An event reaches PROD only through promote" in src
    assert "'promote.yml'" in src
    for entry in (
        "ingest &lt;EVENT-CODE&gt;</pre>",
        "promote &lt;exact code&gt;",
        "complete &lt;exact code&gt;",
    ):
        assert entry in src


def test_ingest_never_takes_a_url():
    """GAS.SRC.04: `ingest` sends the event code only; the URL is the event's own, set in Admin.

    The workflow reads tbl_event.url_event when its url_event input is blank, so the bot
    never sends one. A URL typed after the code is refused, not passed on.
    """
    src = _source()
    calls = [inputs for workflow, inputs in _dispatches(src) if workflow == "ingest-event.yml"]
    assert calls, "ingest-event.yml is not dispatched"
    for inputs in calls:
        assert "url_event" not in inputs, inputs
    assert "&lt;url&gt;" not in src
    assert "iUrl" not in src
    assert "The URL comes from the event" in src


def test_retired_commands_are_gone():
    """GAS.SRC.03: the never-deployed ADR-061 commands, `send` and the e-mail intake are gone."""
    src = _source()
    retired = {
        "stage",
        "regen",
        "parity",
        "verdict",
        "send",
        "staging",
        "cleanup",
        "pause",
        "resume",
    }
    assert retired.isdisjoint(_handled(src))
    for name in (
        "checkEmailForResults",
        "uploadToSupabaseStorage",
        "listStagingFiles",
        "cleanupStaging",
        "downloadFromSupabaseStorage",
        "sendTelegramDocument",
        "'ingest.yml'",
        "'ftl-seed.yml'",
    ):
        assert name not in src, name
    assert not (WORKFLOWS / "ingest.yml").exists()


def test_help_lists_exactly_the_handled_commands():
    """GAS.HELP.01: every handled command has one help entry; every entry is handled."""
    src = _source()
    handled = Counter(_handled(src))
    assert [c for c, n in handled.items() if n > 1] == []
    documented = Counter(cmd for cmd, _ in _help_entries(src))
    assert set(documented) == set(handled) - {"help"}
    assert [c for c, n in documented.items() if n > 1] == []


def test_every_dispatch_names_a_workflow_that_takes_its_inputs():
    """GAS.HELP.02: each workflow the bot starts exists and declares every input it is sent."""
    calls = _dispatches(_source())
    assert calls
    for workflow, inputs in calls:
        assert (WORKFLOWS / workflow).exists(), workflow
        undeclared = sorted(set(inputs) - set(_declared_inputs(workflow)))
        assert undeclared == [], (workflow, undeclared)


def test_every_help_line_names_where_it_acts():
    """GAS.HELP.03: each command's help line says CERT or PROD."""
    entries = _help_entries(_source())
    assert entries
    for cmd, description in entries:
        assert re.search(r"\b(CERT|PROD)\b", description), (cmd, description)


def test_help_fits_one_telegram_message():
    """GAS.HELP.04: help stays under the 4000 characters sendTelegramMessage keeps."""
    text = "\n".join(line.replace("\\'", "'") for line in _help_lines(_source()))
    assert "message.substring(0, 4000)" in _source()
    assert len(text) < 4000, len(text)


def test_ingest_and_promote_name_every_organizer():
    """ROUTE.BOT.01 (ADR-113) `ingest` and `promote` carry every organizer's
    event, and the bot says so; the EVF results command no longer claims to
    write results (Q1 A: the sync compares, `ingest` writes)."""
    src = _source()
    assert "SPWS, PZSz, EVF or FIE" in src
    assert "domestic event" not in src
    assert "Import one event results from the EVF API" not in src
    assert "EVF results with CERT; nothing is written" in src


SEND_HARNESS = r"""
const vm = require('vm');
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const pick = (name) => {
  const m = src.match(new RegExp('function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?\\n\\}\\n'));
  return m ? m[0] : '';
};
const fn = pick('telegramFetch') + pick('sendTelegramMessage');
const answers = JSON.parse(process.argv[2]);
const calls = [];
const logs = [];
const ctx = {
  UrlFetchApp: { fetch: (url, opts) => {
    calls.push(opts.payload);
    const [code, body] = answers.shift();
    return { getResponseCode: () => code, getContentText: () => body };
  } },
  Logger: { log: (m) => logs.push(m) },
};
vm.createContext(ctx);
vm.runInContext(fn, ctx);
const props = { getProperty: (k) => ({ TELEGRAM_BOT_TOKEN: 't', TELEGRAM_CHAT_ID: '42' })[k] };
ctx.sendTelegramMessage(props, process.argv[3]);
console.log(JSON.stringify({ calls, logs }));
"""


def _send(answers: list[tuple[int, str]], message: str) -> dict[str, list[Any]]:

    out = subprocess.run(
        ["node", "-e", SEND_HARNESS, str(BOT), json.dumps(answers), message],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    result: dict[str, list[Any]] = json.loads(out)
    return result


def test_a_refused_reply_is_sent_again_as_plain_text():
    """GAS.SEND.01: Telegram refuses a reply whose HTML it cannot parse; the bot
    fetched with muteHttpExceptions and never read the answer, so the admin got no
    reply at all. It now sends the same reply again as plain text."""
    parse_error = '{"ok":false,"description":"Bad Request: can\'t parse entities"}'
    sent = _send(
        [(400, parse_error), (200, "{}")], "<b>Error</b>\n<pre>x &lt; y &amp; z</pre> <module>"
    )
    assert len(sent["calls"]) == 2
    assert sent["calls"][0]["parse_mode"] == "HTML"
    assert "parse_mode" not in sent["calls"][1]
    assert sent["calls"][1]["text"] == "Error\nx < y & z <module>"
    assert sent["logs"] == []


def test_any_other_refusal_is_logged():
    """GAS.SEND.02: any other refusal is written to the Apps Script log."""
    sent = _send([(403, '{"ok":false,"description":"Forbidden: bot was blocked"}')], "hello")
    assert len(sent["calls"]) == 1
    assert any("bot was blocked" in line for line in sent["logs"])


def test_GAS_SYNC_01_sync_dispatches_the_results_sync_with_or_without_a_code():
    """ADR-119 §4 (D9, S10): `sync` runs the results sync now; `sync <code>`
    syncs that one event and lifts its pause first. Its help line says where
    it acts, as every command's does (GAS.HELP.01-04)."""
    src = _source()
    assert "sync" in _handled(src)
    block = re.search(r"case 'sync':(.*?)\n\s*(?:// ---|case ')", src, re.S)
    assert block, "the sync case was not found"
    assert "'results-sync.yml'" in block.group(1)
    assert re.search(r"event_code:\s*arg\s*\|\|\s*''", block.group(1))
    description = dict(_help_entries(src))["sync"]
    assert "CERT" in description and "PROD" in description and "pause" in description


# --------------------------------------------------------------------------
# GAS.SYNC.02-04 — the bot starts the hourly results sync (ADR-119 §4, G47 A)
# --------------------------------------------------------------------------

TIMER_HARNESS = r"""
const vm = require('vm');
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const pick = (name) =>
  src.match(new RegExp('function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?\\n\\}\\n'))[0];
const mode = process.argv[2];
const args = JSON.parse(process.argv[3]);
const out = { runs: [], triggers: [], deleted: [] };
let hour = 0;
let dispatched = [];
let sent = [];
let asked = [];
class FakeDate extends Date {
  constructor(...a) { if (a.length) { super(...a); } else { super(Date.UTC(2026, 10, 14, hour, 41)); } }
}
const ctx = {
  Date: FakeDate,
  PropertiesService: { getScriptProperties: () => ({
    getProperty: (k) => ({ GITHUB_PAT: 'p', GITHUB_REPO: 'o/r' })[k] }) },
  triggerGitHubWorkflow: (pat, repo, workflow, inputs) => {
    if (args.fail) { throw new Error('GitHub dispatch failed: {"message":"422 Unexpected inputs"}'); }
    dispatched.push({ workflow: workflow, inputs: inputs });
  },
  sendTelegramMessage: (props, message) => { sent.push(message); },
  // FR-186: the bot asks CERT before an hourly dispatch (default: a day with an event).
  callRpc: (fn, params, ref) => {
    asked.push({ fn: fn, params: params, ref: ref === undefined ? null : ref });
    if (args.rpcFail) { throw new Error('Unauthorized: SUPABASE_ACCESS_TOKEN in Script Properties is stale or missing.'); }
    return args.due === undefined ? true : args.due;
  },
  ScriptApp: {
    getProjectTriggers: () => [{ id: 'old-1' }, { id: 'old-2' }],
    deleteTrigger: (t) => { out.deleted.push(t.id); },
    newTrigger: (fn) => {
      const t = { fn: fn };
      out.triggers.push(t);
      const b = {
        timeBased: () => b,
        everyMinutes: (n) => { t.everyMinutes = n; return b; },
        everyHours: (n) => { t.everyHours = n; return b; },
        create: () => { t.created = true; return t; },
      };
      return b;
    },
  },
};
vm.createContext(ctx);
if (mode === 'setup') {
  vm.runInContext(pick('createTimeTrigger'), ctx);
  ctx.createTimeTrigger();
} else {
  vm.runInContext(pick('dispatchScheduledSync'), ctx);
  for (const h of args.hours) {
    hour = h; dispatched = []; sent = []; asked = [];
    ctx.dispatchScheduledSync();
    out.runs.push({ hour: h, dispatched: dispatched, sent: sent, asked: asked });
  }
}
console.log(JSON.stringify(out));
"""


def _timer(mode: str, **args: Any) -> dict[str, Any]:
    out = subprocess.run(
        ["node", "-e", TIMER_HARNESS, str(BOT), mode, json.dumps(args)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    result: dict[str, Any] = json.loads(out)
    return result


def test_GAS_SYNC_02_the_bot_starts_the_hourly_cycle_in_the_cycles_hours():
    """GitHub starts this repository's crons hours late or not at all (G47);
    the bot's hourly trigger dispatches the sync as a scheduled cycle in the
    UTC hours the cycles run in, the select's own slots, and in no other."""
    import datetime as dt

    from python.pipeline.promotion import results_sync as rs

    runs = _timer("dispatch", hours=list(range(24)))["runs"]
    started = {r["hour"] for r in runs if r["dispatched"]}
    slots = {h for h in range(24) if rs.bot_slot(dt.datetime(2026, 11, 14, h, 41, tzinfo=dt.UTC))}
    assert started == slots == set(range(8, 21))
    (one,) = [r for r in runs if r["hour"] == 13]
    assert one["dispatched"] == [{"workflow": "results-sync.yml", "inputs": {"scheduled": "true"}}]
    assert all(r["sent"] == [] for r in runs)


def test_GAS_SYNC_03_a_dispatch_that_fails_is_told_in_the_chat():
    (run,) = _timer("dispatch", hours=[13], fail=True)["runs"]
    assert run["dispatched"] == []
    (line,) = run["sent"]
    assert line.startswith("❌ results sync: the bot could not start the hourly cycle")
    assert "422 Unexpected inputs" in line


def test_GAS_SYNC_04_one_setup_starts_both_timers():
    """createTimeTrigger(), run once after pasting, replaces every trigger with
    the 5-minute command poll and the hourly results-sync dispatch."""
    got = _timer("setup")
    assert got["deleted"] == ["old-1", "old-2"]
    assert got["triggers"] == [
        {"fn": "checkTelegramCommands", "everyMinutes": 5, "created": True},
        {"fn": "dispatchScheduledSync", "everyHours": 1, "created": True},
    ]


# --------------------------------------------------------------------------
# GAS.SYNC.05-06 — hourly cycles only on a day with an event (FR-186; plan
# results-sync-hourly-only-on-event-days-2026-12-02, Q4 A, signed 4 Dec 2026)
# --------------------------------------------------------------------------


def test_GAS_SYNC_05_the_bot_asks_cert_before_an_hourly_dispatch():
    """The 08 UTC hour always starts the morning cycle. In the hours 09 to 20
    UTC, the bot first asks CERT whether the day has an event in its window
    (fn_results_sync_hourly_due), and dispatches nothing on a day without one."""
    quiet = _timer("dispatch", hours=list(range(24)), due=False)["runs"]
    assert {r["hour"] for r in quiet if r["dispatched"]} == {8}
    assert {r["hour"] for r in quiet if r["asked"]} == set(range(9, 21))
    (thirteen,) = [r for r in quiet if r["hour"] == 13]
    assert thirteen["asked"] == [
        {
            "fn": "fn_results_sync_hourly_due",
            "params": {"p_now": "2026-11-14T13:41:00.000Z"},
            "ref": None,  # CERT, the bot's default project
        }
    ]
    assert all(r["sent"] == [] for r in quiet)
    busy = _timer("dispatch", hours=list(range(24)), due=True)["runs"]
    assert {r["hour"] for r in busy if r["dispatched"]} == set(range(8, 21))


def test_GAS_SYNC_06_a_failed_question_dispatches_and_is_told_in_the_chat():
    """A day with an event never loses its cycles to a failed read of CERT."""
    (run,) = _timer("dispatch", hours=[13], rpcFail=True)["runs"]
    assert run["dispatched"] == [{"workflow": "results-sync.yml", "inputs": {"scheduled": "true"}}]
    (line,) = run["sent"]
    assert line.startswith(
        "⚠ results sync: the bot could not ask CERT whether today has an event in its window"
    )
    assert "SUPABASE_ACCESS_TOKEN in Script Properties is stale" in line


# --------------------------------------------------------------------------
# GAS.POLL.01-03, GAS.SEND.03 — a short network error is not a failure, and no
# error text carries the bot token (mailbox errors plan of 2026-11-28, E1, E2, D1 A)
# --------------------------------------------------------------------------

TOKEN = "123456:harness-token"

POLL_HARNESS = r"""
const vm = require('vm');
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const pick = (name) => {
  const m = src.match(new RegExp('function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?\\n\\}\\n'));
  return m ? m[0] : '';
};
const args = JSON.parse(process.argv[2]);
const token = args.props.TELEGRAM_BOT_TOKEN;
const store = Object.assign({}, args.props);
const answers = args.answers.slice();
const out = { runs: [], logs: [], handled: [], sent: [], urls: [] };
const ctx = {
  PropertiesService: { getScriptProperties: () => ({
    getProperty: (k) => (k in store ? store[k] : null),
    setProperty: (k, v) => { store[k] = String(v); },
  }) },
  UrlFetchApp: { fetch: (url, opts) => {
    out.urls.push(url);
    const a = answers.shift();
    if (a.raise) { throw new Error(a.raise.split('<TOKEN>').join(token)); }
    return { getResponseCode: () => a.code, getContentText: () => a.body };
  } },
  Logger: { log: (m) => out.logs.push(String(m)) },
  handleCommand: (props, command, arg) => { out.handled.push(command); return 'ok'; },
  sendTelegramMessage: (props, message) => { out.sent.push(message); },
};
vm.createContext(ctx);
const fn = args.send
  ? pick('telegramFetch') + pick('sendTelegramMessage')
  : pick('telegramFetch') + pick('checkTelegramCommands');
vm.runInContext(fn, ctx);
for (let i = 0; i < args.runs; i++) {
  try {
    if (args.send) { ctx.sendTelegramMessage(ctx.PropertiesService.getScriptProperties(), 'hi'); }
    else { ctx.checkTelegramCommands(); }
    out.runs.push({ ok: true });
  } catch (e) {
    out.runs.push({ ok: false, error: String((e && e.message) || e) });
  }
}
out.store = store;
console.log(JSON.stringify(out));
"""

ADDRESS_UNAVAILABLE = (
    "Exception: Address unavailable: "
    "https://api.telegram.org/bot<TOKEN>/getUpdates?offset=8&timeout=0"
)


def _poll(answers: list[dict[str, Any]], runs: int = 1, send: bool = False, **props: str) -> Any:
    store = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "42", "TELEGRAM_LAST_UPDATE": "7"}
    store.update(props)
    args = {"props": store, "answers": answers, "runs": runs, "send": send}
    out = subprocess.run(
        ["node", "-e", POLL_HARNESS, str(BOT), json.dumps(args)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    return json.loads(out)


def _no_token(got: Any) -> None:
    text = json.dumps({k: v for k, v in got.items() if k not in ("store", "urls")})
    assert TOKEN not in text


def test_GAS_POLL_01_a_network_error_of_one_read_ends_the_run_quietly():
    """GAS.POLL.01: Apps Script throws "Address unavailable" for a network error even
    with muteHttpExceptions, and Google mails each such run as a failure, quoting the
    request URL with the bot token. One failed read now ends the run without an error;
    the next run reads the same commands, because TELEGRAM_LAST_UPDATE is unchanged."""
    got = _poll([{"raise": ADDRESS_UNAVAILABLE}])
    assert got["runs"] == [{"ok": True}]
    assert got["store"]["TELEGRAM_LAST_UPDATE"] == "7"
    assert got["store"]["TELEGRAM_FAILED_READS"] == "1"
    assert got["handled"] == [] and got["sent"] == []
    assert any("Address unavailable" in line for line in got["logs"])
    _no_token(got)


def test_GAS_POLL_02_the_twelfth_failed_read_in_a_row_fails_the_run_without_the_token():
    """GAS.POLL.02 (D1 A): twelve failed reads in a row, one hour of 5-minute runs,
    fail the run, so Google still mails a real outage. A refusal by Telegram (a
    revoked token answers 401) is a failed read too. No error text holds the token."""
    got = _poll(
        [{"raise": ADDRESS_UNAVAILABLE}, {"raise": ADDRESS_UNAVAILABLE}],
        runs=2,
        TELEGRAM_FAILED_READS="10",
    )
    assert got["runs"][0] == {"ok": True}
    assert got["runs"][1]["ok"] is False
    assert "12" in got["runs"][1]["error"]
    assert "Address unavailable" in got["runs"][1]["error"]
    _no_token(got)

    refused = _poll(
        [{"code": 401, "body": '{"ok":false,"error_code":401,"description":"Unauthorized"}'}],
        TELEGRAM_FAILED_READS="11",
    )
    assert refused["runs"][0]["ok"] is False
    assert "Unauthorized" in refused["runs"][0]["error"]
    _no_token(refused)


def test_GAS_POLL_03_a_good_read_sets_the_count_of_failed_reads_to_zero():
    """GAS.POLL.03: a read that Telegram answers starts the count again, and the
    commands it brings are handled as before."""
    update = {"update_id": 8, "message": {"text": "status PPW1", "chat": {"id": 42}}}
    body = json.dumps({"ok": True, "result": [update]})
    got = _poll([{"code": 200, "body": body}], TELEGRAM_FAILED_READS="5")
    assert got["runs"] == [{"ok": True}]
    assert got["store"]["TELEGRAM_FAILED_READS"] == "0"
    assert got["store"]["TELEGRAM_LAST_UPDATE"] == "8"
    assert got["handled"] == ["status"]
    assert got["sent"] == ["ok"]


def test_GAS_SEND_03_a_failed_send_gives_an_error_without_the_token():
    """GAS.SEND.03: a network error of a send is raised with the token removed, and
    one function, telegramFetch, is the only place that writes Telegram's address."""
    sendmessage_down = ADDRESS_UNAVAILABLE.replace("getUpdates?offset=8&timeout=0", "sendMessage")
    got = _poll([{"raise": sendmessage_down}], send=True)
    assert got["runs"][0]["ok"] is False
    assert "Address unavailable" in got["runs"][0]["error"]
    _no_token(got)
    src = _source()
    assert src.count("api.telegram.org") == 1
    assert re.search(
        r"function telegramFetch\(token, method, options\) \{[^}]*api\.telegram\.org", src
    )


# --------------------------------------------------------------------------
# GAS.VER.01-02 — help shows which file runs (GAS errors after the release,
# plan of 2026-11-29, H6 A)
# --------------------------------------------------------------------------

VERSION_LINE = re.compile(r"^var BOT_VERSION = '([0-9a-f]{8})';\n", re.M)

HELP_HARNESS = r"""
const vm = require('vm');
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const version = src.match(/^var BOT_VERSION = '[0-9a-f]{8}';$/m);
const fn = src.match(/function handleCommand\([^)]*\) \{[\s\S]*?\n\}\n/);
const ctx = {};
vm.createContext(ctx);
vm.runInContext((version ? version[0] : '') + '\n' + fn[0], ctx);
console.log(JSON.stringify(ctx.handleCommand({}, 'help', '')));
"""


def _version_of(src: str) -> str:
    """The first 8 hex characters of the SHA-256 of the file without its BOT_VERSION line."""
    return hashlib.sha256(VERSION_LINE.sub("", src, count=1).encode("utf-8")).hexdigest()[:8]


def test_GAS_VER_01_bot_version_is_the_hash_of_the_file():
    """GAS.VER.01: the file has one BOT_VERSION line, and its value is the start of the
    SHA-256 of the file without that line. A change to the file without a new value fails."""
    src = _source()
    found = VERSION_LINE.findall(src)
    assert len(found) == 1, (
        "scripts/gas_telegram_bot.js needs exactly one line: var BOT_VERSION = '<8 hex>';"
    )
    expected = _version_of(src)
    assert found[0] == expected, f"set BOT_VERSION to '{expected}' in scripts/gas_telegram_bot.js"
    assert _version_of(src.replace("case 'help':", "case  'help':", 1)) != expected


def test_GAS_VER_02_help_ends_with_the_bot_version():
    """GAS.VER.02: the last line of help gives BOT_VERSION, so one look at help in
    Telegram names the file that runs. The reply still fits one Telegram message."""
    out = subprocess.run(
        ["node", "-e", HELP_HARNESS, str(BOT)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    reply: str = json.loads(out)
    (value,) = VERSION_LINE.findall(_source())
    assert reply.splitlines()[-1] == f"<i>Bot version {value}</i>"
    assert len(reply) <= 4000


# --------------------------------------------------------------------------
# GAS.HEALTH.01-02 — the command health (ADR-126, plan telemetry-implementation-
# plan rev 4, release 2): the newest Health snapshot of CERT and of PROD
# --------------------------------------------------------------------------

HEALTH_HARNESS = r"""
const vm = require('vm');
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const pick = (name) =>
  src.match(new RegExp('function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?\\n\\}\\n'))[0];
const args = JSON.parse(process.argv[2]);
const asked = [];
const ctx = {
  callSql: (sql, ref) => {
    asked.push({ sql: sql, ref: ref === undefined ? null : ref });
    const rows = args.rows[ref || 'CERT'];
    return rows === undefined ? [] : rows;
  },
};
vm.createContext(ctx);
vm.runInContext(pick('healthReport'), ctx);
const props = { getProperty: (k) => ({ SUPABASE_PROD_REF: 'PROD' })[k] };
console.log(JSON.stringify({ reply: ctx.healthReport(props), asked: asked }));
"""


def _health(rows: dict[str, Any]) -> dict[str, Any]:
    out = subprocess.run(
        ["node", "-e", HEALTH_HARNESS, str(BOT), json.dumps({"rows": rows})],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    result: dict[str, Any] = json.loads(out)
    return result


def _snapshot(db_mb: float, tm_kb: float) -> dict[str, Any]:
    """One row as the bot's query gives it; the numbers are invented."""
    return {
        "dt_day": "2027-03-10",
        "num_db_bytes": int(db_mb * 1_000_000),
        "num_files_bytes": 3_000_000,
        "num_telemetry_bytes": int(tm_kb * 1000),
        "limit_db_mb": 250,
        "limit_telemetry_kb": 10_000,
        "requests_day": 2063,
        "failed_workflows": ["event-close.yml"],
    }


def test_GAS_HEALTH_01_health_gives_the_newest_snapshot_of_each_environment():
    """GAS.HEALTH.01: one block for CERT and one for PROD, each with its day, the
    database size against the limit, the telemetry share and the failed workflows.
    The bot reads tbl_health_snapshot with a plain SELECT on each project."""
    got = _health({"CERT": [_snapshot(88, 100)], "PROD": [_snapshot(70, 7100)]})
    reply = got["reply"]
    assert reply.index("CERT") < reply.index("PROD")
    assert "2027-03-10" in reply and "88 MB" in reply and "71 %" in reply
    assert "event-close.yml" in reply
    assert [a["ref"] for a in got["asked"]] == [None, "PROD"]
    assert all("tbl_health_snapshot" in a["sql"] for a in got["asked"])


def test_GAS_HEALTH_02_an_environment_without_a_snapshot_says_so():
    """GAS.HEALTH.02: before the first run of the step, the reply says that the
    environment has no snapshot yet, and the other one is still shown."""
    reply = _health({"CERT": [], "PROD": [_snapshot(70, 100)]})["reply"]
    assert "CERT" in reply and "no snapshot yet" in reply
    assert "70 MB" in reply


REPLY_HARNESS = r"""
const vm = require('vm');
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const args = JSON.parse(process.argv[2]);
const out = { dispatched: [], sent: [] };
const store = { TELEGRAM_BOT_TOKEN: 't', TELEGRAM_CHAT_ID: '42', GITHUB_PAT: 'p', GITHUB_REPO: 'o/r' };
const ctx = {
  PropertiesService: { getScriptProperties: () => ({
    getProperty: (k) => (k in store ? store[k] : null),
    setProperty: (k, v) => { store[k] = String(v); },
  }) },
  UrlFetchApp: { fetch: (url, opts) => {
    let body = '{}';
    if (url.includes('getUpdates')) { body = JSON.stringify({ ok: true, result: args.updates }); }
    else if (url.includes('/dispatches')) {
      out.dispatched.push({ url, inputs: JSON.parse(opts.payload).inputs });
    } else { out.sent.push(opts.payload.text); }
    return { getResponseCode: () => 200, getContentText: () => body };
  } },
  Logger: { log: () => {} },
};
vm.createContext(ctx);
vm.runInContext(src, ctx);
ctx.checkTelegramCommands();
console.log(JSON.stringify(out));
"""

CHECK_LINE = "EVF check · PEW5efs-2098-2099 · 3f9a2c1d"
SHORT_LINE = "EVF check · PEW5efs-2098-2099"


def _reply(text: str, replied: str | None) -> Any:
    """One message of the admin through the whole bot file, as a reply to ``replied``."""
    message: dict[str, Any] = {"chat": {"id": 42}, "text": text}
    if replied is not None:
        message["reply_to_message"] = {"text": replied}
    updates = [{"update_id": 9, "message": message}]
    out = subprocess.run(
        ["node", "-e", REPLY_HARNESS, str(BOT), json.dumps({"updates": updates})],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    return json.loads(out)


def test_GAS_REPLY_01_accept_starts_the_check_with_the_line_of_the_message():
    """GAS.REPLY.01 (FR-207): the admin writes one word; the check line of the message
    that the admin replied to gives the event code and the difference."""
    for text in ("accept", "Accept", "accept PEW5efs-2098-2099"):
        got = _reply(text, f"13 differences\nTo accept, reply\n{CHECK_LINE}")
        [start] = got["dispatched"]
        assert start["url"].endswith("/actions/workflows/evf-parity-sweep.yml/dispatches")
        assert start["inputs"] == {"accept_event": "PEW5efs-2098-2099", "difference": "3f9a2c1d"}
        assert "Acceptance started" in got["sent"][0]


def test_GAS_REPLY_02_accept_needs_a_reply_to_a_message_of_the_check():
    for replied in (None, "some other message", f"{CHECK_LINE}\nand a line after it"):
        got = _reply("accept", replied)
        assert got["dispatched"] == []
        assert "reply" in got["sent"][0].lower()


def test_GAS_REPLY_03_accept_with_a_different_code_starts_nothing():
    got = _reply("accept PEW6efs-2098-2099", CHECK_LINE)
    assert got["dispatched"] == []
    assert "PEW5efs-2098-2099" in got["sent"][0]


def test_GAS_REPLY_04_reopen_starts_the_check_with_or_without_a_fingerprint():
    for line in (CHECK_LINE, SHORT_LINE):
        got = _reply("reopen", line)
        [start] = got["dispatched"]
        assert start["inputs"] == {"reopen_event": "PEW5efs-2098-2099"}


def test_GAS_REPLY_05_a_check_line_with_a_wrong_character_starts_nothing():
    for line in ("EVF check · PEW5;id · 3f9a2c1d", "EVF check · PEW5 · $(id)"):
        for word in ("accept", "reopen"):
            got = _reply(word, line)
            assert got["dispatched"] == []
            assert "reply to a message of the EVF check" in got["sent"][0]


def test_GAS_REPLY_06_accept_needs_the_message_with_the_differences():
    got = _reply("accept", SHORT_LINE)
    assert got["dispatched"] == []
    assert "differences" in got["sent"][0]
