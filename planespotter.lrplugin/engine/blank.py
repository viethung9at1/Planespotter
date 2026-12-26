"""Find the empty white corners that straightening leaves in an exported photo."""
import math

import numpy as np

WHITE = 250       # empty areas are pure white; JPEG may change that a little
MAX_SLOPE = math.tan(math.radians(12))
MIN_PART = 0.03   # a white wedge runs along at least this part of a side
STRAIGHT = 6.0    # px its edge may differ from a line: JPEG noise, not white sky
INSET = 3.0       # px to stay clear of the empty area and of the photo's border


def _wedges(white):
    """(a, b) of lines y = a + b * x with only white above them."""
    height, width = white.shape
    depth = np.where(white.all(axis=0), height, (~white).argmax(axis=0))
    found = []
    for step in (1, -1):  # from the left end, then from the right end
        run = depth[::step]
        filled = run > 0
        length = width if filled.all() else int((~filled).argmax())
        if length < max(20, MIN_PART * width):
            continue
        x = np.arange(length) if step == 1 else width - 1 - np.arange(length)
        b, a = np.polyfit(x, run[:length], 1)
        off = run[:length] - (a + b * x)
        straight = np.percentile(np.abs(off), 95) <= STRAIGHT
        a += np.percentile(off, 98)  # noise only makes the white look shorter
        if straight and abs(b) <= MAX_SLOPE:
            found.append((float(a), float(b)))
        if length == width:
            break  # the same line from both ends
    return found


def visible_area(image):
    """(limits, degrees): limits (nx, ny, c) keep nx * x + ny * y <= c inside the
    photo, in image px; degrees is about how far it was turned."""
    white = np.asarray(image.convert("RGB")).min(axis=2) >= WHITE
    h, w = white.shape
    limits = [(-1, 0, -INSET), (1, 0, w - INSET), (0, -1, -INSET), (0, 1, h - INSET)]
    slopes = [0.0]
    for a, b in _wedges(white):                  # top: y >= a + b x
        limits.append((b, -1, -a - INSET))
        slopes.append(b)
    for a, b in _wedges(white[::-1]):            # bottom: h - y >= a + b x
        limits.append((b, 1, h - a - INSET))
        slopes.append(b)
    for a, b in _wedges(white.T):                # left: x >= a + b y
        limits.append((-1, b, -a - INSET))
        slopes.append(b)
    for a, b in _wedges(white[:, ::-1].T):       # right: w - x >= a + b y
        limits.append((1, b, w - a - INSET))
        slopes.append(b)
    return limits, max(math.degrees(math.atan(abs(b))) for b in slopes)
