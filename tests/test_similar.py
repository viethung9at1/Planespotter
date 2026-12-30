"""similar.py: the grouping on made-up similarities, the rest with fake models."""
import numpy as np
import pytest
from PIL import Image

import similar
from similar import SEVERAL, Photo, decide


def photo(photo_id, time, registration="", camera="A"):
    return Photo(photo_id, float(time), camera, registration)


def table(**pairs):
    """similarity(a, b) from "x_y=90" pairs; anything else is unlike."""
    values = {frozenset(k.split("_")): v for k, v in pairs.items()}
    return lambda a, b: values.get(frozenset((a.id, b.id)), 0.0)


def outcome(results, photo_id):
    source, strength, reason = results[photo_id]
    return (source.id if source else None), strength, reason


def test_a_similar_photo_close_in_time():
    photos = [photo("s", 6, "VN-A888"), photo("w", 0)]
    assert outcome(decide(photos, table(s_w=90), 80, 20, 20), "w") == ("s", 90, "")
    assert outcome(decide(photos, table(s_w=79.9), 80, 20, 20), "w") == (None, 0, "")


@pytest.mark.parametrize("time,found", [(25, "s"), (-15, "s"), (25.1, None), (-15.1, None)])
def test_the_time_limit_and_similarity_include_their_boundary(time, found):
    photos = [photo("s", 5, "VN-A888"), photo("w", time)]
    assert outcome(decide(photos, table(s_w=80), 80, 20, 20), "w")[0] == found


@pytest.mark.parametrize("time,found", [
    (-10, "s"), (30, "s"), (-10.1, None), (30.1, None), (-20, None), (20, "s")])
def test_different_limits_before_and_after(time, found):
    photos = [photo("s", 100, "VN-A888"), photo("w", 100 + time)]
    assert outcome(decide(photos, table(s_w=90), 80, 10, 30), "w")[0] == found


@pytest.mark.parametrize("before,after,found", [
    (0, 20, ["same", "later"]), (20, 0, ["earlier", "same"]), (0, 0, ["same"])])
def test_zero_switches_a_direction_off(before, after, found):
    photos = [photo("s", 100, "VN-A888"), photo("earlier", 99), photo("same", 100),
              photo("later", 101)]
    results = decide(photos, table(s_earlier=90, s_same=90, s_later=90), 80, before, after)
    assert [p.id for p in photos[1:] if results[p.id][0]] == found


def test_a_chain_stops_at_each_limit():
    photos = [photo("s", 100, "VN-A888"), photo("a", 95), photo("b", 89), photo("c", 120),
              photo("d", 131)]
    results = decide(photos, table(s_a=95, a_b=95, s_c=95, c_d=95), 80, 10, 30)
    assert [p.id for p in photos[1:] if results[p.id][0]] == ["a", "c"]


def test_only_the_registration_within_its_limit_counts():
    photos = [photo("s", 0, "VN-A888"), photo("t", 30, "B-16740"), photo("w", 15)]
    alike = table(s_w=99, t_w=99)
    assert outcome(decide(photos, alike, 80, 10, 20), "w")[0] == "s"  # 15 s before t
    assert outcome(decide(photos, alike, 80, 20, 10), "w")[0] == "t"
    assert outcome(decide(photos, alike, 80, 15, 15), "w") == (None, 0, SEVERAL)


def test_another_camera_takes_no_part():
    photos = [photo("s", 0, "VN-A888"), photo("w", 1, camera="B"), photo("x", 1),
              photo("link", 1, camera="B")]
    results = decide(photos, table(s_w=99, s_link=99, link_x=99), 80, 20, 20)
    assert outcome(results, "w")[0] is None and outcome(results, "x")[0] is None


def test_a_chain_through_the_frames_between():
    photos = [photo("s", 6, "VN-A888"), photo("a", 4), photo("b", 2), photo("c", 0)]
    results = decide(photos, table(s_a=95, a_b=85, b_c=90, s_c=10), 80, 20, 20)
    assert outcome(results, "a") == ("s", 95, "")
    assert outcome(results, "c") == ("s", 85, "")  # the weakest link


@pytest.mark.parametrize("time,similarity,found", [
    (5, 70, "s"), (-5, 70, "s"), (5, 69.9, None), (5.1, 79.9, None), (5.1, 80, "s")])
def test_photos_seconds_apart_need_less_similarity(time, similarity, found):
    photos = [photo("s", 100, "VN-A888"), photo("w", 100 + time)]
    source, strength, _ = outcome(decide(photos, table(s_w=similarity), 80, 20, 20), "w")
    assert source == found and strength == (similarity if found else 0)


def test_the_lower_limit_is_for_each_link_of_a_chain():
    photos = [photo("s", 0, "VN-A888"), photo("a", 5), photo("b", 10), photo("c", 16)]
    results = decide(photos, table(s_a=75, a_b=72, b_c=75), 80, 20, 20)
    assert outcome(results, "b") == ("s", 72, "")  # 10 s from the source, 5 s from a
    assert outcome(results, "c")[0] is None       # 6 s from b


def test_the_best_path_counts():
    photos = [photo("s", 0, "VN-A888"), photo("a", 1), photo("w", 2)]
    results = decide(photos, table(s_w=81, s_a=96, a_w=92), 80, 20, 20)
    assert outcome(results, "w") == ("s", 92, "")


def test_the_time_counts_from_the_source_so_a_chain_stops():
    photos = [photo("s", 0, "VN-A888"), photo("a", 15), photo("b", 30), photo("c", 19)]
    results = decide(photos, table(s_a=95, a_b=95, b_c=95), 80, 20, 20)
    assert outcome(results, "a")[0] == "s"
    assert outcome(results, "b")[0] is None
    assert outcome(results, "c")[0] is None  # in time, but only reached through b


def test_two_registrations_mean_review():
    photos = [photo("s", 0, "VN-A888"), photo("t", 10, "B-16740"), photo("w", 5)]
    results = decide(photos, table(s_w=99, t_w=81), 80, 20, 20)
    assert outcome(results, "w") == (None, 0, SEVERAL)


def test_the_same_registration_twice_picks_the_better_then_the_nearer():
    photos = [photo("s", 0, "VN-A888"), photo("t", 9, "vna888"), photo("w", 7)]
    assert outcome(decide(photos, table(s_w=95, t_w=90), 80, 20, 20), "w")[0] == "s"
    assert outcome(decide(photos, table(s_w=90, t_w=90), 80, 20, 20), "w")[0] == "t"


def test_a_source_is_never_a_link():
    """w looks like B's frame only; A's frame looks like B's but not like w."""
    photos = [photo("a", 0, "VN-A888"), photo("b", 1, "B-16740"), photo("w", 2)]
    results = decide(photos, table(a_b=99, b_w=99), 80, 20, 20)
    assert outcome(results, "w") == ("b", 99, "")
    assert set(results) == {"w"}  # sources never take a registration


def test_cut_out_is_square_undistorted_and_blanked():
    image = Image.new("RGB", (400, 200), (10, 200, 10))
    image.paste((255, 0, 0), (100, 80, 300, 120))
    outline = (np.ones((4, 20), bool), (100, 80, 300, 120))
    for found in (outline, None):
        square = similar.cut_out(image, (100, 80, 300, 120), found)
        assert square.size == (220, 220)
        pixels = np.asarray(square)
        rows, columns = np.nonzero((pixels == (255, 0, 0)).all(axis=2))
        assert columns.max() - columns.min() + 1 == pytest.approx(200, abs=1)
        assert rows.max() - rows.min() + 1 == pytest.approx(40, abs=1)
        assert tuple(pixels[0, 0]) == similar.BACKGROUND
        assert not (pixels == (10, 200, 10)).all(axis=2).sum() > 500  # the grass is gone


def test_cut_out_past_the_image_edge():
    image = Image.new("RGB", (100, 100), (255, 0, 0))
    square = similar.cut_out(image, (0, 40, 100, 60), None)
    assert square.size == (110, 110) and square.getpixel((0, 0)) == similar.BACKGROUND
    assert square.getpixel((55, 55)) == (255, 0, 0)


class FakeDetector:
    device = "fake"

    def __init__(self, gpu=True):
        pass

    def detect(self, image):  # only wide photos show an aircraft
        return [(0.9, (10.0, 10.0, 90.0, 40.0))] if image.width == 100 else []


class FakeOutliner(FakeDetector):
    def outline(self, image, box):
        return None


class FakeModel:
    """The CLS token is the colour of the middle of the picture."""
    device = "fake"

    def __init__(self, path, size, outputs, gpu=True):
        assert size == 224 and outputs == ["last_hidden_state"]

    def run(self, image, region):
        states = np.zeros((1, 2, 3), np.float32)
        states[0, 0] = image.getpixel((image.width // 2, image.height // 2))
        states[0, 1] = (1, 1, 1)
        return [states]


@pytest.fixture
def fakes(monkeypatch):
    monkeypatch.setattr(similar, "Detector", FakeDetector)
    monkeypatch.setattr(similar, "Outliner", FakeOutliner)
    monkeypatch.setattr(similar, "Model", FakeModel)


def picture(tmp_path, name, colour, width=100):
    path = tmp_path / name
    Image.new("RGB", (width, 50), colour).save(path)
    return path


def run(tmp_path, *rows):
    job, result = tmp_path / "job.tsv", tmp_path / "result.tsv"
    job.write_text("".join("\t".join(map(str, row)) + "\n" for row in rows), encoding="utf-8")
    similar.main([str(job), str(result)])
    assert not (tmp_path / "result.tsv.part").exists()
    return [line.split("\t") for line in result.read_text(encoding="utf-8").splitlines()]


def test_main_with_a_bad_photo_and_one_without_aircraft(tmp_path, fakes, capsys):
    red = picture(tmp_path, "Flügzeug ✈.png", (200, 0, 0))
    alike = picture(tmp_path, "alike.png", (200, 10, 0))
    blue = picture(tmp_path, "blue.png", (0, 0, 200))
    sky = picture(tmp_path, "sky.png", (200, 0, 0), width=80)
    shot = "Camera 1"
    rows = run(tmp_path,
               (1, red, "100.5", shot, "VN-A888", 80, 20, 20),
               (2, alike, "101.0", shot, "", 80, 20, 20),
               (3, tmp_path / "missing.png", "101", shot, "", 80, 20, 20),
               (4, sky, "102", shot, "", 80, 20, 20),
               (5, blue, "103", shot, "", 80, 20, 20),
               (6, alike, "not a time", shot, "", 80, 20, 20))
    assert rows == [["2", "found", "1", "99.9", ""]] + [
        [str(i), "review", "", "", ""] for i in (3, 4, 5, 6)]
    log = capsys.readouterr()
    assert "no aircraft" in log.out and "VN-A888 from photo 1" in log.out
    assert "photo 3" in log.err and "photo 6" in log.err


@pytest.mark.parametrize("before,after,status", [(0, 5, "found"), (5, 0, "review")])
def test_main_takes_both_limits_from_the_job(tmp_path, fakes, before, after, status):
    red = picture(tmp_path, "red.png", (200, 0, 0))
    rows = run(tmp_path, (1, red, 0, "c", "VN-A888", 99, before, after),
               (2, red, 3, "c", "", 99, before, after))
    assert [row[:2] for row in rows] == [["2", status]]


def test_main_two_registrations(tmp_path, fakes):
    red = picture(tmp_path, "red.png", (200, 0, 0))
    rows = run(tmp_path, (1, red, 0, "c", "VN-A888", 99, 20, 20), (2, red, 1, "c", "B-16740", 99, 20, 20),
               (3, red, 2, "c", "", 99, 20, 20))
    assert rows == [["3", "review", "", "", SEVERAL]]
