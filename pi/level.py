"""Measures how far the starter has risen from the run's own photos: python3 level.py runs/<run>

Works with any see-through container and has no settings. The container has to be in the middle of
the photo, and it and the camera have to stay put during a run.

Writes rise.csv in the run's folder: photo,height,pct,mm. `height` is how deep the starter is in the
photo, in pixels, `pct` the rise as a percent of its starting height (100 is doubled) and `mm` the
rise in millimeters, only when the scale is known. Blank means it couldn't tell. Only photos not in
the file yet are looked at.

How it looks:
1. The run's first good photo gives the container: the dark line where it touches what it stands on,
   and how far the yellow of the starter goes to either side. That's kept in jar.json.
2. The surface is the clearest unbroken line from side to side with starter all the way down below
   it. Under a smear there's clear glass again, which is how it tells them apart. After that, each
   photo is followed from the one before, no faster than starter can grow, so the line can't jump to
   a smear.
3. The height is the average over the whole width, so a mound that sinks while the edges come up
   isn't growth.
4. The rise counts from the lowest point before it has come up SETTLED, because a stiff starter can
   slump first. Waiting for a level top would be wrong: it evens out over hours while it grows.

Millimeters come from the printed sticker (sticker.py) if one is in view, or from "px_per_mm" put in
the run's jar.json by hand.
"""
import csv, json, os, sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

WIDE = 1640  # photos are brought to this width first, so the sizes below always fit
STEP = 14  # rows compared above and below
COL = 12  # width of a column
COLUMNS = np.arange(304, 1336, COL)
MIDDLE = len(COLUMNS) // 2
FAST = 2  # rows a minute the surface can move. Starter isn't faster, but a jump to a smear would be
BAND = 22  # rows compared above and below once the surface is known
STEEP = 12  # rows it can climb or drop from one column to the next
CLEAR = 0.1  # how much yellower than what's above it, as a share of the starter's own yellow
SOLID = 0.65  # how far from clear glass to starter everything below the surface has to be
SETTLED = 0.1  # of the starting height: from here on it's growing, and the start stays put
STICKER_MM = 20  # the black square's side


def load(path):
    """The photo's lightness, its yellowness, and the photo itself, or None. Yellow alone, because an
    orange mat shines through the bottom of the container."""
    img = cv2.imread(str(path))
    if img is None:
        return None
    if img.shape[1] != WIDE:
        img = cv2.resize(img, (WIDE, round(img.shape[0] * WIDE / img.shape[1])), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    return lab[..., 0], lab[..., 2] - 128, img


def tone(light, yellow, by):
    """What sets the starter apart from clear glass: its yellow, or in a dark room its brightness."""
    return yellow if by == "yellow" else light / 3


def strips(channel, columns):
    return np.stack([channel[:, x:x + COL].mean(axis=1) for x in columns])


def means(rows, n=STEP):
    """For each row, the mean of the n rows from there down."""
    sums = np.concatenate([np.zeros((len(rows), 1)), np.cumsum(rows, axis=1)], axis=1)
    return (sums[:, n:] - sums[:, :-n]) / n


def best_line(score, steep, slope):
    """The unbroken line from side to side with the highest score: one row per column."""
    total, steps = -score[0], []
    for column in score[1:]:
        padded = np.pad(total, steep, constant_values=1e9)
        climbs = np.stack([padded[k:k + len(total)] + slope * abs(k - steep) for k in range(2 * steep + 1)])
        best = climbs.argmin(axis=0)
        steps.append(best - steep)
        total = climbs.min(axis=0) - column
    line = [int(total.argmin())]
    for step in reversed(steps):
        line.append(line[-1] + int(step[line[-1]]))
    return np.array(line[::-1])


def find_jar(light, yellow, least=10):
    """{first, last, base}: the columns the container covers and the row its bottom is at in each, or
    None if there's no container with starter in the photo."""
    tall = light.shape[0]
    # In the middle of the photo: the strongest step to dark with something yellow right above it.
    middle = range(WIDE // 2 - 96, WIDE // 2 + 96, COL)
    k, y = means(strips(light, middle)), np.arange(300, tall - 60)
    dark = np.median(k[:, y - STEP] - k[:, y], axis=0)
    above = np.median(means(strips(yellow, middle), 40)[:, y - 44], axis=0)
    dark = np.where(above > 12, dark, 0)
    if dark.max() < least:
        return None
    seed = int(y[dark.argmax()])
    # Follow that line to both sides.
    top, n = seed - 90, min(seed + 90, tall - 2 * STEP) - seed + 90
    k = means(strips(light, COLUMNS)[:, top - STEP:top + n + STEP])
    dark = np.clip(k[:, :n] - k[:, STEP:STEP + n], 0, 40) - 0.03 * np.abs(np.arange(n) - 90)
    line = best_line(dark, 6, 0.4)
    dark, base = dark[np.arange(len(line)), line], top + line
    # The container ends where the dark line or the yellow above it does.
    near = np.array([np.median(c[b - 34:b - 8]) for c, b in zip(strips(yellow, COLUMNS), base)])
    core = slice(MIDDLE - 6, MIDDLE + 7)
    good = (dark > 0.3 * np.median(dark[core])) & (near > 0.6 * np.median(near[core]))

    def end(step):
        i = last = MIDDLE
        while 0 <= i < len(good) and abs(i - last) <= 3:
            if good[i]:
                last = i
            i += step
        return last
    first, last = end(-1), end(1)
    trim = max(1, round((last - first) * 0.07))  # the sides of a container bend the light
    first, last = first + trim, last - trim
    return {"first": first, "last": last, "base": base[first:last + 1].tolist()} if last - first >= 11 else None


def clear_share(score, line, yellow, base):
    """The share of columns where the surface stands out."""
    own = np.median([np.median(c[b - 34:b - 10]) for c, b in zip(yellow, base)])
    return float((score[np.arange(len(line)), line] >= CLEAR * own).mean())


def first_surface(yellow, base):
    """The starter's surface, one row per column, and the share of columns where it's clear."""
    k = means(yellow)
    step = k[:, STEP:] - k[:, :-STEP]  # column i, row STEP + n
    score = np.full(step.shape, -30.0)
    high = 200
    for i, bottom in enumerate(base):
        low = bottom - STEP - 4
        if low - high < 2:
            continue
        here = step[i, high - STEP:low - STEP]
        starter = np.median(yellow[i, bottom - 34:bottom - 10])
        least = np.minimum.accumulate(k[i, high:low][::-1])[::-1]
        solid = 2 * (least - (1 - SOLID) * k[i, high - STEP:low - STEP] - SOLID * starter) + 6
        # A clear step to starter further down means this one is only a smear.
        lower = np.maximum.accumulate(np.concatenate([here[STEP:], np.full(STEP, -9)])[::-1][:len(here)])[::-1]
        score[i, high - STEP:low - STEP] = np.clip(np.minimum(here, solid) - 1.5 * np.maximum(0, lower - 0.45 * np.maximum(here, 8)), -8, 25)
    line = best_line(score, STEEP, 0.25)
    return STEP + line, clear_share(score, line, yellow, base)


def next_surface(yellow, base, before, minutes):
    """The same, followed from the surface in the photo before this one, `minutes` earlier."""
    k = means(yellow, BAND)
    step = k[:, BAND:] - k[:, :-BAND]
    score = np.full(step.shape, -30.0)
    near = round(min(40, max(10, FAST * minutes)))
    for i, bottom in enumerate(base):
        high, low = max(200, int(before[i]) - near), min(bottom - STEP - 4, int(before[i]) + near + 1)
        if low - high >= 2:
            score[i, high - BAND:low - BAND] = np.clip(step[i, high - BAND:low - BAND], -8, 25)
    line = best_line(score, STEEP, 0.25)
    return BAND + line, clear_share(score, line, yellow, base)


def taken(name):
    """When a photo was taken, from its name, or None."""
    try:
        return datetime.strptime(name[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def still_there(light, columns, base):
    """How dark the line under the container is. Gone means the container is too, or it moved."""
    k = means(strips(light, columns))
    return float(np.median([max(k[i, b - STEP + d] - k[i, b + d] for d in range(-6, 7)) for i, b in enumerate(base)]))


def find_sticker(img):
    """(pixels per mm, its left and right edge), or None."""
    if not hasattr(cv2, "aruco"):
        return None
    marks = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if hasattr(cv2.aruco, "ArucoDetector"):
        corners, ids, _ = cv2.aruco.ArucoDetector(marks, cv2.aruco.DetectorParameters()).detectMarkers(gray)
    else:
        corners, ids, _ = cv2.aruco.detectMarkers(gray, marks, parameters=cv2.aruco.DetectorParameters_create())
    for c, n in zip(corners, [] if ids is None else ids.ravel()):
        if n == 0:
            c = c[0]
            # Its height: on a round jar the width looks narrower than it is.
            side = (np.linalg.norm(c[0] - c[3]) + np.linalg.norm(c[1] - c[2])) / 2
            return float(side) / STICKER_MM, float(c[:, 0].min()), float(c[:, 0].max())
    return None


def measure(folder):
    out, kept = folder / "rise.csv", folder / "jar.json"
    heights, jar = {}, {}
    if kept.exists():
        jar = json.loads(kept.read_text())
    if out.exists() and "line" in jar:
        with out.open(newline="") as f:
            heights = {r["photo"]: float(r["height"]) if r["height"] else None for r in csv.DictReader(f)}
    names = sorted(p.name for p in folder.glob("*.jpg"))
    for name in names:
        if name in heights:
            continue
        heights[name] = None
        photo = load(folder / name)
        if photo is None:
            continue
        light, yellow, img = photo
        if "line" not in jar:
            sticker = find_sticker(img)
            for by in ("yellow", "light"):
                shade = tone(light, yellow, by)
                # Brightness is easier to mistake for something else, so it has to be clearer.
                found = find_jar(light, shade, 10 if by == "yellow" else 25)
                if not found:
                    continue
                columns = COLUMNS[found["first"]:found["last"] + 1]
                base = np.array(found["base"])
                if sticker:
                    edge = 0.3 * STICKER_MM * sticker[0]
                    beside = (columns + COL < sticker[1] - edge) | (columns > sticker[2] + edge)
                    columns, base = columns[beside], base[beside]
                    if len(columns) < 12:
                        continue
                line, clear = first_surface(strips(shade, columns), base)
                if clear >= 0.4:
                    break
            else:
                continue
            if sticker:
                jar["px_per_mm"] = round(sticker[0], 2)
            jar.update(photo=name, by=by, columns=columns.tolist(), base=base.tolist(), dark=round(still_there(light, columns, base), 1))
        else:
            columns, base = np.array(jar["columns"]), np.array(jar["base"])
            # Half as dark still counts, because the light changes from day to night.
            if still_there(light, columns, base) < 0.35 * jar["dark"]:
                continue
            now, last = taken(name), taken(jar["last"])
            minutes = (now - last).total_seconds() / 60 if now and last else 15
            line, clear = next_surface(strips(tone(light, yellow, jar["by"]), columns), base, jar["line"], minutes)
            if clear < 0.3:
                continue
        jar["line"], jar["last"] = line.tolist(), name
        heights[name] = round(float((base - line).mean()), 1)
    # The middle of up to five neighbors, because now and then one photo is a little off.
    smooth = {}
    for i, name in enumerate(names):
        if heights[name] is not None:
            smooth[name] = float(np.median([heights[n] for n in names[max(0, i - 2):i + 3] if heights[n] is not None]))
    start = began = None
    for name, h in smooth.items():
        if start is None or h <= start:
            start, began = h, name
        elif h - start >= SETTLED * start:
            break
    scale = jar.get("px_per_mm")
    part = out.with_suffix(".part")
    with part.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["photo", "height", "pct", "mm"])
        for name in names:
            up = None if name not in smooth else 0.0 if name <= began else smooth[name] - start
            w.writerow([name, "" if heights[name] is None else heights[name],
                        "" if up is None else round(100 * up / start, 1), "" if up is None or not scale else round(up / scale, 1)])
    os.replace(part, out)
    if jar:
        part = kept.with_suffix(".part")
        part.write_text(json.dumps(jar))
        os.replace(part, kept)


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
