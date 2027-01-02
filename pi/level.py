"""Measures how far the starter has risen from the run's own photos: python3 level.py runs/<run>

Writes rise.csv in the run's folder: photo,top,mm. `top` is the row of the photo where the starter
starts, `mm` the rise since the run's first photo, and both are blank if the top can't be found.
Only photos not in the file yet are measured. `mm` uses the middle of up to five neighboring tops,
because now and then one photo catches the haze just above the starter, so the last two can still
change when newer photos come in. A top that leaps from the one before is left out too: that's the
jar out of the box or being fed, not the starter.

It looks at the left side of the jar, where the starter is browner than smears on the glass. The
camera and the jar's place on the rack must stay as they are; if either moves, or the starter gets a
new container, check COLUMNS and JARS against a photo again.
"""
import csv, os, sys
from pathlib import Path

import cv2
import numpy as np

SIZE = (1640, 1232)
COLUMNS = range(668, 740, 8)  # the jar's left edge has been at 645 and 662
# Each container, from the first run it was used in: the rows to search and how many pixels are 1 mm.
JARS = [
    # The glass jar: from "MASON" on the glass down to its dark base. Its size gives 6.1 to 6.6 pixels,
    # the laser's good run on 2026-12-31 6.9.
    ("00000000-000000", (560, 872), 6.7),
    # The square IKEA container, closer to the camera: about 767 pixels across where it's about 82 mm
    # wide, less a little because it's turned. Could be off by about 10 percent.
    ("20270101-224703", (300, 872), 9.0),
]
STEP = 14  # rows compared above and below
CLEAR = 6  # how much browner the starter has to be
LEAP = 5  # mm between photos; a fast rise is 3 in 15 minutes
SPREAD = 20  # rows the strips may differ; the top slopes about 15 from the edge inwards


def jar(run):
    """The rows to search and the pixels per mm for a run, by its name."""
    return [j for j in JARS if j[0] <= run][-1][1:]


def top(path, rows):
    """The row where the starter starts, or None."""
    img = cv2.imread(str(path))
    if img is None or img.shape[1::-1] != SIZE:
        return None
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    found = []
    for x in COLUMNS:
        brown = lab[rows[0]:rows[1], x:x + 8, 1:].sum(axis=2).mean(axis=1)
        sums = np.concatenate([[0], np.cumsum(brown)])
        y = np.arange(STEP, len(brown) - STEP)
        change = (sums[y + STEP] - 2 * sums[y] + sums[y - STEP]) / STEP
        best = int(np.argmax(change))
        if change[best] >= CLEAR:
            found.append(rows[0] + int(y[best]))
    if len(found) < 6:
        return None
    middle = float(np.median(found))
    return middle if np.median(np.abs(np.array(found) - middle)) <= SPREAD / 2 else None


def measure(folder):
    out = folder / "rise.csv"
    rows, px_per_mm = jar(folder.resolve().name)
    tops = {}
    if out.exists():
        with out.open(newline="") as f:
            tops = {r["photo"]: float(r["top"]) if r["top"] else None for r in csv.DictReader(f)}
    names = sorted(p.name for p in folder.glob("*.jpg"))
    for name in names:
        if name not in tops:
            tops[name] = top(folder / name, rows)
    # The start is the first photo. Without it there's nothing to count from.
    start = tops[names[0]] if names else None
    good, last = {}, None
    for name in names:
        t = tops[name]
        if t is not None and (last is None or abs(t - last) <= LEAP * px_per_mm):
            good[name] = last = t
    part = out.with_suffix(".part")
    with part.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["photo", "top", "mm"])
        for i, name in enumerate(names):
            t = tops[name]
            near = [good[n] for n in names[max(0, i - 2):i + 3] if n in good]
            mm = "" if name not in good or start is None else round((start - np.median(near)) / px_per_mm, 1) if i else 0.0
            w.writerow([name, "" if t is None else t, mm])
    os.replace(part, out)


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
