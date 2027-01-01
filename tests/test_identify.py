"""identify.py from job file to result file, with fake models."""
import numpy as np
import pytest
from PIL import Image

import identify
import registry
from test_registry import AIRBUSES, FakeOnline, make_database

REAL_REGISTRY = registry.Registry  # the fixture below puts a small database in its place


class FakeDetector:
    """Finds the aircraft by the image width; other photos have none."""
    device = "fake"
    loaded = 0
    score = 0.9

    def __init__(self, gpu=True):
        FakeDetector.loaded += 1

    others = []  # boxes of further aircraft, smaller than the first

    def detect(self, image):
        if image.width != 1000:
            return []
        boxes = [(100.0, 100.0, 900.0, 550.0)] + self.others
        return [(self.score, box) for box in boxes]

    def tighten(self, image, box):
        return box


class FakeOutliner:
    device = "fake"
    outlined = True

    def __init__(self, gpu=True):
        pass

    missing = ()  # left edges of the aircraft that have no outline

    def outline(self, image, box):
        if not self.outlined or box[0] in self.missing:
            return None
        return np.ones((10, 30), bool), (int(box[0]), 200, int(box[2]), 300)


class FakeReader:
    readings = [("VN-A888", 0.99)]
    others = {}  # left edge of a further aircraft: its texts
    seen = []

    def read(self, image, mask, region):
        self.seen.append(region)
        if region[0] == 100:
            return self.readings
        texts = self.others[region[0]]
        if isinstance(texts, Exception):
            raise texts
        return texts


@pytest.fixture(autouse=True)
def fakes(tmp_path, monkeypatch):
    database = str(make_database(tmp_path))
    real = registry.Registry
    monkeypatch.setattr(identify.registry, "Registry", lambda: real(database))
    monkeypatch.setattr(identify, "Detector", FakeDetector)
    monkeypatch.setattr(identify, "Outliner", FakeOutliner)
    monkeypatch.setattr(identify, "Reader", FakeReader)
    monkeypatch.setattr(FakeDetector, "loaded", 0)
    monkeypatch.setattr(FakeOutliner, "outlined", True)
    monkeypatch.setattr(FakeReader, "seen", [])
    monkeypatch.setattr(FakeReader, "others", {})
    monkeypatch.setattr(FakeDetector, "others", [])
    monkeypatch.setattr(FakeOutliner, "missing", ())
    online = FakeOnline()
    online.close = lambda: None
    monkeypatch.setattr(identify, "Online", lambda: online)
    return online


def run(tmp_path, *rows):
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), encoding="utf-8")
    identify.main([str(job), str(result)])
    assert not (tmp_path / "result.tsv.part").exists()
    return [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]


def photo(tmp_path, name, width=1000):
    path = tmp_path / name
    Image.new("RGB", (width, 600)).save(path)
    return path


def test_found_bad_photo_and_no_aircraft(tmp_path, capsys):
    rows = run(tmp_path, (1, photo(tmp_path, "Flügzeug ✈.jpg"), "", 0),
               (2, tmp_path / "missing.jpg", "", 0),
               (3, photo(tmp_path, "sky.jpg", 800), "", 0))
    assert rows == [
        ["1", "found", "VN-A888", "A359", "Airbus A350-900", "", "1"],
        ["2", "review", "", "", "", "could not be analysed", "0"],
        ["3", "none", "", "", "", "no aircraft found", "0"],
    ]
    assert FakeReader.seen == [(100, 200, 900, 300)]
    assert "'VN-A888' 0.99" in capsys.readouterr().out


def test_a_low_confidence_detection_is_still_an_aircraft(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeDetector, "score", 0.31)
    assert run(tmp_path, (1, photo(tmp_path, "a.jpg"), "", 0))[0][1] == "found"


def test_the_box_is_used_without_an_outline(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeOutliner, "outlined", False)
    run(tmp_path, (1, photo(tmp_path, "a.jpg"), "", 0))
    assert FakeReader.seen == [(100, 100, 901, 551)]


def test_known_registrations_need_no_models(tmp_path, fakes):
    rows = run(tmp_path, (1, "", "b16740", 0), (2, "", "XX-YYY", 1))
    assert rows[0] == ["1", "found", "B-16740", "B77W", "Boeing 777-300ER", "", "0"]
    assert rows[1] == ["2", "review", "", "", "", registry.KEYWORD_UNKNOWN, "0"]
    assert FakeDetector.loaded == 0 and fakes.asked == ["XX-YYY"]


@pytest.mark.parametrize("search,asked", [(0, []), (1, ["VN-A123"])])
def test_online_only_if_ticked(tmp_path, monkeypatch, fakes, search, asked):
    monkeypatch.setattr(FakeReader, "readings", [("VN-A123", 0.99)])
    row = run(tmp_path, (1, photo(tmp_path, "a.jpg"), "", search))[0]
    assert row[1:] == ["review", "", "", "", registry.NOT_LISTED, "0"] and fakes.asked == asked


A888 = ["VN-A888", "A359", "Airbus A350-900"]
B16740 = ["B-16740", "B77W", "Boeing 777-300ER"]
FIRST = (50.0, 50.0, 600.0, 350.0)   # 550 px long
SECOND = (20.0, 20.0, 470.0, 220.0)  # 450 px long


def read_two(tmp_path, monkeypatch, main, others, boxes=(FIRST,)):
    monkeypatch.setattr(FakeDetector, "others", list(boxes))
    monkeypatch.setattr(FakeReader, "readings", [(text, 0.99) for text in main])
    monkeypatch.setattr(FakeReader, "others", others)
    return [row[1:] for row in run(tmp_path, (1, photo(tmp_path, "a.jpg"), "", 0))]


def test_two_aircraft_are_both_read(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["VN-A888"], {50: [("B-16740", 0.99)]})
    assert rows == [["found", *A888, "", "1"], ["found", *B16740, "", "0"]]


def test_only_a_further_aircraft_is_read(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, [], {50: [("B-16740", 0.99)]})
    assert rows == [["found", *B16740, registry.NOT_FOUND, "0"]]


def test_no_aircraft_read_gives_the_reason_of_the_main_one(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["N301DN"], {50: []})
    assert rows == [["review", "", "", "", registry.NOT_LISTED, "0"]]


def test_a_small_further_aircraft_is_not_read(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["VN-A888"], {}, [(50.0, 50.0, 440.0, 200.0)])
    assert rows == [["found", *A888, "", "1"]] and len(FakeReader.seen) == 1


def test_a_further_aircraft_without_an_outline_is_not_read(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeOutliner, "missing", (50.0,))
    rows = read_two(tmp_path, monkeypatch, ["VN-A888"], {})
    assert rows == [["found", *A888, "", "1"]] and len(FakeReader.seen) == 1


def test_the_same_registration_twice_counts_once(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["VN-A888"], {50: [("VNA888", 0.99)]})
    assert rows == [["found", *A888, "", "1"]]


def test_a_failing_further_aircraft_keeps_the_main_one(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["VN-A888"],
                    {50: RuntimeError("broken"), 20: [("B-16740", 0.99)]}, (FIRST, SECOND))
    assert rows == [["found", *A888, "", "1"], ["found", *B16740, "", "0"]]


def test_two_registrations_on_the_main_aircraft(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["VN-A888", "B-16740"], {}, ())
    assert rows == [["found", *A888, "", "1"], ["found", *B16740, "", "1"]]


def test_a_registration_without_a_type_beside_one_with(tmp_path, monkeypatch):
    rows = read_two(tmp_path, monkeypatch, ["VN-A888", "D-CONF"], {}, ())
    assert rows == [["found", *A888, registry.SEVERAL_TYPES, "1"]]


def test_an_unlisted_registration_is_in_the_review_row(tmp_path, monkeypatch):
    (tmp_path / "fleet").mkdir()
    database = str(make_database(tmp_path / "fleet", AIRBUSES))
    monkeypatch.setattr(identify.registry, "Registry", lambda: REAL_REGISTRY(database))
    monkeypatch.setattr(FakeReader, "readings", [("VN-A295", 0.99)])
    row = run(tmp_path, (1, photo(tmp_path, "a.jpg"), "", 0))[0]
    assert row == ["1", "review", "VN-A295", "", "", registry.NOT_LISTED, "0"]


def test_the_reader_can_settle_a_weak_line(tmp_path, monkeypatch):
    def read(self, image, mask, region):
        text = self.settle([("VN-A888", 0.5)], lambda: [("VN-A888", 0.8)] * 48)
        return [(text, 0.9, 6)]

    monkeypatch.setattr(FakeReader, "read", read)
    row = run(tmp_path, (1, photo(tmp_path, "a.jpg"), "", 0))[0]
    assert row == ["1", "found", "VN-A888", "A359", "Airbus A350-900", "", "1"]
