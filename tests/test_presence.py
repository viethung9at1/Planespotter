import subprocess
import sys
from pathlib import Path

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


# Mode `all`: the detailed parts of the whole photo, without the detector.

SKY = (120, 160, 205)


def landscape(haze=0.0, sky_rows=0, size=(1500, 1000)):
    """Ground of patches, dark to light, with plain sky in the top `sky_rows`."""
    width, height = size
    rng = np.random.default_rng(1)
    tiles = rng.uniform(10, 230, (height // 20, width // 20))
    pixels = np.repeat(np.repeat(tiles, 20, axis=0), 20, axis=1)[..., None] * np.ones(3)
    pixels[:sky_rows] = SKY
    pixels = pixels * (1 - haze) + 180 * haze
    return np.clip(np.rint(pixels), 0, 255).astype(np.uint8)


def plain_sky(noise=0.0):
    pixels = np.full((1000, 1500, 3), SKY, np.float64)
    pixels += np.random.default_rng(1).normal(0, noise, (1000, 1500, 1))
    return np.clip(np.rint(pixels), 0, 255).astype(np.uint8)


@pytest.mark.parametrize("sky_rows", [0, 500])
def test_all_more_haze_gives_more_dehaze(sky_rows):
    dehaze = [presence.amounts(presence.measure_all(landscape(h, sky_rows)), LIMITS)[2]
              for h in (0.0, 0.1, 0.2, 0.5)]
    assert dehaze[0] == 0 and dehaze[-1] == 35
    assert dehaze == sorted(dehaze) and 0 < dehaze[1] < dehaze[2]


def test_all_plain_sky_does_not_count():
    with_sky = presence.measure_all(landscape(0.2, 500))
    without = presence.measure_all(landscape(0.2))
    assert presence.amounts(with_sky, LIMITS) == presence.amounts(without, LIMITS)


@pytest.mark.parametrize("noise", [0, 3, 8])
def test_all_grain_is_not_detail(noise):
    assert presence.measure_all(plain_sky(noise)) is None


@pytest.mark.parametrize("haze,length", [(0.0, 300), (0.1, 1000), (0.2, 1000), (0.5, 300)])
def test_all_scores_an_aircraft_like_the_box(haze, length):
    """In a 3000 px export, as Presence.lua makes it: the size is calibrated for that."""
    pixels, box = scene(haze=haze, scale=length / 1100, size=(3000, 2000))
    boxed = presence.amounts(presence.measure(pixels, box), LIMITS)
    whole = presence.amounts(presence.measure_all(pixels), LIMITS)
    assert np.abs(np.subtract(boxed, whole)).max() <= 2


def run_all(tmp_path, monkeypatch, rows):
    """rows: (image, mode); returns the result fields."""
    def refuse(gpu=True):
        raise AssertionError("the detector was made")

    monkeypatch.setattr(presence, "Detector", refuse)
    lines = []
    for number, (pixels, mode) in enumerate(rows, 1):
        path = tmp_path / f"Flügzeug ✈ {number}.png"
        Image.fromarray(pixels).save(path)
        lines.append(f"{number}\t{path}\t30\t25\t35\t{mode}\n")
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text("".join(lines), encoding="utf-8")
    presence.main([str(job), str(result)])
    return [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]


def test_all_main_needs_no_detector(tmp_path, monkeypatch, capsys):
    rows = run_all(tmp_path, monkeypatch, [(landscape(0.5), "all"), (plain_sky(), "all")])
    assert rows[0][:2] == ["1", "set"] and rows[0][4:] == ["35", ""]
    assert rows[1] == ["2", "set", "0", "0", "0", ""]
    log = capsys.readouterr().out
    assert "running on" not in log and "too little detail" in log


def test_unknown_mode(tmp_path, monkeypatch):
    rows = run_all(tmp_path, monkeypatch, [(plain_sky(), "sky")])
    assert rows == [["1", "keep", "0", "0", "0", "could not be analysed"]]


def test_all_does_not_load_onnxruntime(tmp_path):
    """A process of its own: this one has loaded it already."""
    Image.fromarray(landscape(size=(600, 400))).save(tmp_path / "land.png")
    job = tmp_path / "job.tsv"
    job.write_text(f"1\t{tmp_path / 'land.png'}\t30\t25\t35\tall\n", encoding="utf-8")
    code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import presence; "
            "presence.main(sys.argv[1:]); assert 'onnxruntime' not in sys.modules")
    engine = Path(presence.__file__).parent
    subprocess.run([sys.executable, "-B", "-c", code, str(engine), str(job),
                    str(tmp_path / "result.tsv")], check=True)
    assert (tmp_path / "result.tsv").read_text(encoding="utf-8").startswith("1\tset\t")


def clouds():
    """Soft, bright clouds: large changes of brightness, no edges and nothing dark."""
    low = np.random.default_rng(1).uniform(90, 240, (12, 18)).astype(np.float32)
    soft = np.asarray(Image.fromarray(low).resize((1500, 1000), Image.BICUBIC))
    pixels = soft[..., None] + np.random.default_rng(2).normal(0, 1.2, (1000, 1500, 1))
    return np.clip(np.rint(pixels), 0, 255).astype(np.uint8) * np.ones(3, np.uint8)


def test_all_soft_clouds_are_not_detail(tmp_path, monkeypatch):
    pixels = clouds()
    luma = (pixels @ presence.vignette.WEIGHTS).astype(np.float32)
    rows, cols = presence.vignette.blocks(pixels)[3:]
    varied = presence.block_std(luma, rows, cols) > presence.vignette.TEXTURE
    assert varied.sum() > 10 * presence.MIN_BLOCKS  # so only the crisp test leaves them out
    assert run_all(tmp_path, monkeypatch, [(pixels, "all")]) == [["1", "set", "0", "0", "0", ""]]


def test_all_a_hazy_landscape_still_gets_dehaze():
    assert presence.amounts(presence.measure_all(landscape(0.5, 500)), LIMITS)[2] == 35
