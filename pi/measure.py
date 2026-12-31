"""Finds the top of the starter and counts bubbles in a photo, with no clicking.

The jar has to stay put. Its place is given once per run as fractions of the photo:
left, right, top (just under the lid's rim) and bottom (the inside floor of the jar).
Heights come back as a fraction of the jar, floor to rim.
"""
import cv2
import numpy as np

WIDTH = 820  # every photo is measured at this width, so results don't depend on photo size
STRIPS = 12


def load(path):
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Can't read {path}")
    h, w = img.shape[:2]
    return cv2.resize(img, (WIDTH, round(h * WIDTH / w)), interpolation=cv2.INTER_AREA)


def jar_view(img, jar):
    h, w = img.shape[:2]
    left, right, top, bottom = jar
    side = (right - left) * 0.12  # skip the curved edges of the glass
    return img[round(top * h):round(bottom * h), round((left + side) * w):round((right - side) * w)]


def split(far):
    """Best row to cut at: everything below looks like starter, everything above doesn't."""
    lo, hi = np.percentile(far, 10), np.percentile(far, 90)
    starter = np.median(far[round(len(far) * 0.9):])
    # Stay close to the starter's own color, so a thin smear above it doesn't count.
    score = np.cumsum(far - min(lo + (hi - lo) / 4, starter + 9))
    row = int(np.argmax(score))
    above, below = far[: row + 1], far[row + 1:]
    if not len(below):
        return row, 0.0
    return row, float(above.mean() - below.mean())


def surface(img, jar):
    """Returns (height, agreement): height is 0 to 1, agreement is how level the strips are."""
    view = cv2.GaussianBlur(jar_view(img, jar), (5, 5), 0)
    lab = cv2.cvtColor(view, cv2.COLOR_BGR2LAB).astype(np.float32)
    rows, cols = lab.shape[:2]
    floor = lab[round(rows * 0.86):round(rows * 0.95)]  # always starter
    tops = []
    for part, ref in zip(np.array_split(lab, STRIPS, axis=1), np.array_split(floor, STRIPS, axis=1)):
        middle = np.median(ref.reshape(-1, 3), axis=0)
        far = np.linalg.norm(part - middle, axis=2).mean(axis=1)
        row, contrast = split(far[: round(rows * 0.95)])
        if contrast > 6:
            tops.append(1 - row / rows)
    if len(tops) < STRIPS // 2:
        return None, 0.0
    height = float(np.median(tops))
    return height, float(np.mean(np.abs(np.array(tops) - height) < 0.03))


def bubbles(img, jar, height):
    """Dark, bubble-sized spots per tenth of the jar, so rising alone doesn't raise the count."""
    view = cv2.cvtColor(jar_view(img, jar), cv2.COLOR_BGR2GRAY)
    rows = view.shape[0]
    part = view[round(rows * (1 - height + 0.02)):round(rows * 0.95)]
    if part.shape[0] < 15:
        return None
    dark = cv2.adaptiveThreshold(cv2.GaussianBlur(part, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 11, 4)
    found, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    count = sum(4 < cv2.contourArea(c) < 120 for c in found)
    return count / (part.shape[0] / rows * 10)


def measure(path, jar):
    img = load(path)
    height, agree = surface(img, jar)
    return {"height": height, "agree": agree, "bubbles": None if height is None else bubbles(img, jar, height)}
