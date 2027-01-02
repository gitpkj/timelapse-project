"""Makes sticker.pdf, a page of small printed squares: python3 sticker.py

Stick one on the front of a jar and the photos can be measured in millimeters. It's optional: the
rise in percent works without it. Print at 100% ("Actual size"), check that a black square is 20 mm
wide, and stick it upright and flat, facing the camera, off to one side and above the starter.
Needs OpenCV and Pillow.
"""
import cv2
from PIL import Image, ImageDraw

from level import STICKER_MM

DPI = 600
mm = lambda n: round(n * DPI / 25.4)
page = Image.new("L", (round(8.5 * DPI), 11 * DPI), 255)
draw = ImageDraw.Draw(page)
marks = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
make = getattr(cv2.aruco, "generateImageMarker", None) or cv2.aruco.drawMarker
square = Image.fromarray(make(marks, 0, mm(STICKER_MM)))
EDGE = 5  # the white border is part of the sticker
size = STICKER_MM + 2 * EDGE
for row in range(7):
    for column in range(5):
        x, y = mm(28 + column * (size + 2)), mm(25 + row * (size + 2))
        draw.rectangle([x, y, x + mm(size), y + mm(size)], outline=170, width=3)
        page.paste(square, (x + mm(EDGE), y + mm(EDGE)))
page.save("sticker.pdf", resolution=DPI)
