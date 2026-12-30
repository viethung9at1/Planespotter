import numpy as np
import pytest
from PIL import Image

import main


class FakeDetector:
    device = "fake"
    found = []

    def __init__(self, gpu=True):
        pass

    def detect(self, image):
        return self.found


class FakeOutliner:
    """Sees the fuselage `low` px below the box centre; nothing if `low` is None."""
    device = "fake"
    low = 0

    def __init__(self, gpu=True):
        pass

    def outline(self, image, box):
        if self.low is None:
            return None
        y = (box[1] + box[3]) // 2 + self.low
        return np.ones((20, 200), bool), (box[0], y - 10, box[2], y + 10)


@pytest.fixture(autouse=True)
def outliner(monkeypatch):
    monkeypatch.setattr(main, "Outliner", FakeOutliner)
    monkeypatch.setattr(FakeOutliner, "low", 0)


def run(tmp_path, found):
    photo = tmp_path / "Flügzeug ✈.jpg"
    Image.new("RGB", (3000, 2000)).save(photo)
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text(f"7\t{photo}\tAB\t6000\t4000\t0\t0\t1\t1\t0\n"
                   f"8\t{tmp_path / 'missing.jpg'}\tAB\t6000\t4000\t0\t0\t1\t1\t0\n",
                   encoding="utf-8")
    FakeDetector.found = found
    main.Detector = FakeDetector
    main.main([str(job), str(result)])
    return [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]


def test_crop_flags_and_bad_photo(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "Detector", main.Detector)
    rows = run(tmp_path, [(0.4, (1000, 800, 2000, 1200)), (0.4, (100, 100, 700, 300))])
    assert rows[0][:2] == ["7", "crop"] and len(rows[0]) == 8
    assert rows[0][7] == "low confidence; several aircraft"
    assert rows[1] == ["8", "keep", "", "", "", "", "", "could not be analysed"]


def test_no_aircraft(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "Detector", main.Detector)
    assert run(tmp_path, [])[0][7] == "no aircraft found"


def run_options(tmp_path, monkeypatch, found, *options):
    """One result row per set of optional job columns."""
    photo = tmp_path / "a.jpg"
    Image.new("RGB", (3000, 2000)).save(photo)
    monkeypatch.setattr(main, "Detector", FakeDetector)
    FakeDetector.found = found
    row = f"{photo}\tAB\t6000\t4000\t0\t0\t1\t1\t0"
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text("".join(f"{i}\t{row}{extra}\n" for i, extra in enumerate(options)),
                   encoding="utf-8")
    main.main([str(job), str(result)])
    return [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]


def size(row):
    """Width and height of the crop in the 3000 x 2000 export."""
    return (float(row[4]) - float(row[2])) * 3000, (float(row[5]) - float(row[3])) * 2000


def test_space_columns(tmp_path, monkeypatch):
    rows = run_options(tmp_path, monkeypatch, [(0.9, (1000, 900, 2000, 1050))],
                       "", "\t0.5000000000\t0.5000000000", "\t0.8\t0.2\t0.1\t0.1")
    assert [round(size(r)[0]) for r in rows] == [1600, 2000, 2000]  # 30% if not given
    assert round(float(rows[2][2]) * 3000) == 200  # 80% on the left


def test_ratio_column(tmp_path, monkeypatch):
    rows = run_options(tmp_path, monkeypatch, [(0.9, (1000, 900, 2000, 1050))],
                       "", "\t0.3\t0.3\t0.1\t0.1\t0\tflag\t3:2",
                       "\t0.3\t0.3\t0.1\t0.1\t0\tflag\t1.85:1",
                       "\t0.3\t0.3\t0.1\t0.1\t0\tflag\t1:5")
    for row, aspect in zip(rows[:3], (16 / 9, 3 / 2, 1.85)):
        assert size(row)[0] / size(row)[1] == pytest.approx(aspect, rel=1e-4)
    assert rows[3][1] == "keep" and rows[3][7] == "aircraft cannot fit whole in 1:5"


@pytest.mark.parametrize("several,action,reasons", [
    ("", "crop", "several aircraft"),  # without the column
    ("flag", "crop", "several aircraft"),
    ("ignore", "crop", ""),
    ("skip", "keep", "several aircraft"),
])
def test_several_aircraft(tmp_path, monkeypatch, several, action, reasons):
    extra = "\t0.3\t0.3\t0.1\t0.1\t0\t" + several if several else ""
    main_one, other = (0.9, (1000, 900, 2000, 1200)), (0.9, (100, 100, 700, 300))
    row = run_options(tmp_path, monkeypatch, [main_one, other], extra)[0]
    assert (row[1], row[7]) == (action, reasons)
    small = (0.9, (100, 100, 400, 200))  # under half as long: not another aircraft
    row = run_options(tmp_path, monkeypatch, [main_one, small], extra)[0]
    assert row[1] == "crop" and "several aircraft" not in row[7]


@pytest.mark.parametrize("low,middle,reasons", [
    (60, 1060, []),                        # centred on the fuselage
    (None, 1000, ["fuselage not found"]),  # centred on the box
])
def test_fuselage_height(tmp_path, monkeypatch, low, middle, reasons):
    monkeypatch.setattr(main, "Detector", main.Detector)
    monkeypatch.setattr(FakeOutliner, "low", low)
    row = run(tmp_path, [(0.9, (700, 800, 2300, 1200))])[0]
    assert (float(row[3]) + float(row[5])) / 2 * 2000 == pytest.approx(middle, abs=0.1)
    assert row[7] == "; ".join(reasons)
