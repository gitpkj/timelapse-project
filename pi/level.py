"""Measures how far the starter has risen from the run's own photos: python3 level.py runs/<run>

Writes rise.csv in the run's folder: photo,top,mm. `top` is the row of the photo where the starter
starts and `mm` the rise, both blank if the top can't be found. Only photos not in the file yet are
looked at. `mm` uses the middle of up to five neighboring tops, because now and then one photo is
off, so the last two can still change when newer photos come in. A top that leaps from the one
before is left out too: that's the jar out of the box or being fed, not the starter.

The rise counts from the lowest the starter settles to before it has come up SETTLED mm, because a
stiff starter can slump first. Up to there it's 0. Waiting for a level top would be wrong: on the
first two batches the top evened out over hours, while the starter was already growing.

Containers are looked at in two ways. `whole_top` follows the surface from side to side and takes the
average, so a mound that sinks while the edges come up isn't growth. It needs fairly clean sides.
`strip_top` looks only at the glass jar's left side, where the starter is browner than the smears on
the glass: those fooled `whole_top` on the 2027-01-01 batch.

The camera and the jar's place on the rack must stay as they are; if either moves, or the starter
gets a new container, check JARS against a photo again.
"""
import csv, os, sys
from pathlib import Path

import cv2
import numpy as np

SIZE = (1640, 1232)
# Each container, from the first run it was used in: how to look, the columns and rows to search, and
# how many pixels are 1 mm.
JARS = [
    # The glass jar, left side only (its edge has been at 645 and 662), from "MASON" on the glass down
    # to its dark base. Its size gives 6.1 to 6.6 pixels, the laser's good run on 2026-12-31 6.9.
    ("00000000-000000", "strip", range(668, 740, 8), (560, 872), 6.7),
    # The square IKEA container, closer to the camera: about 767 pixels across where it's about 82 mm
    # wide, less a little because it's turned. Could be off by about 10 percent.
    ("20270101-224703", "whole", range(624, 1330, 12), (300, 880), 9.0),
]
STEP = 14  # rows compared above and below
CLEAR = 6  # how much browner the starter has to be
LEAP = 5  # mm between photos; a fast rise is 3 in 15 minutes
SPREAD = 20  # rows the strips may differ; the top slopes about 15 from the edge inwards
SETTLED = 2  # mm up from the lowest point: from here on it's growing, and the start stays put
STEEP = 12  # rows the surface may climb or drop from one column to the next


def jar(run):
    """How to look at a run's photos, by its name."""
    return [j for j in JARS if j[0] <= run][-1][1:]


def browns(path, columns, rows):
    """How brown each column is, row by row, or None if the photo can't be used."""
    img = cv2.imread(str(path))
    if img is None or img.shape[1::-1] != SIZE:
        return None
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    return np.stack([lab[rows[0]:rows[1], x:x + columns.step, 1:].sum(axis=2).mean(axis=1) for x in columns])


def strip_top(brown):
    """The row where the starter starts in a narrow strip, or None."""
    found = []
    for column in brown:
        sums = np.concatenate([[0], np.cumsum(column)])
        y = np.arange(STEP, len(column) - STEP)
        change = (sums[y + STEP] - 2 * sums[y] + sums[y - STEP]) / STEP
        best = int(np.argmax(change))
        if change[best] >= CLEAR:
            found.append(int(y[best]))
    if len(found) < 6:
        return None
    middle = float(np.median(found))
    return middle if np.median(np.abs(np.array(found) - middle)) <= SPREAD / 2 else None


def surface(brown):
    """The starter's surface, one row per column, and how clear it is in each."""
    sums = np.concatenate([np.zeros((len(brown), 1)), np.cumsum(brown, axis=1)], axis=1)
    means = (sums[:, STEP:] - sums[:, :-STEP]) / STEP  # of the STEP rows from each row down
    y = np.arange(STEP, brown.shape[1] - STEP)
    # Under the surface it's starter all the way down; under a smear there's clear plastic again.
    least = np.minimum.accumulate(means[:, ::-1], axis=1)[:, ::-1]
    clear = np.clip(least[:, y] - means[:, y - STEP], -5, 25)
    # The clearest unbroken line from side to side.
    total, steps = -clear[0], []
    for column in clear[1:]:
        padded = np.pad(total, STEEP, constant_values=1e9)
        climbs = np.stack([padded[k:k + len(total)] + 0.25 * abs(k - STEEP) for k in range(2 * STEEP + 1)])
        best = climbs.argmin(axis=0)
        steps.append(best - STEEP)
        total = climbs.min(axis=0) - column
    line = [int(total.argmin())]
    for step in reversed(steps):
        line.append(line[-1] + int(step[line[-1]]))
    line = np.array(line[::-1])
    return y[line], clear[np.arange(len(line)), line]


def whole_top(brown):
    """The average row of the whole surface, or None if too little of it is clear."""
    line, clear = surface(brown)
    return round(float(line.mean()), 1) if (clear >= CLEAR).mean() >= 0.7 else None


def top(path, how, columns, rows):
    """The row where the starter starts, or None."""
    brown = browns(path, columns, rows)
    found = None if brown is None else (whole_top if how == "whole" else strip_top)(brown)
    return None if found is None else rows[0] + found


def measure(folder):
    out = folder / "rise.csv"
    how, columns, rows, px_per_mm = jar(folder.resolve().name)
    tops = {}
    if out.exists():
        with out.open(newline="") as f:
            tops = {r["photo"]: float(r["top"]) if r["top"] else None for r in csv.DictReader(f)}
    names = sorted(p.name for p in folder.glob("*.jpg"))
    for name in names:
        if name not in tops:
            tops[name] = top(folder / name, how, columns, rows)
    good, last = {}, None
    for name in names:
        t = tops[name]
        if t is not None and (last is None or abs(t - last) <= LEAP * px_per_mm):
            good[name] = last = t
    smooth = {}
    for i, name in enumerate(names):
        if name in good:
            smooth[name] = float(np.median([good[n] for n in names[max(0, i - 2):i + 3] if n in good]))
    # Rows count downwards, so the lowest point is the highest row.
    start = began = None
    for name, t in smooth.items():
        if start is None or t >= start:
            start, began = t, name
        elif start - t >= SETTLED * px_per_mm:
            break
    part = out.with_suffix(".part")
    with part.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["photo", "top", "mm"])
        for name in names:
            t = tops[name]
            mm = "" if name not in smooth else 0.0 if name <= began else round((start - smooth[name]) / px_per_mm, 1)
            w.writerow([name, "" if t is None else t, mm])
    os.replace(part, out)


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
