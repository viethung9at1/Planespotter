"""Synthetic skies with lens darkening and a stand-in for the Lightroom sliders."""
import numpy as np

import vignette
from geometry import Crop
from test_geometry import render, visual_size

W, H = 900, 600
FULL = Crop(0, 0, 1, 1, 0)
NODES = np.linspace(0, 1, 41)


def slider(radius, amount, midpoint, strength=1.4, power=2.0):
    return amount / 100 * strength * radius ** (power + midpoint / 50)


def table_data(crop_passed=True, **shape):
    amounts, midpoints = [0, 10, 25, 50, 75, 100], [0, 25, 50, 75, 100]
    return {"version": 1, "radius": NODES.tolist(), "amounts": amounts,
            "midpoints": midpoints,
            "gain": [[slider(NODES, a, m, **shape).tolist() for m in midpoints]
                     for a in amounts],
            "crop_check": {"passed": crop_passed}}


TABLE = vignette.Table(table_data())


def lens(amount, midpoint=50):
    """Darkening that these slider values remove exactly."""
    return lambda r: -slider(r, amount, midpoint)


def even(r):
    return 0 * r


def scene(falloff=lens(50), sliders=(0, 50), crop=FULL, orientation="AB",
          gradient=0.3, slope=0.0, clouds=0, aircraft=False, contrast=1.0,
          shape=None, sky=None, seed=1, busy=False):
    """An export (height, width, 3) and the aircraft boxes in it.

    The darkening and the sliders act on the stored, uncropped frame. The sky is
    drawn in the displayed frame: `gradient` EV from top to bottom and `slope`
    EV from left to right. `aircraft` may also be its own stored rectangle, as
    (x0, y0, x1, y1) fractions. `busy` leaves no sky at all: textured ground, darkened
    by the lens and the sliders like anything else.
    """
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:H, 0:W] + 0.5
    radius = np.hypot(x - W / 2, y - H / 2) / np.hypot(W / 2, H / 2)
    # displayed position of every stored pixel, for this orientation
    m = np.array(vignette.ORIENTATIONS[orientation], float)
    u, v = np.tensordot(m, np.stack((x / W - 0.5, y / H - 0.5)), axes=1)
    ev = gradient * v + slope * u
    for _ in range(clouds):
        cu, cv = rng.uniform(-0.4, 0.4, 2)
        ev += 0.7 * np.exp(-(((u - cu) / 0.08) ** 2 + ((v - cv) / 0.05) ** 2))
    ev += falloff(radius) + slider(radius, *sliders, **(shape or {}))
    linear = np.array((0.17, 0.27, 0.45)) * 2 ** ev[..., None]
    if sky is not None:  # keep the sky only inside this stored rectangle
        ground = rng.uniform(0.02, 0.4, (H, W))
        x0, y0, x1, y1 = sky
        inside = (x >= x0 * W) & (x < x1 * W) & (y >= y0 * H) & (y < y1 * H)
        linear = np.where(inside[..., None], linear, ground[..., None])
    if busy:
        dark = falloff(radius) + slider(radius, *sliders, **(shape or {}))
        ground = rng.uniform(0.02, 0.4, (H, W)) * 2 ** dark
        linear = np.repeat(ground[..., None], 3, axis=2)
    linear = 0.18 * (np.maximum(linear, 1e-6) / 0.18) ** contrast
    if aircraft:
        left, top, right, bottom = (0.3, 0.45, 0.7, 0.55) if aircraft is True else aircraft
        body = (slice(int(top * H), int(bottom * H)), slice(int(left * W), int(right * W)))
        linear[body] = 0.3
    value = np.where(linear <= 0.0031308, 12.92 * linear,
                     1.055 * linear ** (1 / 2.4) - 0.055)
    stored = np.clip(np.rint(value * 255 + rng.normal(0, 1.2, value.shape)), 0, 255)
    export = np.stack([render(stored[..., i].astype(np.uint8), orientation, crop)
                       for i in range(3)], axis=-1)
    boxes = []
    if aircraft:
        marker = np.zeros((H, W), np.uint8)
        marker[body] = 255
        ys, xs = np.nonzero(render(marker, orientation, crop) > 127)
        boxes.append(tuple(int(v) for v in (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)))
    return export, boxes


def analyse(amount=0, midpoint=50, tone=1.0, table=TABLE, crop=FULL, orientation="AB",
            **kwargs):
    """Fit one synthetic export; returns (sample, reading)."""
    pixels, boxes = scene(sliders=(amount, midpoint), crop=crop, orientation=orientation,
                          **kwargs)
    sample = vignette.prepare(pixels, boxes, visual_size(orientation, W, H),
                              orientation, crop)
    return sample, vignette.fit(sample, table, amount, midpoint, tone)
