import io

import numpy as np
import pytest
from PIL import Image, ImageFilter

import main
from blank import visible_area
from geometry import ASPECT

W, H = 3000, 2000


def scene(degrees, box, sky=(150, 180, 215)):
    """A photo as Lightroom exports it after turning: same size, white corners."""
    noise = np.random.default_rng(1).normal(0, 6, (H, W, 1))
    pixels = np.clip(np.array(sky) + noise, 0, 255).astype(np.uint8)
    image = Image.fromarray(pixels).rotate(-degrees, Image.BICUBIC, fillcolor="white")
    image.paste((40, 60, 120), box)
    data = io.BytesIO()
    image.save(data, "JPEG", quality=85)
    return Image.open(data).convert("RGB")


def plan(tmp_path, monkeypatch, image, box, straightened="1", margin="0.3",
         middle=None):
    class Fake:
        def detect(self, _):
            return [(0.9, box)]

        def outline(self, _, box):
            y = (box[1] + box[3]) // 2 if middle is None else middle
            return np.ones((20, 200), bool), (box[0], y - 10, box[2], y + 10)
    path = tmp_path / "a.png"
    image.save(path)
    return main.process(Fake(), Fake(), [str(path), "AB", "6000", "4000", "0", "0", "1",
                                         "1", "0", margin, margin, "0.1", "0.1",
                                         straightened])


def cropped(image, crop):
    return image.crop((round(crop.left * W), round(crop.top * H),
                       round(crop.right * W), round(crop.bottom * H)))


@pytest.mark.parametrize("degrees", [-5, -2, -0.5, 0.2, 1, 2.5, 5])
@pytest.mark.parametrize("box", [(300, 900, 2700, 1300), (150, 150, 1500, 500)])
def test_crop_has_no_empty_corners(tmp_path, monkeypatch, degrees, box):
    image = scene(degrees, box)
    result = plan(tmp_path, monkeypatch, image, box)
    c = result.crop
    assert c is not None, result.reasons
    inside = cropped(image, c)
    assert inside.width / inside.height == pytest.approx(ASPECT, rel=0.005)
    assert (np.asarray(inside).min(axis=2) >= 245).sum() == 0
    assert c.left * W <= box[0] and c.right * W >= box[2]
    assert c.top * H <= box[1] and c.bottom * H >= box[3]
    assert ("turned more than 3 degrees" in result.reasons) == (abs(degrees) > 3)


@pytest.mark.parametrize("degrees", [-4, -1, 1, 4])
def test_turn_is_measured(degrees):
    assert visible_area(scene(degrees, (900, 900, 2000, 1300)))[1] == pytest.approx(
        abs(degrees), abs=0.1)


def test_white_sky_is_not_taken_for_empty():
    image = scene(0, (900, 900, 2000, 1300))
    ragged = Image.new("L", (W, H), 0)
    ragged.paste(255, (0, 0, W, 500))
    ragged.paste(0, (700, 200, 1500, 600))
    ragged = ragged.filter(ImageFilter.GaussianBlur(40)).point(lambda v: 255 if v > 90 else 0)
    image.paste((255, 255, 255), mask=ragged)
    limits, degrees = visible_area(image)
    assert len(limits) == 4 and degrees == 0


def test_not_straightened_uses_the_whole_photo(tmp_path, monkeypatch):
    box = (100, 900, 2900, 1300)
    result = plan(tmp_path, monkeypatch, scene(0, box), box, straightened="0")
    assert (result.crop.left, result.crop.right) == pytest.approx((0, 1))


@pytest.mark.parametrize("degrees", [-5, -0.5, 0.2, 2.5, 5])
@pytest.mark.parametrize("box,middle", [((900, 700, 2100, 1100), 1000),
                                        ((900, 300, 1900, 650), 550),
                                        ((1200, 1400, 2200, 1750), 1600)])
def test_no_empty_corners_around_the_fuselage(tmp_path, monkeypatch, degrees, box, middle):
    image = scene(degrees, box)
    result = plan(tmp_path, monkeypatch, image, box, middle=middle)
    c = result.crop
    assert c is not None, result.reasons
    assert (np.asarray(cropped(image, c)).min(axis=2) >= 245).sum() == 0
    assert c.left * W <= box[0] + 0.02 and c.right * W >= box[2] - 0.02
    assert c.top * H <= box[1] + 0.02 and c.bottom * H >= box[3] - 0.02
    assert "fuselage not centered vertically" not in result.reasons
    assert (c.top + c.bottom) / 2 * H == pytest.approx(middle, abs=0.1)
