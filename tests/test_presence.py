import numpy as np
import pytest
from PIL import Image

import presence

LIMITS = (30, 25, 35)


class FakeDetector:
    """Finds the aircraft by the image width; other photos have none."""
    device = "fake"
    boxes = {}
    score = 0.9

    def __init__(self, gpu=True):
        pass

    def detect(self, image):
        box = self.boxes.get(image.width)
        return [(self.score, box)] if box else []


def scene(haze=0.0, noise=0.0, scale=1.0, sky=(120, 160, 205), size=(1500, 1000)):
    """A white aircraft with dark windows and tyres on a sky; returns (pixels, box)."""
    width, height = size
    pixels = np.empty((height, width, 3), np.float64)
    pixels[:] = sky
    x0, y0 = 150, 300
    w, h = int(1100 * scale), int(300 * scale)
    pixels[y0 + h // 4:y0 + 3 * h // 4, x0:x0 + w] = 232             # fuselage
    pixels[y0:y0 + h // 4, x0 + 8 * w // 10:x0 + 9 * w // 10] = 210  # fin
    for i in range(1, 16):                                           # windows
        left = x0 + i * w // 18
        pixels[y0 + 3 * h // 8:y0 + h // 2, left:left + w // 36] = 15
    for i in (3, 9, 10):                                             # tyres
        left = x0 + i * w // 13
        pixels[y0 + 3 * h // 4:y0 + h, left:left + w // 20] = 12
    pixels = pixels * (1 - haze) + 180 * haze
    pixels += np.random.default_rng(1).normal(0, noise, (height, width, 1))
    return np.clip(np.rint(pixels), 0, 255).astype(np.uint8), (x0, y0, x0 + w, y0 + h)


def chosen(limits=LIMITS, **kwargs):
    return presence.amounts(presence.measure(*scene(**kwargs)), limits)


def test_more_haze_gives_more_dehaze():
    dehaze = [chosen(haze=h)[2] for h in (0.0, 0.1, 0.2, 0.5)]
    assert dehaze[0] == 0 and dehaze[-1] == 35
    assert dehaze == sorted(dehaze) and 0 < dehaze[1] < dehaze[2]


@pytest.mark.parametrize("sky", [(150, 150, 150), (200, 200, 200), (255, 255, 255)])
def test_a_plain_grey_or_white_sky_is_not_haze(sky):
    assert chosen(sky=sky)[2] == 0


def test_a_clear_aircraft_with_few_dark_parts_is_not_hazy():
    pixels, (x0, y0, x1, y1) = scene()
    pixels[y0 + 225:y1, x0:x1] = (120, 160, 205)      # wheels up
    pixels[y0 + 112:y0 + 150, x0 + 215:x1] = 232      # three windows left, 1% of the box
    assert presence.amounts(presence.measure(pixels, (x0, y0, x1, y1)), LIMITS)[2] == 0


def test_noise_gives_less_texture_and_clarity():
    results = [chosen(noise=n) for n in (0, 3, 8)]
    textures, clarities = [r[0] for r in results], [r[1] for r in results]
    assert textures[0] == 30 and textures[0] > textures[1] > textures[2] == 0
    assert clarities[0] > clarities[1] > clarities[2]


def test_grainy_sky_is_still_measured():
    assert presence.measure(*scene(noise=8)).noise > 5


def test_small_aircraft_gets_less_texture():
    large, medium, small = (chosen(scale=s)[0] for s in (1.0, 0.5, 0.2))
    assert large > medium > small == 0


def test_no_smooth_area_counts_as_half_noisy():
    pixels, box = scene()
    for measured in (presence.measure(pixels, (0, 0, 1500, 1000)),
                     presence.measure(*scene(sky=(255, 255, 255)))):
        assert measured.noise is None
    assert presence.amounts(presence.measure(*scene(sky=(255, 255, 255))), LIMITS)[0] == 15


def test_box_is_clipped_to_the_image():
    pixels, _ = scene()
    assert presence.measure(pixels, (-50.5, -10, 2000, 1200)).length == 1500
    with pytest.raises(ValueError):
        presence.measure(pixels, (1600, 0, 1700, 100))


def test_formulas_and_rounding():
    measured = presence.Measurement(veil=52.5, contrast=145, noise=3.25, length=650)
    # every ramp is half way: 0.25, 0.65 * 0.75 * 0.75 and 0.5 of the limits
    assert presence.amounts(measured, (30, 25, 35)) == (8, 9, 18)


def test_clarity_is_not_held_back_when_dehaze_is_off():
    measured = presence.Measurement(veil=80, contrast=90, noise=0, length=1000)
    assert presence.amounts(measured, (30, 20, 35)) == (30, 10, 35)
    assert presence.amounts(measured, (30, 20, 0)) == (30, 20, 0)


@pytest.mark.parametrize("limits", [(0, 0, 0), (100, 100, 100), (7, 0, 3)])
def test_limits_are_respected(limits):
    for kwargs in ({}, {"haze": 0.5}, {"noise": 8}):
        assert all(0 <= v <= limit for v, limit in zip(chosen(limits, **kwargs), limits))


def run(tmp_path, monkeypatch, score=0.9):
    good, empty = tmp_path / "Flügzeug ✈.png", tmp_path / "sky.png"
    pixels, box = scene(haze=0.5)
    Image.fromarray(pixels).save(good)
    Image.new("RGB", (900, 600), (120, 160, 205)).save(empty)
    monkeypatch.setattr(presence, "Detector", FakeDetector)
    monkeypatch.setattr(FakeDetector, "boxes", {1500: box})
    monkeypatch.setattr(FakeDetector, "score", score)
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text("".join(f"{i}\t{path}\t30\t25\t35\n" for i, path in
                           ((1, good), (2, tmp_path / "missing.jpg"), (3, empty))),
                   encoding="utf-8")
    presence.main([str(job), str(result)])
    assert not (tmp_path / "result.tsv.part").exists()
    return [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]


def test_main_good_missing_and_no_aircraft(tmp_path, monkeypatch, capsys):
    rows = run(tmp_path, monkeypatch)
    assert rows[0][:2] == ["1", "set"] and rows[0][4:] == ["35", ""]
    assert rows[1] == ["2", "keep", "0", "0", "0", "could not be analysed"]
    assert rows[2] == ["3", "keep", "0", "0", "0", "no sure aircraft found"]
    log = capsys.readouterr().out
    assert "running on fake" in log and "veil" in log and "Dehaze 35" in log


def test_low_confidence_leaves_the_photo_alone(tmp_path, monkeypatch):
    rows = run(tmp_path, monkeypatch, score=0.5)
    assert rows[0] == ["1", "keep", "0", "0", "0", "no sure aircraft found"]
