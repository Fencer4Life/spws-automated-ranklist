"""The bands of rows where a before and an after picture of the same size differ.

Run with the project's Python (it has Pillow):  .venv/bin/python bands.py
Writes doc/plans/pools-mixed-sheet/bands.json: {picture: [[first row, last row], ...]}.
A picture pair of different sizes gets no entry; compare.cjs reports it.
"""

import json
from pathlib import Path

from PIL import Image, ImageChops

SHEET = Path(__file__).resolve().parent.parent
out: dict[str, list[list[int]]] = {}
for before in sorted((SHEET / "before").glob("*.png")):
    after = SHEET / "after" / before.name
    a = Image.open(before).convert("RGB")
    b = Image.open(after).convert("RGB")
    if a.size != b.size:
        continue
    diff = ImageChops.difference(a, b).convert("L")
    width, height = diff.size
    px = diff.load()
    assert px is not None
    rows = [y for y in range(height) if any(px[x, y] for x in range(width))]
    bands: list[list[int]] = []
    for y in rows:
        if bands and bands[-1][1] == y - 1:
            bands[-1][1] = y
        else:
            bands.append([y, y])
    out[before.name] = bands
(SHEET / "bands.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
print(json.dumps(out))
