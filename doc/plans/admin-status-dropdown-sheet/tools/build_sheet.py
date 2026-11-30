"""Build the before-and-after sheet of the admin status dropdown (I140, Q6 B).

Usage: python3 -I build_sheet.py <repository> <capture folder> --warnings
The capture folder holds cap-before-1, cap-before-2, cap-after, diff-repeat.json
and diff-change.json (capture.cjs and pixdiff.cjs of
entry-list-tiles-follow-filters-sheet). The script copies the pictures of the sheet
into images/, writes the page from the template of the revenue sheet, and refuses
a page that the checker of the asd-ste100 skill finds an error in.
"""

from __future__ import annotations

import html
import json
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path.home() / ".claude/skills/asd-ste100"))
import ste_check  # noqa: E402  # pyright: ignore[reportMissingImports]  # the skill folder, put on sys.path above

REPO = Path(sys.argv[1])
CAP = Path(sys.argv[2])
HERE = REPO / "doc/plans/admin-status-dropdown-sheet"
IMG = HERE / "images"
OUT = REPO / "doc/plans/admin-status-dropdown-sheet-2026-11-29.html"
TEMPLATE = REPO / "doc/plans/event-revenue-forecast-sheet/tools/sheet_template.html"

CASES = [
    "PLANNED, no date",
    "PLANNED, future date",
    "IN_PROGRESS",
    "SCORED",
    "COMPLETED",
    "CANCELLED",
    "CREATED",
]
WIDTHS = {"desktop": "desktop, 1280 px", "phone": "phone, 375 px"}
LANGS = {"pl": "Polish", "en": "English"}


def load(name: str):
    return json.loads((CAP / name).read_text(encoding="utf-8"))


repeat = load("diff-repeat.json")
change = load("diff-change.json")
before = load("cap-before-1/choices.json")
after = load("cap-after/choices.json")
errors = {
    d: sorted({e for m in load(f"{d}/measures.json") for e in m["errors"]})
    for d in ("cap-before-1", "cap-before-2", "cap-after")
}
wide = {
    d: [m["name"] for m in load(f"{d}/measures.json") if m["scrollWidth"] > m["width"]]
    for d in errors
}

assert all(x.get("diff") == 0 for x in repeat), "two runs of the before build differ"
assert not any(errors.values()) and not any(wide.values()), (errors, wide)
same = [x["name"] for x in change if x.get("diff") == 0]
moved = [x for x in change if x.get("diff") != 0]
assert all(x["name"].startswith("choices__") for x in moved), moved

# One set of choices per case: every width and language must agree.
rows = []
for n, case in enumerate(CASES):
    b = {tuple(before[f"{w}__{lang}__{n}"]) for w in WIDTHS for lang in LANGS}
    a = {tuple(after[f"{w}__{lang}__{n}"]) for w in WIDTHS for lang in LANGS}
    assert len(b) == 1 and len(a) == 1, (case, b, a)
    b1, a1 = next(iter(b)), next(iter(a))
    verdict = "the same" if a1 == b1 else "<b>COMPLETED added</b>"
    rows.append(
        f"<tr><td>{case}</td><td>{', '.join(b1)}</td><td>{', '.join(a1)}</td><td>{verdict}</td></tr>"
    )

# The pictures of the sheet: the eight changed ones, before and after, and the editor.
IMG.mkdir(parents=True, exist_ok=True)
for old in IMG.glob("*.png"):
    old.unlink()
pairs = []
for w, wlabel in WIDTHS.items():
    for lang, llabel in LANGS.items():
        for n in (0, 1):
            name = f"choices__{w}__{lang}__{n}.png"
            shutil.copy(CAP / "cap-before-1" / name, IMG / f"before__{name}")
            shutil.copy(CAP / "cap-after" / name, IMG / f"after__{name}")
            pairs.append(
                f'<div class="pair"><p class="pairhead">{CASES[n]} · {wlabel} · {llabel}</p><div class="cols">'
                f'<figure><img src="admin-status-dropdown-sheet/images/before__{name}" alt="Before: the choices of the dropdown">'
                f"<figcaption>Before</figcaption></figure>"
                f'<figure><img src="admin-status-dropdown-sheet/images/after__{name}" alt="After: the choices of the dropdown">'
                f"<figcaption>After</figcaption></figure></div></div>"
            )
for w in WIDTHS:
    shutil.copy(CAP / "cap-after" / f"form__{w}__pl__0.png", IMG / f"after__form__{w}__pl__0.png")

size = {x["size"] for x in moved}
body = f"""
<p class="eyebrow">I140 · Q6 B · EventManager.svelte · before and after sheet · 29 Nov 2026 · approved 30 Nov 2026</p>
<h1>The status dropdown offers COMPLETED for a PLANNED event. Nothing else changes.</h1>
<p class="dek">You chose Q6 B on 29 Nov. The status dropdown of the admin event editor now offers COMPLETED for a PLANNED event. This sheet compares the screen before and after the change. You approved this sheet on 30 Nov.</p>

<div class="note accent"><p class="lede">Your words, 29 Nov</p><p><q>actually I change my mind. Q6 B I want B!</q></p></div>
<div class="note accent"><p class="lede">Your approval, 30 Nov</p><p><q>S1 A, Q7 A</q></p></div>

<section id="change">
<p class="kicker">01 · The change</p>
<h2>One line of the map, test first</h2>
<div class="tablewrap"><table>
<thead><tr><th></th><th><code>STATUS_TRANSITIONS.PLANNED</code> in <code>EventManager.svelte</code></th></tr></thead>
<tbody>
<tr><td>Before</td><td><code>['IN_PROGRESS', 'CANCELLED', 'CREATED']</code></td></tr>
<tr><td>After</td><td><code>['IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'CREATED']</code></td></tr>
</tbody>
</table></div>
<ol>
<li>I changed Vitest 9.88 first. It failed: <q>expected [ 'PLANNED', 'IN_PROGRESS', …(2) ] to include 'COMPLETED'</q>.</li>
<li>Then I added COMPLETED to the map. The comment of the map again says that the map is an exact copy of the trigger.</li>
<li>Then 9.88 passed. The file <code>EventManager.test.ts</code> passes (95 of 95), and the full Vitest suite passes (1644 of 1644). svelte-check found 0 errors and 0 warnings.</li>
</ol>
</section>

<section id="method">
<p class="kicker">02 · The method</p>
<h2>Two builds, the same harness, the same browser settings</h2>
<ol>
<li>The source of <q>before</q> is the frontend of <code>e3d505e3</code>, the start of the branch. The source of <q>after</q> is the branch.</li>
<li>A harness mounts <code>EventManager</code> with seven invented events, one in each case of section 04. The harness reads no database.</li>
<li>Vite builds the harness two times, once from each source. Each bundle holds its own map.</li>
<li>Playwright serves each build from a folder through <code>page.route</code>. Chromium draws in software, with a fixed date: 29 Nov 2026.</li>
<li>For each event, the script opens the editor.</li>
<li>The script records the choices of the dropdown.</li>
<li>The script takes a picture of the editor.</li>
<li>The script does this at two widths (desktop 1280 px, phone 375 px) and in two languages (Polish, English).</li>
<li>A closed native dropdown does not show its choices, and a screenshot does not show an open one. Thus, for the two PLANNED events, the script gives the dropdown one visible row for each choice, in both builds.</li>
<li>The <q>before</q> build ran two times. The two runs are identical in {len(repeat)} of {len(repeat)} pictures, so a difference comes from the code.</li>
</ol>
<p>The tools are in <code>doc/plans/admin-status-dropdown-sheet/tools/</code>.</p>
</section>

<section id="results">
<p class="kicker">03 · The result</p>
<h2>{len(same)} of {len(change)} pictures are identical, and {len(moved)} show one more row</h2>
<div class="tablewrap"><table>
<thead><tr><th>Pictures</th><th>Count</th><th>Before and after</th></tr></thead>
<tbody>
<tr><td>The event rows of the admin screen, with no editor open</td><td>4</td><td>Identical</td></tr>
<tr><td>The open editor with the dropdown closed, for each of the 7 events</td><td>28</td><td>Identical</td></tr>
<tr><td>The choices of the dropdown, for the 2 PLANNED events</td><td>{len(moved)}</td><td>One more row, COMPLETED. The picture is 17 px taller ({html.escape(", ".join(sorted(size)))}).</td></tr>
</tbody>
</table></div>
<p>No page gave an error. No page was wider than its viewport. The closed dropdown keeps its width, because IN_PROGRESS stays the longest choice.</p>
</section>

<section id="choices">
<p class="kicker">04 · The choices</p>
<h2>Only the two PLANNED events get a new choice</h2>
<div class="tablewrap"><table>
<thead><tr><th>Event</th><th>Before</th><th>After</th><th>Change</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table></div>
<p>The first choice is the current status. Each width and each language gives the same choices.</p>
</section>

<section id="pictures">
<p class="kicker">05 · The pictures</p>
<h2>The choices of a PLANNED event, before and after</h2>
{chr(10).join(pairs)}
<div class="pair"><p class="pairhead">Where the dropdown is: the editor after the change, desktop and phone, Polish, dropdown closed (identical to before)</p><div class="cols">
<figure><img src="admin-status-dropdown-sheet/images/after__form__desktop__pl__0.png" alt="The event editor on a desktop"><figcaption>Desktop</figcaption></figure>
<figure><img src="admin-status-dropdown-sheet/images/after__form__phone__pl__0.png" alt="The event editor on a phone"><figcaption>Phone</figcaption></figure>
</div></div>
</section>

<section id="limits">
<p class="kicker">06 · What the sheet does not show</p>
<h2>Two rules stay as they are</h2>
<ul>
<li>An event with a start date before today gets no dropdown (Vitest 9.87). Thus the new choice shows only for an event with no start date, or with a start date of today or later.</li>
<li>The sheet saves nothing. The trigger accepts PLANNED → COMPLETED since migration <code>20261129000003</code> (pgTAP 1.21), so a save of the new choice passes the trigger.</li>
<li>The EVF sync (<code>evf_sync.py</code>, ADR-039, Step 0) reads every event of the season. It treats a COMPLETED event with a start date after today as damaged data. It reads the real date from the event URL. If it finds no date, it sets the event back to PLANNED. The dropdown offered COMPLETED for such an event before, from IN_PROGRESS and SCORED. Now it offers COMPLETED from PLANNED too. This is issue I141 of the plan page. You signed Q7 A: I141 stays open for your decision later.</li>
</ul>
</section>

<section id="decide">
<p class="kicker">07 · Decide this</p>
<h2>Your approval of the sheet</h2>
<div class="tablewrap"><table>
<thead><tr><th>No.</th><th>Question</th><th>The options</th></tr></thead>
<tbody>
<tr><td><b>S1</b></td><td>Do you approve this sheet? <b>My recommendation: A.</b></td><td><b>A:</b> yes. I run preflight, commit, and the release waits for your word. <b>B:</b> no. Tell me what to change. <b>Signed: A.</b></td></tr>
</tbody>
</table></div>
</section>
"""

template = TEMPLATE.read_text(encoding="utf-8").replace(
    "<title>Revenue forecast · picture sheet</title>",
    "<title>Admin status dropdown · before and after</title>",
)
page = template.replace("@@BODY@@", body)
found = ste_check.check_blocks(ste_check.html_blocks(page), {})
errs = [f for f in found if f.level == "ERROR"]
warns = [f for f in found if f.level == "WARN"]
if "--warnings" in sys.argv:
    for f in warns:
        print(f"WARN [{f.rule}] {f.message}: …{f.excerpt}…")
if errs:
    print(f"{len(errs)} problem(s); the page was NOT written:")
    for f in errs:
        print(f"  [{f.rule}] {f.message}: …{f.excerpt}…")
    sys.exit(1)
OUT.write_text(page, encoding="utf-8")
print(
    f"wrote {OUT}: {len(same)} identical, {len(moved)} changed; asd-ste100: 0 errors, {len(warns)} warnings"
)
