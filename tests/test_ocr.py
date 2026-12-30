"""ocr.py with drawn probability maps and fakes instead of the models."""
import numpy as np
import pytest
from PIL import Image

import ocr
import registry
from test_registry import make_database


def box(left, top, right, bottom):
    return np.array([(left, top), (right, top), (right, bottom), (left, bottom)], np.float32)


def test_characters(tmp_path):
    path = tmp_path / "rec.yml"
    path.write_text("PostProcess:\n  name: CTCLabelDecode\n  character_dict:\n"
                    "  - '0'\n  - A\n  - ''''\n  - '-'\n  - \\\n", encoding="utf-8")
    assert ocr.load_characters(path) == ["", "0", "A", "'", "-", "\\", " "]


def test_decode_joins_repeats_and_drops_blanks():
    characters = ["", "A", "B", " "]
    steps = [(1, 0.9), (1, 0.8), (0, 0.99), (1, 0.7), (3, 1.0), (2, 0.6), (0, 0.99)]
    probabilities = np.zeros((len(steps), 4), np.float32)
    for i, (index, value) in enumerate(steps):
        probabilities[i, index] = value
    text, mean, lowest, words = ocr.decode(probabilities, characters)
    assert text == "AA B" and mean == pytest.approx((0.9 + 0.7 + 1.0 + 0.6) / 4)
    assert lowest == pytest.approx(0.6)
    assert words == [("AA", pytest.approx(0.7)), ("B", pytest.approx(0.6))]
    assert ocr.decode(np.eye(4, dtype=np.float32)[:1], characters) == ("", 0.0, 0.0, [])


def test_corners_start_at_the_top_left_of_the_text():
    corners = box(10, 20, 110, 40)
    for shift in range(4):
        assert ocr.order(np.roll(corners, shift, axis=0)) == pytest.approx(corners, abs=1e-3)
    leaning = ocr.order([(0, 50), (100, 0), (109, 18), (9, 68)])
    assert leaning[0] == pytest.approx((0, 50), abs=1) and ocr.sides(leaning)[0] > 100


def test_text_boxes_are_grown_and_weak_ones_dropped():
    probability = np.zeros((200, 400), np.float32)
    probability[50:70, 100:300] = 0.9
    probability[150:170, 100:300] = 0.4  # text, but not surely
    found, = ocr.text_boxes(probability)
    width, height = ocr.sides(ocr.order(found))
    grow = 199 * 19 * 1.5 / (2 * (199 + 19))
    assert width == pytest.approx(199 + 2 * grow, abs=1)
    assert height == pytest.approx(19 + 2 * grow, abs=1)


def test_the_same_lettering_from_two_tiles_is_one_box():
    halves = [box(100, 100, 960, 160), box(720, 101, 1300, 161)]
    joined, = ocr.merge(halves)
    assert ocr.sides(joined)[0] == pytest.approx(1200, abs=2)
    duplicate, = ocr.merge([box(100, 100, 300, 140), box(102, 101, 298, 139)])
    assert ocr.sides(duplicate)[0] == pytest.approx(200, abs=2)
    assert len(ocr.merge([box(0, 0, 100, 40), box(0, 36, 100, 76)])) == 2  # two lines


def corners(*points):
    return np.array(points, np.float32)


def test_a_small_line_inside_a_tall_box_stays_separate():
    """VN-A631 beside "vietjetAir.com"."""
    small = corners((1586, 1516), (1773, 1521), (1772, 1561), (1585, 1557))
    large = corners((1548, 1517), (2781, 1436), (2799, 1707), (1565, 1788))
    assert len(ocr.merge([small, large])) == 2
    assert len(ocr.merge([large, small])) == 2


def test_on_aircraft():
    mask = np.zeros((100, 200), bool)
    mask[40:60] = True
    region = (1000, 1000, 3000, 2000)  # 10 image px per mask px
    assert ocr.on_aircraft(box(1500, 1420, 2000, 1580), mask, region)
    assert ocr.on_aircraft(box(1500, 1380, 2000, 1560), mask, region)  # over the edge
    assert not ocr.on_aircraft(box(1500, 1100, 2000, 1200), mask, region)
    assert not ocr.on_aircraft(box(3100, 1420, 3400, 1580), mask, region)


def found_by_colour(bgr):
    """Boxes of the red patches in the picture, in its own pixels."""
    red = (bgr[:, :, 2] > 100) & (bgr[:, :, 0] < 100)
    contours, _ = ocr.cv2.findContours(red.astype(np.uint8), ocr.cv2.RETR_EXTERNAL,
                                       ocr.cv2.CHAIN_APPROX_SIMPLE)
    result = []
    for contour in contours:
        x, y, w, h = ocr.cv2.boundingRect(contour)
        result.append(box(x, y, x + w, y + h))
    return result


def answer(text, mean, lowest):
    """What Reader.recognise gives."""
    return text, mean, lowest, [(word, lowest) for word in text.split()]


def fake_reader(recognise):
    model = ocr.Reader.__new__(ocr.Reader)
    model.recognise = recognise
    model.looked = []

    def find(bgr):
        model.looked.append(bgr.shape[:2])
        return found_by_colour(bgr)

    model.find = find
    return model


def test_text_outside_the_outline_is_not_read():
    pixels = np.full((1000, 2000, 3), 128, np.uint8)
    pixels[480:520, 500:800] = (255, 0, 0)  # on the aircraft
    pixels[50:90, 500:800] = (255, 0, 0)    # a sign above it
    mask = np.zeros((100, 200), bool)
    mask[40:60, 20:180] = True
    read = []

    def recognise(line):
        read.append(line.shape)
        return answer("VN-A888", 0.99, 0.99)

    model = fake_reader(recognise)
    assert model.read(Image.fromarray(pixels), mask, (0, 0, 2000, 1000)) == [("VN-A888", 0.99, 7)]
    assert len(read) == 7


def test_large_aircraft_is_read_in_tiles_that_touch_it():
    pixels = np.full((4000, 6000, 3), 128, np.uint8)
    pixels[1900:2000, 2600:3400] = (255, 0, 0)  # wider than a tile's overlap
    mask = np.zeros((200, 300), bool)
    mask[90:110, 10:290] = True
    mask[20:110, 270:290] = True                # a tall fin
    model = fake_reader(lambda line: answer("B-16740", 0.99, 0.99))
    assert model.read(Image.fromarray(pixels), mask, (0, 0, 6000, 4000)) == [("B-16740", 0.99, 7)]
    columns, rows = len(ocr.tile_starts(5600, 960)), len(ocr.tile_starts(1800, 960))
    assert 1 + columns < len(model.looked) < 1 + columns * rows


@pytest.mark.parametrize("flipped", [False, True])
def test_upside_down_text_is_turned(flipped):
    pixels = np.full((600, 800, 3), 128, np.uint8)
    pixels[300:340, 200:500] = (255, 0, 0)
    mark = (slice(322, 338), slice(205, 245)) if not flipped else (slice(302, 318),
                                                                  slice(455, 495))
    pixels[mark] = (255, 255, 0)  # bottom left when upright

    def recognise(line):
        upright = line[line.shape[0] // 2:, :line.shape[1] // 2, 1].max() > 200  # the mark has green
        return answer("N123AB", 0.98, 0.97) if upright else answer("8VEZIN", 0.6, 0.4)

    model = fake_reader(recognise)
    model.find = lambda bgr: [box(200, 300, 500, 340)]
    mask = np.ones((60, 80), bool)
    assert model.read(Image.fromarray(pixels), mask, (0, 0, 800, 600)) == [("N123AB", 0.97, 7)]


@pytest.mark.parametrize("patch", [box(100, 100, 130, 300), box(100, 100, 160, 106)],
                         ids=["steep", "tiny"])
def test_unreadable_boxes_are_skipped(patch):
    model = fake_reader(lambda line: answer("X", 1.0, 1.0))
    model.find = lambda bgr: [patch]
    image = Image.new("RGB", (800, 600))
    assert model.read(image, np.ones((60, 80), bool), (0, 0, 800, 600)) == []


def test_unanimous_readings_give_the_best_score():
    readings = [("VN-A888", s) for s in (0.7, 0.95, 0.8, 0.9, 0.6, 0.99, 0.85)]
    assert ocr.vote(readings) == ("VN-A888", 0.99, 7)
    assert ocr.vote(readings[:6] + [("VN-A88", 1.0)]) == ("VN-A888", 0.99, 6)


def test_too_little_agreement_is_below_the_thresholds():
    text, score, agreeing = ocr.vote([("8-18740", 1.0)] * 5
                                     + [("B-16740", 0.8), ("8-1874", 0.9)])
    assert (text, score, agreeing) == ("8-18740", 0.5, 5)
    assert score < registry.MIN_SCORE and score <= registry.OTHER_SCORE


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    opened = registry.Registry(str(make_database(tmp_path_factory.mktemp("db"))))
    yield opened
    opened.close()


def test_a_misread_of_a_blurred_registration_is_not_accepted(database):
    """B-16740 read as 8-18740 with every character sure, and B-18740 exists."""
    reading = ocr.vote([("8-18740", 0.96)] * 5 + [("8-16740", 0.7)] * 2)
    result = registry.match(database, [reading])
    assert (result.status, result.reason) == ("review", registry.UNCLEAR)


def test_readings_that_agree_only_up_to_look_alikes(database):
    readings = [("B-16740", 0.75), ("8-16740", 0.69), ("B.16740", 0.7), ("B=16740", 0.81),
                ("B16740", 0.72), ("8-16740", 0.7), ("B-16740", 0.7)]
    text, score, agreeing = ocr.vote(readings)
    assert (text, score, agreeing) == ("B-16740", 0.81, 7)
    result = registry.match(database, [(text, score, agreeing)])
    assert (result.status, result.registration) == ("found", "B-16740")


def test_a_split_spelling_does_not_beat_a_look_alike(database):
    reading = ocr.vote([("2-SAJD", 0.99)] * 4 + [("2-5AJD", 0.99)] * 3)
    assert reading[0] == "2-SAJD" and reading[2] == 7
    assert reading[1] < registry.LOOKALIKE_SCORE
    assert registry.match(database, [("2SAJD", reading[1])]).reason == registry.UNCLEAR


@pytest.mark.parametrize("forms,chosen", [
    (["B16740"] * 6 + ["B-16740"], "B-16740"),
    (["B16740"] * 6 + ["B.16740"], "B.16740"),
    (["B.16740"] * 6 + ["B-16740"], "B-16740"),
])
def test_the_form_with_a_dash_is_preferred(forms, chosen):
    assert ocr.vote([(form, 0.9) for form in forms])[0] == chosen


@pytest.mark.parametrize("texts,count", [(("GO", "GO"), 2), (("GO", "B-16740"), 7)])
def test_short_text_is_not_read_in_all_variants(texts, count):
    answers = iter(texts)
    widths = []

    def recognise(line):
        widths.append(line.shape[1])
        return answer(next(answers, texts[-1]), 0.99, 0.9)

    model = fake_reader(recognise)
    model.find = lambda bgr: [box(200, 300, 500, 340)]
    image = Image.new("RGB", (800, 600))
    reading, = model.read(image, np.ones((60, 80), bool), (0, 0, 800, 600))
    assert len(widths) == count and widths[:2] == [300, 450]
    assert (reading[2] is None) == (count == 2)


def read_variants(texts):
    """What a reader makes of one line whose variants read these texts."""
    answers = iter(texts)
    model = fake_reader(lambda line: answer(next(answers), 0.99, 0.9))
    model.find = lambda bgr: [box(200, 300, 500, 340)]
    return model.read(Image.new("RGB", (800, 600)), np.ones((60, 80), bool), (0, 0, 800, 600))


def test_a_registration_on_a_line_that_disagrees_is_read_by_itself(database):
    endings = ["AIRBUS A32", "ARBUS A32", "AIRBUS A32", "AIRBUS A32", "AIRBUS A321",
               "AIRBUS A32i", "AIRBUS A2"]
    line, word = read_variants(["9V-NCE " + e for e in endings])
    assert line == ("9V-NCE AIRBUS A32", 0.45, 3)
    assert word == ("9V-NCE", 0.9, 7)


@pytest.mark.parametrize("texts", [
    ["VN A888 " + str(i) for i in range(7)],         # no dash
    ["VN.A888 " + str(i) for i in range(7)],         # a dot is not enough here
    ["VN -A888 " + str(i) for i in range(7)],        # the dash is not inside the word
    ["V-1 NOTE " + str(i) for i in range(7)],        # too short
    ["VN-A888 " + str(i) for i in range(5)] + ["X", "Y"],  # too few variants
    ["VN-A88" + str(i) for i in range(7)],           # a single word
    ["VN-A888 VN-A888 " + str(i) for i in range(3)] + ["X"] * 4,  # a variant counts once
])
def test_no_word_reading(texts):
    assert len(read_variants(texts)) == 1


def test_no_word_reading_if_the_line_agrees():
    assert len(read_variants(["VN-A888 CARGO"] * 7)) == 1
