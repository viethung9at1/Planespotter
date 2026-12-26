import json

import numpy as np
import pytest
from PIL import Image

import calibrate

W, H = 600, 400
FULL = (0, 0, 1, 1)
CROP = (0.35, 0.30, 1, 1)


def gain(radius, amount, midpoint):
    return amount / 100 * 1.4 * radius ** (2 + midpoint / 50)


def render(path, amount, midpoint, crop, frame_crop, effect):
    """A noisy grey export; `frame_crop` is the area the vignette is centred on."""
    left, top, right, bottom = crop
    width, height = round((right - left) * W), round((bottom - top) * H)
    x = left + (right - left) * (np.arange(width) + 0.5) / width
    y = top + (bottom - top) * (np.arange(height) + 0.5) / height
    l, t, r, b = frame_crop
    radius = np.hypot(((x - (l + r) / 2) * W)[None, :], ((y - (t + b) / 2) * H)[:, None])
    radius /= np.hypot((r - l) * W, (b - t) * H) / 2
    noise = np.random.default_rng(1).normal(89, 2, (height, width))
    linear = ((noise / 255 + 0.055) / 1.055) ** 2.4 * 2 ** (effect * gain(radius, amount, midpoint))
    value = 1.055 * linear ** (1 / 2.4) - 0.055
    Image.fromarray(np.rint(value * 255).clip(0, 255).astype(np.uint8)).save(path)


def run(tmp_path, effect=1, follows_crop=False):
    renders = [(0, 50, FULL), (0, 50, CROP), (100, 50, CROP)]
    renders += [(a, m, FULL) for a in (10, 25, 50, 75, 100) for m in (0, 25, 50, 75, 100)]
    lines = []
    for i, (amount, midpoint, crop) in enumerate(renders):
        path = tmp_path / f"grau ✈ {i}.png"
        render(path, amount, midpoint, crop, crop if follows_crop else FULL, effect)
        lines.append("\t".join(map(str, (path, amount, midpoint, *crop))))
    job, result, table = (tmp_path / n for n in ("job.tsv", "result.tsv", "table.json"))
    job.write_text("\n".join(lines) + "\n", encoding="utf-8")
    calibrate.main([str(job), str(result), str(table)])
    row = result.read_text(encoding="utf-8").rstrip("\n").split("\t")
    return row, json.loads(table.read_text()) if table.exists() else None


def test_recovers_the_curves_and_follows_the_frame(tmp_path):
    row, table = run(tmp_path)
    assert table["amounts"] == [0, 10, 25, 50, 75, 100]
    assert table["midpoints"] == [0, 25, 50, 75, 100]
    radius = np.array(table["radius"])
    for a, curves in zip(table["amounts"], table["gain"]):
        for m, curve in zip(table["midpoints"], curves):
            assert np.abs(np.array(curve) - gain(radius, a, m)).max() < 0.02, (a, m)
    assert row[:3] == ["ok", "+1.40", "pass"]
    assert table["crop_check"]["passed"]


def test_effect_that_follows_the_crop_fails_the_check(tmp_path):
    row, table = run(tmp_path, follows_crop=True)
    assert row[2] == "fail" and not table["crop_check"]["passed"]


def test_no_effect_is_an_error(tmp_path):
    row, table = run(tmp_path, effect=0)
    assert row == ["error", "Amount 100 had no measurable effect at the corner."]
    assert table is None


def test_clipping_is_an_error(tmp_path):
    row, table = run(tmp_path, effect=4)
    assert row[0] == "error" and "clipped" in row[1] and table is None
