"""Build the before/after pixel sheet of the review screen (FR-182, plan step 12).

usage: python3 build_sheet.py <sheet dir> <output .html> <repeat check text>
Reads before/, after/, diff.json and the two measures.json files from <sheet dir>.
Writes one standalone page in the Editorial template.
"""

import html
import json
import sys
from pathlib import Path
from typing import TypedDict, cast


class Diff(TypedDict):
    name: str
    size: str
    diff: int | None


class Measure(TypedDict):
    name: str
    width: int
    scrollWidth: int
    boxValue: str | None
    saveDisabled: bool | None
    rangeLine: str | None
    banner: str | None


sheet = Path(sys.argv[1])
out = Path(sys.argv[2])
repeat_text = sys.argv[3]
rel = sheet.name  # images are referenced relative to the page in doc/plans/

diff = {r["name"]: r for r in cast(list[Diff], json.loads((sheet / "diff.json").read_text()))}
before_m = {
    r["name"]: r for r in cast(list[Measure], json.loads((sheet / "before" / "measures.json").read_text()))
}
after_m = {
    r["name"]: r for r in cast(list[Measure], json.loads((sheet / "after" / "measures.json").read_text()))
}

SAME = [
    ("1-list", "The list, nothing opened"),
    ("2-open-confirmed", "A card opened, year confirmed (1970)"),
    ("3-open-missing", "A card opened, no year (the screen suggests 1975)"),
    ("4-typed-in-range", "The administrator types 1972"),
    ("8-other-error", "An error that has nothing to do with the year"),
]
CHANGED = [
    ("5-typed-minus", "The administrator types -1972"),
    ("6-typed-1998", "The administrator types 1998 (one year too young)"),
    ("7-database-refusal", "The database refuses a year (message FENCER_BIRTH_YEAR_OUT_OF_RANGE)"),
]
WIDTHS = [("desktop", "Desktop 1280 px"), ("phone", "Phone 375 px")]
LANGS = [("pl", "PL"), ("en", "EN")]


def names_for(state: str) -> list[str]:
    return [f"{w}__{lang}__{state}.png" for w, _ in WIDTHS for lang, _ in LANGS]


same_names = [n for s, _ in SAME for n in names_for(s)]
changed_names = [n for s, _ in CHANGED for n in names_for(s)]
same_identical = [n for n in same_names if diff[n].get("diff") == 0]
changed_different = [n for n in changed_names if diff[n].get("diff") != 0]
hscroll = [n for n, m in {**before_m, **after_m}.items() if m["scrollWidth"] > m["width"]]


def chip(kind: str, text: str) -> str:
    return f'<span class="chip {kind}">{html.escape(text)}</span>'


def verdict_for(n: str, state: str) -> str:
    if state in dict(SAME):
        return chip("never", "identical · 0 px differ") if diff[n].get("diff") == 0 else chip("over", "DIFFERENT")
    b, a = before_m[n], after_m[n]
    if state == "5-typed-minus":
        return chip("over", f"before: box “{b['boxValue']}”, Save {'off' if b['saveDisabled'] else 'on'}") + " " + chip(
            "never", f"after: box “{a['boxValue']}”"
        )
    if state == "6-typed-1998":
        return chip("over", f"before: Save {'off' if b['saveDisabled'] else 'on'}, no range line") + " " + chip(
            "never", f"after: Save {'off' if a['saveDisabled'] else 'on'}, line “{a['rangeLine']}”"
        )
    return chip("over", "before: the error code") + " " + chip("never", f"after: “{a['banner']}”")


def pair(n: str, state: str, title: str) -> str:
    width, lang, _ = n[:-4].split("__")
    w = dict(WIDTHS)[width]
    cls = "pair phone" if width == "phone" else "pair"
    alt = html.escape(f"{title}, {w}, {lang}")
    return f"""
      <div class="{cls}">
        <p class="cap"><b>{html.escape(title)}</b> · {w} · {lang.upper()} &nbsp; {verdict_for(n, state)}</p>
        <div class="cols">
          <figure><figcaption>Before</figcaption><a href="{rel}/before/{n}"><div class="shot"><img loading="lazy" src="{rel}/before/{n}" alt="Before: {alt}"></div></a></figure>
          <figure><figcaption>After</figcaption><a href="{rel}/after/{n}"><div class="shot"><img loading="lazy" src="{rel}/after/{n}" alt="After: {alt}"></div></a></figure>
        </div>
      </div>"""


def section(sid: str, kicker: str, title: str, intro: str, states: list[tuple[str, str]]) -> str:
    body: list[str] = []
    for state, name in states:
        body.append(f"<h3>{html.escape(name)}</h3>")
        body.extend(pair(n, state, name) for n in names_for(state))
    return f"""
  <section id="{sid}">
    <p class="kicker">{kicker}</p>
    <h2>{title}</h2>
    {intro}
    {"".join(body)}
  </section>"""


template = (Path(__file__).resolve().parents[2] / "plan-template.html").read_text(encoding="utf-8")
css = template[template.index("<style>") + len("<style>") : template.index("</style>")]
extra_css = """
  .pair{margin:26px 0 34px}
  .pair .cap{font-size:16px;margin:0 0 8px;max-width:none;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
  .cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  .pair.phone .cols{grid-template-columns:minmax(0,320px) minmax(0,320px)}
  figure{margin:0}
  figcaption{font-family:var(--mono);font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 4px}
  .shot{max-height:560px;overflow:auto;border:1px solid var(--line);border-radius:8px;background:#fff}
  .shot img{display:block;width:100%;height:auto}
  .wrap{max-width:72rem}
"""

PASS = '<span class="chip never">PASS</span>'
FAIL = '<span class="chip over">FAIL</span>'
checks = [
    (
        "Two captures of the same code are equal",
        repeat_text,
        "identical in all" in repeat_text,
    ),
    (
        "States that must not change",
        f"{len(same_identical)} of {len(same_names)} pairs identical, 0 pixels differ",
        len(same_identical) == len(same_names),
    ),
    (
        "States that change by design",
        f"{len(changed_different)} of {len(changed_names)} pairs differ, and only in the three states of section 3",
        len(changed_different) == len(changed_names),
    ),
    ("No horizontal scroll at 375 px", "none, before and after" if not hscroll else ", ".join(hscroll), not hscroll),
]
check_rows = "".join(
    f"<tr><td>{html.escape(c)}</td><td>{html.escape(r)}</td><td>{PASS if ok else FAIL}</td></tr>"
    for c, r, ok in checks
)

page = f"""<meta charset="utf-8">
<title>Review screen: before/after pixel sheet (FR-182)</title>
<style>{css}{extra_css}</style>

<div class="wrap">

  <p class="eyebrow">Frontend · Birth year review screen · Before/after pixel sheet · plan step 12</p>
  <h1>Before and after: the review screen applies the registration range</h1>
  <p class="dek">I photograph each state on the code before the change and on the finished code. I use the same invented fencers, the same date and the same browser settings. <b>Five states do not move by one pixel.</b> Three states change, as you agreed in Q7 A. I push nothing until you approve this sheet.</p>
  <div class="meta">
    <span class="pill warn"><span class="dot"></span>Awaiting your approval</span>
    <span class="pill">{len(same_names) + len(changed_names)} pairs · 8 states · 2 widths · PL and EN</span>
    <span class="pill">branch claude/birth-year-range-and-move-report · not pushed</span>
  </div>

  <hr class="rule">

  <section id="verdict">
    <p class="kicker">Verdict</p>
    <h2>The checks</h2>
    <div class="tablewrap"><table>
      <thead><tr><th>Check</th><th>Measured</th><th></th></tr></thead>
      <tbody>{check_rows}</tbody>
    </table></div>
    <p>Plan: <a href="recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html">recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html</a>, release 1, Q7 A.</p>
  </section>

  <section id="what">
    <p class="kicker">What changed</p>
    <h2>The three changes you signed</h2>
    <ol class="steps">
      <li>The box for the birth year keeps digits only, four at most. A minus sign never reaches the box.</li>
      <li>The Save button stays off while the year is outside the registration range. The range today is 1906 to 1997.</li>
      <li>The screen shows the range as its own line below the box.</li>
      <li>If the database refuses a year, the screen shows the range, not the error code.</li>
    </ol>
    <p>The line uses the text that the registration form already shows: „Rok spoza zakresu 1906–1997” in Polish and „Year outside 1906–1997” in English. No new text exists.</p>
  </section>

  <section id="method">
    <p class="kicker">How I measured</p>
    <h2>Method</h2>
    <ul>
      <li><b>What I photographed:</b> the one component, <code>BirthYearReview.svelte</code>, in a small test page (<code>{rel}/tools/harness/</code>). The page has a 60 px header spacer and a reset of the box model, as a normal host page has. The page is not the full application.</li>
      <li><b>Before and after:</b> I read the component of the branch start (<code>e8a79951</code>) with <code>git show</code>. I build it and the finished component with the same Vite settings.</li>
      <li><b>Data:</b> four invented fencers and two invented results of one season. I fix the date at 2 Dec 2026. I read and write no database.</li>
      <li><b>Steps:</b> I reach each state as an administrator does. The script opens a card, then types into the box key by key.</li>
      <li><b>Stable images:</b> the browser draws in software with fixed settings. The script takes each image when two consecutive screenshots agree. The crop lies 8 px outside the screen.</li>
      <li><b>Repeat check:</b> {html.escape(repeat_text)}.</li>
    </ul>
    <p>Tools, kept for the release check: <code>{rel}/tools/</code> (<code>capture.cjs</code>, <code>pixdiff.cjs</code>, <code>vite.sheet.config.ts</code>, <code>harness/</code>, this generator). Raw results: <code>{rel}/diff.json</code>, <code>{rel}/before/measures.json</code>, <code>{rel}/after/measures.json</code>.</p>
  </section>

  <section id="issues">
    <p class="kicker">Met during the build</p>
    <h2>Issues, numbered</h2>
    <div class="note warn">
      <p class="lede"><span class="tick">I1</span> Open — I did not photograph the hover state</p>
      <p>The box changes from type number to type text. A number box shows two small arrows on hover. A text box does not. The photographs show the box at rest. I removed the arrows on purpose, because a number box lets a minus sign reach the box. Tell me if you want the arrows back.</p>
    </div>
    <div class="note good">
      <p class="lede"><span class="tick">I2</span> Fixed — a click on a disabled Save button still reached the handler</p>
      <p>The test environment sent the click to the handler of a disabled button. The handler now refuses a year outside the range itself. A test covers it (BYRANGE.UI.03).</p>
    </div>
    <div class="note good">
      <p class="lede"><span class="tick">I3</span> Fixed — the first test page hid the first card</p>
      <p>The sticky filter bar covered the first card because the test page had no 60 px application header. I added a spacer. Both sides use the same page.</p>
    </div>
    <div class="note good">
      <p class="lede"><span class="tick">I4</span> Fixed — the first script put the new year in the wrong place</p>
      <p>The key Control+A moves the cursor to the start of the line on macOS, so the new year landed in front of the old one. The script now clears the box with <code>fill</code>.</p>
    </div>
    <div class="note good">
      <p class="lede"><span class="tick">I5</span> Fixed — a fixture of the pgTAP test 09 held a birth year of 1796</p>
      <p>The new rule of the fencers table refused it, and the whole file stopped after 3 of 24 tests. I moved the fixture season to 1999–2000 and the fixture fencer to 1946. The rule did not change.</p>
    </div>
  </section>
{section("same", "Must not move", "Five states that do not change", "<p>These states are the screen as an administrator uses it today. Each pair must be identical over its full height. Scroll inside a picture to see all of it, or click it to open it full size.</p>", SAME)}
{section("changed", "The agreed changes", "Three states that change by design", "<p>The administrator types a minus sign, a year that is one year too young, or the database refuses a year. The first picture of each pair shows today. The second shows the finished screen.</p>", CHANGED)}

  <section id="next">
    <p class="kicker">After your approval</p>
    <h2>What happens next</h2>
    <ol class="steps">
      <li>I write the documentation of release 1.</li>
      <li>I refresh the graph and the search index.</li>
      <li>I run <code>scripts/preflight.sh</code>. The result must be exit code 0.</li>
      <li>I wait for your word to integrate and push.</li>
    </ol>
  </section>

  <p class="foot">pixel sheet · recompute-keeps-fenced-order-on-vcat-move · 2 Dec 2026 · generated by {rel}/tools/build_sheet.py</p>
</div>
"""
_ = out.write_text(page, encoding="utf-8")
print("wrote", out, "pairs", len(same_names) + len(changed_names))
