"""Make the guide page of the probe kit from manifest.json and the style of the plan page.

Run after make_kit.py:  python3 make_guide.py
Writes doc/plans/ft-age-probe-kit-guide-2026-12-01.html
"""

import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
PLANS = KIT.parent
ZIP_PATH = KIT / "ft-age-probe-kit.zip"

manifest = json.loads((KIT / "manifest.json").read_text(encoding="utf-8"))

plan = (PLANS / "evf-seed-files-lomianki-plan-2026-11-30.html").read_text(encoding="utf-8")
head = plan[: plan.index("</style>") + len("</style>")]
head = head.replace(
    "<title>EVF seed files for Łomianki · plan</title>",
    "<title>Fencing Time age category · probe kit</title>",
)
assert "probe kit" in head

GROUPS = {
    "P1": "The root attribute <code>Categorie</code>",
    "P2": "A custom name or a short name of the event",
    "P3": "An empty gender",
    "P4": "Birth dates of the fencers",
    "P5": "The ages in the title",
}
rows = []
current = None
for item in manifest:
    if item["group"] != current:
        current = item["group"]
        rows.append(f'        <tr><td colspan="4"><b>{current} · {GROUPS[current]}</b></td></tr>')
    change = html.escape(item["change"]).replace("&quot;", '"')
    rows.append(
        f'        <tr><td>{item["n"]:02d}</td><td><code>{item["id"]}.xml</code></td>'
        f'<td>{change}</td><td>{html.escape(item["look"])}</td></tr>'
    )
table_rows = "\n".join(rows)
count = len(manifest)

body = f"""
<div class="wrap">

  <p class="eyebrow">Registration · FTL seed files · Fencing Time age category · Probe kit</p>
  <h1>The probe kit: {count} files to import in Fencing Time</h1>
  <p class="dek">Each file tests one value of the root of our XML file. You import all files in one test tournament and send me three screenshots. <b>The test takes approximately 10 minutes.</b> It is step A of the plan <code>ft-age-category-in-seed-files-plan-2026-12-01.html</code>.</p>
  <div class="meta">
    <span class="pill"><span class="dot"></span>{count} files · 3 invented fencers</span>
    <span class="pill">Your answer Q1 A, 1 Dec 2026</span>
  </div>

  <hr class="rule">

  <section>
    <p class="kicker">01 · What you get</p>
    <h2>One ZIP file with {count} XML files</h2>
    <p>The ZIP file is on this computer:</p>
    <p><code>{ZIP_PATH}</code></p>
    <ul>
      <li>The number of each file is from 01 to {count}. The same number starts the <code>ID</code> of the file.</li>
      <li>Each file is a competition for épée with the same three invented fencers.</li>
      <li>File 01 is the control. It is equal, byte for byte, to what our export writes today. Your screenshot of 1 Dec shows its result: Vet-50.</li>
      <li>Each other file differs from file 01 in one value. Section 04 lists the value of each file.</li>
    </ul>
  </section>

  <section>
    <p class="kicker">02 · Before you start</p>
    <h2>Three invented fencers stay in the Fencing Time database</h2>
    <p>The guide says that Fencing Time adds each fencer of a loaded tournament file to its database for good (page 41). It also says that you cannot delete fencers from the database (page 45). The guide does not say this for an XML import. I expect the same.</p>
    <p>The kit holds three fencers. They are <code>ZZPROBA (2) Alfa</code>, <code>ZZPROBB (3) Beta</code> and <code>ZZPROBC (3) Gamma</code>. All {count} files use the same three. Thus the database gets three new entries, not more. I checked that no fencer and no registration of LOCAL has one of these names.</p>
    <div class="note accent">
      <p class="lede">Your choice: where to run the test</p>
      <p><b>Option A (recommended).</b> Use a computer that does not run the event of Łomianki. The three entries then stay away from it.</p>
      <p><b>Option B.</b> Use the computer of the event, and accept the three entries. Their names are invented, and they hold no other data. Nobody sees them, unless someone searches the database.</p>
      <p><b>Option C.</b> Use the computer of the event, and save its database first. Select Tools → Move Master Database to/from Another Computer. After the test, restore the database from that file (guide, pages 180 and 181). The restore replaces all data of the database, so I do not recommend it for a test.</p>
    </div>
  </section>

  <section>
    <p class="kicker">03 · What you do</p>
    <h2>Twelve steps</h2>
    <ol class="steps">
      <li>Copy the ZIP file to the computer that has Fencing Time.</li>
      <li>Unzip the file into a new folder.</li>
      <li>Start Fencing Time.</li>
      <li>Select File → New Tournament from XML Files.</li>
      <li>Type a name for the test tournament, for example <code>PROBE</code>, and a date.</li>
      <li>Select the same authority as for Łomianki. Your screenshot shows „Federacja: PZS”. Click „OK”.</li>
      <li>In the window „Import Event from XML Files”, click „Add Event”. Select all {count} files of the folder.</li>
      <li>Take a screenshot of the list of events in this window. If the list is longer than the window, scroll and take more screenshots.</li>
      <li>Click „Import”. Do not change a value in the window first.</li>
      <li>Take a screenshot of the list „Zawody” of the new tournament. Scroll and take more screenshots, until all {count} rows show.</li>
      <li>Open the age eligibility chart: Help → Age Eligibility Chart. Take a screenshot of the full chart.</li>
      <li>Send me all screenshots. Close the test tournament and do not run it.</li>
    </ol>
    <div class="note warn">
      <p class="lede">Four notes for the screenshots</p>
      <ul>
        <li>I expect that the import window shows the ID of each event. The guide says that you cannot change the ID there (page 144). If a row shows no ID, I read the rows in the order of the numbers 01 to {count}.</li>
        <li>The guide says that the chart shows the age categories of the <b>default</b> authority (page 183). If your default authority is not PZS, tell me which it is.</li>
        <li>If the window rejects a file, or marks it with a warning, write down its number.</li>
        <li>If Fencing Time changes the list while you scroll, send a screenshot of each part.</li>
      </ul>
    </div>
  </section>

  <section>
    <p class="kicker">04 · The files</p>
    <h2>What each file changes</h2>
    <div class="tablewrap"><table>
      <thead><tr><th>No.</th><th>File</th><th>What changes in the root</th><th>What I look at</th></tr></thead>
      <tbody>
{table_rows}
      </tbody>
    </table></div>
    <p>File 01 and the file for <code>V</code> in group P1 are the same file. File 30 has the control root and adds a birth date to each fencer. The three fencers are born from 1960 to 1962. In 2026 they are 64 to 66 years old. Thus Fencing Time shows Vet-60 only if it uses the birth dates.</p>
  </section>

  <section>
    <p class="kicker">05 · The result</p>
    <h2>What I do with your screenshots</h2>
    <ul>
      <li>From group P1, I make the table: value of <code>Categorie</code> → age category in Fencing Time.</li>
      <li>From group P5 and P4, I see if Fencing Time reads the ages from the title or from the birth dates.</li>
      <li>From group P2, I see if Fencing Time uses a custom name from the file. Then each file of the export also gets its name.</li>
      <li>From file 29, I see if an empty gender imports with no error.</li>
      <li>From the chart, I choose the combined veteran category for the POOLS-MIXED file, the pick-list and the V0 files. I use the category with the widest range of birth years, and I show you the chart before I write.</li>
    </ul>
  </section>

  <p class="foot">Probe kit · Fencing Time age category · 1 Dec 2026.<br>
  Made by <code>doc/plans/ft-age-probe-kit/tools/make_kit.py</code> and <code>make_guide.py</code>. The files are in <code>doc/plans/ft-age-probe-kit/files</code>. The list of files is in <code>manifest.json</code>.<br>
  Sources: Fencing Time 4.7 User’s Guide, pages 41, 45, 143, 144, 180, 181 and 183.</p>

</div>
"""

out = PLANS / "ft-age-probe-kit-guide-2026-12-01.html"
out.write_text(head + "\n" + body, encoding="utf-8")
print(out, out.stat().st_size, "bytes")
