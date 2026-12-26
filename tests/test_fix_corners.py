import json

import numpy as np
import pytest
from PIL import Image

import fix_corners
from geometry import Crop
from synthetic import FULL, H, W, even, lens, scene, slider, table_data


class FakeDetector:
    device = "fake"
    boxes = []
    calls = 0

    def __init__(self, gpu=True):
        pass

    def detect(self, image):
        FakeDetector.calls += 1
        return [(0.9, box) for box in FakeDetector.boxes]


@pytest.fixture(autouse=True)
def detector(monkeypatch):
    monkeypatch.setattr(fix_corners, "Detector", FakeDetector)
    FakeDetector.boxes, FakeDetector.calls = [], 0


def engine_pass(folder, rows, table):
    """rows: id -> (pixels, orientation, crop, amount, midpoint); returns result fields."""
    lines = []
    for photo_id, (pixels, orientation, crop, amount, midpoint) in rows.items():
        path = folder / f"Flügzeug ✈ {photo_id}.png"
        if pixels is not None:
            Image.fromarray(pixels).save(path)
        lines.append("\t".join(map(str, (
            photo_id, path, orientation, W, H, crop.left, crop.top, crop.right,
            crop.bottom, crop.angle, amount, midpoint))))
    job, result, source = (folder / n for n in ("job.tsv", "result.tsv", "table.json"))
    job.write_text("\n".join(lines) + "\n", encoding="utf-8")
    source.write_text(json.dumps(table), encoding="utf-8")
    fix_corners.main([str(job), str(result), "--table", str(source)])
    return {f[0]: f[1:] for f in (line.split("\t") for line in
                                  result.read_text(encoding="utf-8").splitlines())}


def run_photo(folder, start=(0, 50), table=None, crop=FULL, orientation="AB",
              scenes=None, **kwargs):
    """What FixCorners.lua does for one photo: (passes, action, sliders, reasons)."""
    table = table or table_data()
    sliders = start
    (folder / "state.json").unlink(missing_ok=True)
    for number in range(1, 5):
        arguments = scenes(number) if scenes else kwargs
        pixels, FakeDetector.boxes = scene(sliders=sliders, crop=crop,
                                           orientation=orientation, **arguments)
        action, amount, midpoint, reasons = engine_pass(
            folder, {"1": (pixels, orientation, crop, *sliders)}, table)["1"]
        if action == "restore":
            return number, action, start, reasons
        sliders = (int(amount), int(midpoint))
        if action == "done":
            return number, action, sliders, reasons
    raise AssertionError("did not finish")


def left_at_corner(sliders, falloff_amount, contrast=1.0, **shape):
    return contrast * (slider(1, falloff_amount, 50) - slider(1, *sliders, **shape))


def test_corrects_in_two_passes(tmp_path):
    passes, action, sliders, reasons = run_photo(tmp_path, falloff=lens(50))
    assert (passes, action, reasons) == (2, "done", "")
    assert abs(left_at_corner(sliders, 50)) < 0.05
    assert FakeDetector.calls == 1  # aircraft are looked for once per photo


@pytest.mark.parametrize("contrast", [1.6, 0.7])
def test_tone_curve_settles_within_three_measurements(tmp_path, contrast):
    passes, action, sliders, reasons = run_photo(tmp_path, falloff=lens(50),
                                                 contrast=contrast)
    assert action == "done" and passes <= 3 and reasons == ""
    assert abs(left_at_corner(sliders, 50, contrast)) < 0.07


@pytest.mark.parametrize("strength", [1.19, 1.61])
def test_slider_15_percent_off_the_table(tmp_path, strength):
    shape = {"strength": strength}
    passes, action, sliders, reasons = run_photo(tmp_path, falloff=lens(50), shape=shape)
    assert action == "done" and passes <= 3 and reasons == ""
    assert abs(left_at_corner(sliders, 50, **shape)) < 0.07


@pytest.mark.parametrize("orientation", ["AB", "BC"])
@pytest.mark.parametrize("glow", [0.35, 0.5, 0.8])
def test_a_glow_in_the_middle_of_the_sky_is_flagged(tmp_path, orientation, glow):
    result = run_photo(tmp_path, orientation=orientation,
                       falloff=lambda r: 0.4 * np.exp(-(r / glow) ** 2))
    assert result[1] == "restore" or "sky may be naturally uneven" in result[3]


def test_sky_darker_at_both_sides_is_flagged(tmp_path):
    x = (np.arange(W) + 0.5) / W - 0.5
    result = run_photo(tmp_path, falloff=lambda r: -1.6 * x ** 2)
    assert result[1] == "restore" or "sky may be naturally uneven" in result[3]


@pytest.mark.parametrize("orientation", ["AB", "BC"])
@pytest.mark.parametrize("falloff", [lens(30), lens(60, 25), lens(45, 80)])
def test_lens_darkening_is_not_mistaken_for_sky(tmp_path, orientation, falloff):
    result = run_photo(tmp_path, orientation=orientation, falloff=falloff, clouds=5)
    assert result[1] == "done" and "sky may be naturally uneven" not in result[3]


def test_already_even_is_left_alone(tmp_path):
    assert run_photo(tmp_path, falloff=even) == (1, "done", (0, 50), "")


def test_second_run_changes_almost_nothing(tmp_path):
    _, _, first, _ = run_photo(tmp_path, falloff=lens(60))
    passes, _, second, reasons = run_photo(tmp_path, start=first, falloff=lens(60))
    assert (passes, reasons) == (1, "") and second == first


def test_amount_already_set(tmp_path):
    _, action, sliders, reasons = run_photo(tmp_path, start=(20, 50), falloff=lens(60))
    assert (action, reasons) == ("done", "") and abs(left_at_corner(sliders, 60)) < 0.05


def test_corners_still_dark_at_amount_100(tmp_path):
    passes, action, sliders, reasons = run_photo(
        tmp_path, falloff=lambda r: -1.8 * r ** 3)
    assert (action, sliders[0], reasons) == ("done", 100, "corners still dark")
    assert passes <= 3


def test_no_sky_keeps_the_sliders(tmp_path):
    assert run_photo(tmp_path, start=(15, 40), sky=(0, 0, 0.1, 0.1)) == (
        1, "done", (15, 40), "not enough clear sky")


def test_sky_lost_on_the_second_pass_keeps_the_sliders(tmp_path):
    result = run_photo(tmp_path, scenes=lambda n: {"falloff": lambda r: 5 + 0 * r} if n > 1
                       else {"falloff": lens(50)})
    assert result == (2, "done", (0, 50), "not enough clear sky")


def test_restores_when_the_correction_does_not_help(tmp_path):
    """The sliders make it worse, e.g. because something else changed."""
    worse = run_photo(tmp_path, falloff=lens(50), shape={"strength": -1.4})
    assert worse[1:] == ("restore", (0, 50), "correction did not help")
    assert worse[0] <= 3


def test_never_ends_on_an_unmeasured_setting(tmp_path):
    seen = []

    def scenes(number):  # the photo keeps changing, so it never settles
        seen.append(number)
        return {"falloff": lens((40, 90, 20)[number - 1])}

    passes, action, sliders, reasons = run_photo(tmp_path, scenes=scenes)
    assert passes == 3 and seen == [1, 2, 3]
    state = json.loads((tmp_path / "state.json").read_text())
    measured = [(e["amount"], e["midpoint"]) for e in state["1"]["history"]]
    assert action == "restore" or sliders in measured


@pytest.mark.parametrize("kwargs,reason", [
    ({"orientation": ""}, "orientation unknown"),
    ({"crop": Crop(0, 0, 1, 0.5)}, "photo size does not match its crop settings"),
    ({"crop": Crop(0.1, 0, 1, 1), "table": table_data(crop_passed=False)},
     "slider effect on cropped photos unknown"),
])
def test_restore_reasons(tmp_path, kwargs, reason):
    pixels, _ = scene()
    orientation, crop = kwargs.get("orientation", "AB"), kwargs.get("crop", FULL)
    result = engine_pass(tmp_path, {"1": (pixels, orientation, crop, 0, 50)},
                         kwargs.get("table", table_data()))
    assert result["1"] == ["restore", "0", "50", reason]


def test_failed_crop_check_still_corrects_uncropped_photos(tmp_path):
    result = run_photo(tmp_path, table=table_data(crop_passed=False), falloff=lens(50))
    assert result[1] == "done" and result[2][0] > 30


def test_uneven_corners_are_flagged(tmp_path):
    y, x = np.mgrid[0:H, 0:W]

    def one_corner(r):
        return lens(40)(r) - 0.45 * np.exp(-(((W - x) / 250) ** 2 + (y / 200) ** 2))

    result = run_photo(tmp_path, falloff=one_corner)
    assert result[1] == "done" and "corners uneven" in result[3]


def test_bad_photo_in_a_batch_and_state_across_passes(tmp_path):
    table = table_data()
    pixels, _ = scene()
    rows = {"3": (pixels, "AB", FULL, 0, 50), "4": (None, "AB", FULL, 7, 30)}
    first = engine_pass(tmp_path, rows, table)
    assert first["3"][0] == "apply" and first["3"][3] == ""
    assert first["4"] == ["restore", "0", "50", "could not be analysed"]
    sliders = int(first["3"][1]), int(first["3"][2])
    pixels, _ = scene(sliders=sliders)
    second = engine_pass(tmp_path, {"3": (pixels, "AB", FULL, *sliders)}, table)
    assert second["3"][0] == "done"
    state = json.loads((tmp_path / "state.json").read_text())
    assert [e["amount"] for e in state["3"]["history"]] == [0, sliders[0]]
