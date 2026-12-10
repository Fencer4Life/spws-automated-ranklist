"""Experiment 3: score the stable sequence against the predictions.

Usage: exp3_summary.py RESULTS_DIR RUNS
Prints RESULT lines and writes a Markdown table to $GITHUB_STEP_SUMMARY.
"""
import collections
import json
import os
import pathlib
import sys

folder, runs = pathlib.Path(sys.argv[1]), int(sys.argv[2])
by_run = collections.defaultdict(dict)
for f in folder.glob("r-*.json"):
    r = json.loads(f.read_text())
    by_run[r["n"]][r["attempt"]] = r

PAGES = ["ranklist", "calendar", "calculator", "scoring"]
final = collections.Counter()
missing = []
per_attempt = collections.defaultdict(lambda: [0, 0])  # attempt -> [machines, blocked]
loads_after_gate = [0, 0]  # total, ok
late_block = 0  # gate passed, bot-check page later in the same job
io = [0, 0]
octet = collections.defaultdict(lambda: [0, 0])
ip_seen = collections.defaultdict(set)
lines = []
for n in range(1, runs + 1):
    att = by_run.get(n, {})
    if 1 not in att:
        missing.append(n)
        final["no result"] += 1
        continue
    page_state = {}
    passed = 0
    for k in sorted(att):
        r = att[k]
        blocked = r["gate"]["blocked"]
        per_attempt[k][0] += 1
        per_attempt[k][1] += int(blocked)
        io[0] += 1
        io[1] += int(r["io"]["verdict"] == "ok")
        first = r["ip"].split(".")[0] + "." + r["ip"].split(".")[1] if r["ip"].count(".") == 3 else r["ip"]
        octet[first][0] += 1
        octet[first][1] += int(blocked)
        ip_seen[r["ip"]].add(blocked)
        if blocked:
            continue
        passed += 1
        if (r.get("gateEnd") or {}).get("blocked"):
            late_block += 1
        for p in r["pages"]:
            loads_after_gate[0] += 1
            loads_after_gate[1] += int(p["verdict"] == "ok")
            if p["blocked"]:
                late_block += 1
            s = page_state.setdefault(p["page"], {"ok": 0, "nodata": 0})
            if p["verdict"] == "ok":
                s["ok"] += 1
            elif p["verdict"] == "no-data":
                s["nodata"] += 1
    if passed == 0:
        verdict = "not seen"
    elif any(page_state.get(pg, {}).get("nodata", 0) >= 2 and page_state[pg]["ok"] == 0 for pg in PAGES):
        verdict = "BROKEN"
    elif all(page_state.get(pg, {}).get("ok", 0) >= 1 for pg in PAGES):
        verdict = "ok"
    else:
        verdict = "inconclusive"
    final[verdict] += 1
    chain = " > ".join(("blocked" if att[k]["gate"]["blocked"] else "pass") + f" {att[k]['ip']}" for k in sorted(att))
    lines.append(f"| {n} | {chain} | {verdict} |")

res = {
    "final": dict(final),
    "attempts": {k: {"machines": v[0], "blocked": v[1]} for k, v in sorted(per_attempt.items())},
    "loads_after_gate": {"total": loads_after_gate[0], "ok": loads_after_gate[1]},
    "late_block": late_block,
    "io": {"total": io[0], "ok": io[1]},
    "by_first_two_octets": {k: {"machines": v[0], "blocked": v[1]} for k, v in sorted(octet.items(), key=lambda x: -x[1][0])},
    "addresses_both_ways": sorted(ip for ip, s in ip_seen.items() if len(s) == 2),
    "distinct_addresses": len(ip_seen),
    "missing": missing,
}
print("RESULT " + json.dumps(res))
md = ["## Experiment 3: the stable sequence", "", "```json", json.dumps(res, indent=1), "```", "",
      "| Run | Machines (gate, address) | Verdict |", "| --- | --- | --- |", *lines]
out = os.environ.get("GITHUB_STEP_SUMMARY")
if out:
    with open(out, "a") as fh:
        fh.write("\n".join(md) + "\n")
