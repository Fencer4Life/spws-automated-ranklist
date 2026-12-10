"""Experiment 3: which runs need a fresh machine after attempt K.

Usage: exp3_plan.py RESULTS_DIR K
Writes list=[...] and count=N to $GITHUB_OUTPUT (or prints them).
"""
import json
import os
import pathlib
import sys

folder, k = pathlib.Path(sys.argv[1]), int(sys.argv[2])
need = []
for f in sorted(folder.glob(f"r-{k}-*.json")):
    r = json.loads(f.read_text())
    if r.get("needsFresh"):
        need.append(r["n"])
need.sort()
lines = [f"list={json.dumps(need)}", f"count={len(need)}"]
print("\n".join(lines))
out = os.environ.get("GITHUB_OUTPUT")
if out:
    with open(out, "a") as fh:
        fh.write("\n".join(lines) + "\n")
