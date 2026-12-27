"""fuselage.py on drawn silhouettes whose fuselage centre is known."""
import numpy as np
import pytest
from PIL import Image, ImageDraw

from fuselage import Outliner, middle

CENTRE = 150  # row of the fuselage's centre in every drawing


def side_view(pitch=0, t_tail=False, gear=True):
    """Nose left. Fuselage 300 x 36 around (200, CENTRE), pitched nose up."""
    image = Image.new("L", (400, 300))
    d = ImageDraw.Draw(image)
    c, s = np.cos(np.radians(pitch)), np.sin(np.radians(pitch))

    def at(x, y):  # fuselage coordinates, from its centre
        return (200 + x * c - y * s, CENTRE + x * s + y * c)

    d.line([at(-132, 0), at(132, 0)], fill=255, width=36)
    for end in (-132, 132):
        x, y = at(end, 0)
        d.ellipse((x - 18, y - 18, x + 18, y + 18), fill=255)
    d.polygon([at(105, -10), at(140, -95), at(155, -95), at(135, -10)], fill=255)  # fin
    if t_tail:
        d.polygon([at(115, -90), at(175, -100), at(178, -93), at(118, -83)], fill=255)
    d.polygon([at(-20, 5), at(50, 62), at(68, 62), at(30, 5)], fill=255)          # wing
    d.ellipse([*np.subtract(at(-5, 30), 11), *np.add(at(-5, 30), 11)], fill=255)  # engine
    if gear:
        for x, y in ((-100, 50), (10, 62)):
            d.line([at(x, 10), at(x, y)], fill=255, width=4)
            wheel = at(x, y)
            d.ellipse([*np.subtract(wheel, 8), *np.add(wheel, 8)], fill=255)
    return np.asarray(image) > 0


def head_on():
    image = Image.new("L", (400, 300))
    d = ImageDraw.Draw(image)
    d.ellipse((170, CENTRE - 30, 230, CENTRE + 30), fill=255)                 # fuselage
    d.line([(20, CENTRE + 5), (380, CENTRE + 5)], fill=255, width=8)          # wings
    d.line([(200, CENTRE - 100), (200, CENTRE)], fill=255, width=6)           # fin
    for x in (110, 290):
        d.ellipse((x - 17, CENTRE + 5, x + 17, CENTRE + 39), fill=255)        # engines
    for x in (185, 215):
        d.line([(x, CENTRE), (x, CENTRE + 70)], fill=255, width=5)            # gear
        d.ellipse((x - 7, CENTRE + 63, x + 7, CENTRE + 77), fill=255)
    return np.asarray(image) > 0


@pytest.mark.parametrize("mask", [
    side_view(), side_view(gear=False), side_view(t_tail=True), side_view(pitch=8),
    side_view(pitch=-8), head_on(), side_view()[:, ::-1], side_view(pitch=8)[:, ::-1],
], ids=["side", "gear up", "t-tail", "nose down", "nose up", "head-on",
        "mirrored", "mirrored pitched"])
def test_centre_of_the_fuselage(mask):
    assert middle(mask) == pytest.approx(CENTRE, abs=3)


def test_the_whole_outline_would_not_do():
    ys = np.nonzero(side_view(t_tail=True, gear=False))[0]
    assert abs((ys.min() + ys.max()) / 2 - CENTRE) > 15


def test_rows_are_counted_from_the_top_edge():
    mask = np.zeros((100, 200), bool)
    mask[40:60, 20:180] = True
    assert middle(mask) == pytest.approx(50)


def test_empty_mask():
    assert middle(np.zeros((50, 80), bool)) is None


def outliner(found):
    """An Outliner whose model sees these (box in region fractions, rows, columns)."""
    model = Outliner.__new__(Outliner)

    def run(image, region):
        logits = np.full((1, len(found), 91), -10.0, np.float32)
        logits[0, :, 5] = 3
        boxes = np.zeros((1, len(found), 4), np.float32)
        masks = np.full((1, len(found), 96, 96), -5.0, np.float32)
        for i, ((x0, y0, x1, y1), rows, columns) in enumerate(found):
            boxes[0, i] = ((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0)
            masks[0, i, rows, columns] = 5
        return logits, boxes, masks

    model.run = run
    return model


def test_outline_of_the_detected_aircraft_only():
    # the box fills the middle of the region looked at, which is 1.2 x its long side
    box = (400, 450, 600, 550)
    near = ((1 / 12, 7 / 24, 11 / 12, 17 / 24), slice(30, 66), slice(10, 96))
    other = ((0, 0, 0.3, 0.2), slice(0, 19), slice(0, 28))
    mask, region = outliner([other, near]).outline(Image.new("RGB", (1000, 1000)), box)
    assert region == (380, 380, 621, 621)
    ys, xs = np.nonzero(mask)
    scale = (region[2] - region[0]) / mask.shape[1]
    # the outline runs on to the right edge of the region; that part is cut away
    assert region[0] + xs.max() * scale <= box[2] + 0.03 * 200 + 2
    assert region[1] + ys.mean() * scale == pytest.approx(500, abs=5)


def test_no_matching_outline():
    other = ((0, 0, 0.3, 0.2), slice(0, 19), slice(0, 28))
    image = Image.new("RGB", (1000, 1000))
    assert outliner([other]).outline(image, (400, 450, 600, 550)) is None
