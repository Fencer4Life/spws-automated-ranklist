"""Make the picture sheet of FR-181 from the captures of ftl.cjs and the result of compare.cjs.

Run after the captures:  python3 build_sheet.py
Writes doc/plans/pools-mixed-ppw-mpw-picture-sheet-2026-12-01.html
"""

import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHEET = HERE.parent
PLANS = SHEET.parent
OUT = PLANS / "pools-mixed-ppw-mpw-picture-sheet-2026-12-01.html"

plan = (PLANS / "ft-age-category-in-seed-files-plan-2026-12-01.html").read_text(encoding="utf-8")
head = plan[: plan.index("</style>") + len("</style>")]
head = head.replace(
    "<title>Fencing Time age category in the seed files · plan</title>",
    "<title>POOLS-MIXED only at PPW and MPW · picture sheet</title>",
)
assert "picture sheet" in head
head = head.replace(
    "</style>",
    """  .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; align-items: start; margin: 10px 0 26px; }
  .pair figure { margin: 0; }
  .pair img { width: 100%; height: auto; border: 1px solid var(--rule, #d8d2c4); display: block; }
  .pair figcaption { font-size: 13px; margin: 0 0 6px; }
  @media (max-width: 720px) { .pair { grid-template-columns: 1fr; } }
</style>""",
)

before = json.loads((SHEET / "before" / "files.json").read_text(encoding="utf-8"))
after = json.loads((SHEET / "after" / "files.json").read_text(encoding="utf-8"))
compare = {row["name"]: row for row in json.loads((SHEET / "compare.json").read_text(encoding="utf-8"))}
bands = json.loads((SHEET / "bands.json").read_text(encoding="utf-8"))

STATES = {
    "1-ppw": ("PPW event", "<code>PPW2-2026-2027</code>, an event of SPWS. Only its summary lines change (S2 A)."),
    "2-pew": ("EVF event", "<code>PEW5efs-2026-2027</code>, the EVF event of Łomianki, with the EVF ranking read on 6 Dec 2026."),
    "3-pps": ("PZSz event", "<code>PPS2e-2026-2027</code>, an event of PZSz."),
}
VIEWS = [("desktop", "pl"), ("desktop", "en"), ("phone", "pl"), ("phone", "en")]


def result(name: str) -> str:
    row = compare.get(name, {})
    if row.get("diff") == 0 and "error" not in row:
        return f"Identical, pixel for pixel ({html.escape(row['size'])})"
    if row.get("diff") and "error" not in row:
        rows = ", ".join(f"{a} to {b}" for a, b in bands.get(name, []))
        return f"Same size. {row['diff']} pixels differ, only in the rows {rows}: the summary lines"
    if row.get("error") == "height differs":
        was, now = (s.strip() for s in row["size"].split("vs"))
        return f"Changed: the height goes from {html.escape(was)} to {html.escape(now)}"
    return "Changed: " + html.escape(json.dumps(row))


rows = []
for state, (label, _) in STATES.items():
    for width, lang in VIEWS:
        name = f"{state}__{width}__{lang}.png"
        b, a = before[name], after[name]
        rows.append(
            f"        <tr><td>{label}</td><td>{width}, {lang.upper()}</td>"
            f"<td>{len(b)} → {len(a)}</td><td>{result(name)}</td></tr>"
        )
table = "\n".join(rows)

pictures = []
for state, (label, what) in STATES.items():
    pictures.append(f'    <h3>{label}</h3>\n    <p>{what}</p>')
    for width, lang in VIEWS:
        name = f"{state}__{width}__{lang}.png"
        pictures.append(
            f'    <div class="pair">\n'
            f'      <figure><figcaption>Before · {width} · {lang.upper()}</figcaption>'
            f'<img src="pools-mixed-sheet/before/{name}" alt="{label}, before, {width}, {lang}" loading="lazy"></figure>\n'
            f'      <figure><figcaption>After · {width} · {lang.upper()}</figcaption>'
            f'<img src="pools-mixed-sheet/after/{name}" alt="{label}, after, {width}, {lang}" loading="lazy"></figure>\n'
            f"    </div>"
        )
pictures_html = "\n".join(pictures)

body = f"""
<div class="wrap">

  <p class="eyebrow">Registration · FTL seed files · FR-181 · Picture sheet</p>
  <h1>The download page before and after: POOLS-MIXED only at PPW and MPW events</h1>
  <p class="dek">This sheet shows the download page of three events, before and after step C. On the page of a PPW event, only the summary line of each weapon changes: it now has the correct plural (S2 A). The page of an EVF event and of a PZSz event also loses the POOLS-MIXED rows and gets the new texts. <b>You approved this sheet in chat on 1 Dec 2026, „Sign off step C”.</b></p>
  <div class="meta">
    <span class="pill"><span class="dot"></span>12 views: 3 events × desktop 1280 / phone 375 × PL / EN</span>
    <span class="pill">Invented people · no database read</span>
    <span class="pill"><span class="dot"></span>Approved 1 Dec · S1 A · S2 A</span>
  </div>

  <hr class="rule">

  <section>
    <p class="kicker">00 · Terms</p>
    <h2>The names on this sheet</h2>
    <div class="tablewrap"><table>
      <thead><tr><th>Name</th><th>Meaning</th><th>Source</th></tr></thead>
      <tbody>
        <tr><td>Download page</td><td>The page <code>&lt;spws-ftl-export&gt;</code>, where the organizer downloads the seed files of an event.</td><td><code>frontend/src/components/FtlExport.svelte</code></td></tr>
        <tr><td>Before</td><td>The build of the commit <code>a2f799bd</code>: release 1, the code on PROD today.</td><td><code>git archive HEAD frontend</code></td></tr>
        <tr><td>After</td><td>The build of the working tree of this change, with step C.</td><td>This branch, not committed</td></tr>
        <tr><td>View</td><td>One event, one width and one language.</td><td>This sheet</td></tr>
      </tbody>
    </table></div>
  </section>

  <section>
    <p class="kicker">01 · Method</p>
    <h2>Two builds, one set of data, one fixed way to draw</h2>
    <p>I used the method of the sheet of 30 Nov (<code>evf-block-pixel-sheet-2026-11-30.html</code>). The tool <code>pools-mixed-sheet/tools/ftl.cjs</code> is a copy of its tool, with two changes. It adds the PZSz event, and it opens each weapon group, so the file rows show.</p>
    <ul>
      <li>Two custom-element builds: before and after. Playwright gets each build through <code>route()</code> and draws the page with no graphics card.</li>
      <li>The tool answers each data request with invented people. It blocks each other host. Thus the tool reads no database.</li>
      <li>No invented surname matches a fencer or an entry on LOCAL: 0 of 373 fencers and 0 of 230 entries (1 Dec 2026).</li>
      <li>I captured the after build two times, also after the fix of I187. Each time, the two runs are identical in all 12 views. Thus a difference between before and after comes from the code, not from the drawing.</li>
      <li>The tool <code>pools-mixed-sheet/tools/bands.py</code> finds the rows where two pictures of the same size differ.</li>
      <li>The tool <code>pools-mixed-sheet/tools/compare.cjs</code> compares each pair, pixel for pixel. The tool cannot compare a view with a new height in place, so it reports that view as changed.</li>
    </ul>
  </section>

  <section>
    <p class="kicker">02 · Result</p>
    <h2>The PPW page changes only in its summary lines, the two other pages lose the POOLS-MIXED rows</h2>
    <div class="tablewrap"><table>
      <thead><tr><th>Event</th><th>View</th><th>Files on the page</th><th>Pixels</th></tr></thead>
      <tbody>
{table}
      </tbody>
    </table></div>
    <h3>What changes in the text</h3>
    <p>I also compared the full text of the page, before and after, for each event and each language. On each of the three pages, the summary lines get the correct plural (I187, S2 A):</p>
    <ul>
      <li>„2 tabel DE” becomes „2 tabele DE”, and „1 tabel DE” becomes „1 tabela DE”.</li>
      <li>„1 DE tables” becomes „1 DE table”. „2 DE tables” stays.</li>
    </ul>
    <p>On the PPW page, nothing else changes. For the two other events, these parts also change:</p>
    <ul>
      <li>The two POOLS-MIXED rows are not on the page.</li>
      <li>The summary line of each weapon has no part „eliminacje mix +” („mixed pools +”).</li>
      <li>The file counts change: 5 files become 3.</li>
      <li>Step 2 has the new text: „Każdy plik DE to osobne zawody z własnymi grupami i własną eliminacją.” („Each DE file is one competition with its own pools and its own elimination.”).</li>
      <li>The EVF event only: the first paragraph of the EVF block has the new text, which you signed in step C.</li>
    </ul>
    <p>No other text changes.</p>
  </section>

  <section>
    <p class="kicker">03 · The pictures</p>
    <h2>Before on the left, after on the right</h2>
{pictures_html}
  </section>

  <section>
    <p class="kicker">04 · Decide</p>
    <h2>Your decisions</h2>
    <div class="note">
      <p class="lede">S1 · The sheet: you approved it on 1 Dec 2026</p>
      <p>Your words in chat: „Sign off step C”. The same words sign the text of the ADR-080 amendment of 2026-12-01.</p>
    </div>
    <div class="note">
      <p class="lede">S2 · I187: you chose A on 1 Dec 2026</p>
      <p>The summary line of a weapon now writes the count of DE tables in the plural of each language. Polish: „1 tabela”, „2 tabele” to „4 tabele”, „5 tabel”. English: „1 DE table”, „2 DE tables”. The rule of the season rules modal moved to <code>lib/locale.svelte.ts</code> as <code>pluralKey</code>, and both pages use it. Tests FTLSUM.01 to FTLSUM.03 failed first, then passed after the code. The gate TR.02 now also checks the six new keys.</p>
    </div>
  </section>

  <p class="foot">Picture sheet · FR-181 · POOLS-MIXED only at PPW and MPW events · 1 Dec 2026.<br>
  Made by <code>doc/plans/pools-mixed-sheet/tools/ftl.cjs</code>, <code>compare.cjs</code> and <code>build_sheet.py</code>. Plan: <code>ft-age-category-in-seed-files-plan-2026-12-01.html</code>, step C.</p>

</div>
"""

OUT.write_text(head + "\n" + body, encoding="utf-8")
print(OUT, OUT.stat().st_size, "bytes")
