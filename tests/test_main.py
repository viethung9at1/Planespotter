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


def test_margin_column(tmp_path, monkeypatch):
    photo = tmp_path / "a.jpg"
    Image.new("RGB", (3000, 2000)).save(photo)
    monkeypatch.setattr(main, "Detector", FakeDetector)
    FakeDetector.found = [(0.9, (1000, 900, 2000, 1050))]
    row = f"{photo}\tAB\t6000\t4000\t0\t0\t1\t1\t0"
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text(f"1\t{row}\n2\t{row}\t0.5000000000\n", encoding="utf-8")
    main.main([str(job), str(result)])
    rows = [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]
    widths = [(float(r[4]) - float(r[2])) * 3000 for r in rows]
    assert [round(w) for w in widths] == [1600, 2000]  # default 30%, then 50%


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
