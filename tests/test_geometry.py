import math

import numpy as np
import pytest
from PIL import Image

from geometry import (ASPECT, ORIENTATIONS, Crop, corners, crop_rect, find_frame,
                      plan_crop)

W, H = 6000, 4000
FULL = Crop(0, 0, 1, 1, 0)


def visual_size(orientation, width, height):
    return (height, width) if orientation in ("BC", "DA", "CB", "AD") else (width, height)


def as_displayed(stored, orientation):
    """Orient an array with numpy, independently of geometry.py."""
    turns = {"AB": 0, "BC": 1, "CD": 2, "DA": 3, "BA": 0, "CB": 1, "DC": 2, "AD": 3}
    out = np.rot90(stored, -turns[orientation])  # negative = clockwise
    return np.fliplr(out) if orientation in ("BA", "CB", "DC", "AD") else out


def render(stored, orientation, crop):
    """What an export shows: crop (rotated clockwise by angle) levelled, then oriented."""
    height, width = stored.shape
    (cx, cy), (w, h) = crop_rect(crop, width, height)
    level = Image.fromarray(stored).rotate(crop.angle, Image.BILINEAR, center=(cx, cy))
    box = tuple(round(v) for v in (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    return as_displayed(np.asarray(level.crop(box)), orientation)


def marked_box(image):
    ys, xs = np.nonzero(image > 127)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def assert_inside(crop, width, height):
    for x, y in corners(crop, width, height):
        assert -0.01 <= x <= width + 0.01 and -0.01 <= y <= height + 0.01


def run(orientation="AB", current=FULL, mark=(2700, 1850, 3300, 2150), **options):
    """Plan a crop for a mark drawn in the stored image, then export the result."""
    stored = np.zeros((H, W), np.uint8)
    x0, y0, x1, y1 = mark
    stored[y0:y1, x0:x1] = 255
    export = render(stored, orientation, current)
    size = (export.shape[1], export.shape[0])
    plan = plan_crop(marked_box(export), size, visual_size(orientation, W, H),
                     orientation, current, **options)
    after = render(stored, orientation, plan.crop) if plan.crop else None
    return plan, after


def margins(after):
    x0, y0, x1, y1 = marked_box(after)
    h, w = after.shape
    bw, bh = x1 - x0, y1 - y0
    return x0 / bw, (w - x1) / bw, y0 / bh, (h - y1) / bh


BOTH_SIDES = ["less than 30% space on the left", "less than 30% space on the right"]


@pytest.mark.parametrize("orientation", ORIENTATIONS)
@pytest.mark.parametrize("angle", [0, 3.5, -7])
def test_every_orientation_and_angle(orientation, angle):
    # aircraft twice as long as tall on screen, off centre
    w, h = visual_size(orientation, 600, 300)
    mark = (2400, 1500, 2400 + w, 1500 + h)
    current = Crop(0.2, 0.15, 0.8, 0.8, angle)
    plan, after = run(orientation, current, mark)
    assert plan.crop is not None, plan.reasons
    assert plan.crop.angle == angle
    assert_inside(plan.crop, W, H)
    assert after.shape[1] / after.shape[0] == pytest.approx(ASPECT, rel=0.01)
    left, right, top, bottom = margins(after)
    # the mark is axis aligned in the stored image, so a tilted crop sees a
    # slightly larger box; allow for that
    slack = 0.04 if angle else 0.01
    assert left == pytest.approx(right, abs=slack)
    assert top == pytest.approx(bottom, abs=2 * slack)
    assert left >= 0.3 - slack


def test_centred_has_30_percent_margins():
    plan, after = run(mark=(2500, 1850, 3500, 2150))
    assert plan.crop.right - plan.crop.left == pytest.approx(1600 / W, abs=1e-3)
    left, right, _, _ = margins(after)
    assert left == pytest.approx(0.3, abs=0.005) and right == pytest.approx(0.3, abs=0.005)
    assert not any("space on" in reason for reason in plan.reasons)
    assert "crop under 1920 px on its long side" in plan.reasons


@pytest.mark.parametrize("margin", [0, 0.1, 0.5, 1])
def test_chosen_margin(margin):
    box = (2500, 1900, 3500, 2050)
    plan = plan_crop(box, (W, H), (W, H), "AB", FULL, margin, margin)
    left, right = plan.crop.left * W, plan.crop.right * W
    assert (2500 - left) / 1000 == pytest.approx(margin, abs=1e-3)
    assert (right - 3500) / 1000 == pytest.approx(margin, abs=1e-3)
    assert not any("space on" in reason for reason in plan.reasons)


def test_chosen_margin_that_does_not_fit_is_named():
    plan = plan_crop((1000, 1500, 5000, 2500), (W, H), (W, H), "AB", FULL, 0.5, 0.5)
    assert plan.reasons == ["less than 50% space on the left",
                            "less than 50% space on the right"]


def test_off_centre_shifts_inside_and_flags():
    plan, after = run(mark=(100, 1850, 1600, 2150))
    assert plan.crop.left == pytest.approx(0, abs=1e-6)
    assert plan.reasons == ["less than 30% space on the left"]
    assert_inside(plan.crop, W, H)


def test_too_tight_best_fit():
    plan, after = run(mark=(300, 1500, 5700, 2500))
    assert (plan.crop.left, plan.crop.right) == pytest.approx((0, 1))
    assert plan.reasons == BOTH_SIDES


def test_head_on_keeps_vertical_space():
    plan, after = run(mark=(2500, 1000, 3500, 3000))
    left, right, top, bottom = margins(after)
    assert top == pytest.approx(0.1, abs=0.005) and left > 0.3 and right > 0.3
    assert plan.reasons == []


def test_too_tall_for_16_9_is_left_unchanged():
    plan, _ = run(mark=(2000, 100, 4000, 3900))
    assert plan.crop is None and plan.reasons == ["aircraft cannot fit whole in 16:9"]


def test_existing_tight_crop_is_widened_beyond_it():
    current = Crop(0.4, 0.4, 0.6, 0.6, 0)  # 1200 x 800, aircraft 1000 wide
    plan, after = run(current=current, mark=(2500, 1850, 3500, 2150))
    assert plan.crop.left < current.left and plan.crop.right > current.right


def test_cut_off_by_current_crop_is_left_unchanged():
    plan, _ = run(current=Crop(0.5, 0.3, 0.9, 0.7, 0))
    assert plan.crop is None and plan.reasons == ["aircraft cut off at the edge"]


def test_near_edge_but_whole_is_cropped():
    plan, _ = run(current=Crop(2690 / W, 0.3, 0.9, 0.7, 0))
    assert plan.crop is not None


@pytest.mark.parametrize("angle", [10, -10])
def test_rotated_crop_near_corner_stays_inside(angle):
    current = Crop(0.1, 0.1, 0.5, 0.5, angle)
    export = (2400, 1600)
    _, (w, h) = crop_rect(current, W, H)
    export = (2400, round(2400 * h / w))
    plan = plan_crop((10, 10, 900, 400), export, (W, H), "AB", current)
    assert plan.crop is not None
    assert_inside(plan.crop, W, H)
    _, (nw, nh) = crop_rect(plan.crop, W, H)
    assert nw / nh == pytest.approx(ASPECT, rel=1e-4)


def test_corner_direction_is_clockwise():
    # Ellis: positive CropAngle turns the rectangle clockwise on screen (y down),
    # so its top edge drops towards the right.
    c = math.radians(10)
    w, h = 2000, 1000
    ul = (3000 - (w * math.cos(c) - h * math.sin(c)) / 2,
          2000 - (w * math.sin(c) + h * math.cos(c)) / 2)
    crop = Crop(ul[0] / W, ul[1] / H, 1 - ul[0] / W, 1 - ul[1] / H, 10)
    a, b, _, _ = corners(crop, W, H)
    assert b[1] > a[1]
    assert crop_rect(crop, W, H)[1] == pytest.approx((w, h))


@pytest.mark.parametrize("orientation,expected", [
    # visual crop -> stored crop, as in stecman's working auto-crop plugin
    # https://gist.github.com/stecman/91cb5d28d330550a1dc56fa29215cb85
    ("BC", lambda l, t, r, b: (t, 1 - r, b, 1 - l)),
    ("CD", lambda l, t, r, b: (1 - r, 1 - b, 1 - l, 1 - t)),
    ("DA", lambda l, t, r, b: (1 - b, l, 1 - t, r)),
])
def test_orientation_matches_published_mapping(orientation, expected):
    l, t, r, b = 0.1, 0.2, 0.7, 0.55
    stored = np.zeros((400, 600), np.uint8)
    el, et, er, eb = expected(l, t, r, b)
    stored[round(et * 400):round(eb * 400), round(el * 600):round(er * 600)] = 255
    shown = as_displayed(stored, orientation)
    h, w = shown.shape
    x0, y0, x1, y1 = marked_box(shown)
    assert (x0 / w, y0 / h, x1 / w, y1 / h) == pytest.approx((l, t, r, b), abs=0.01)
    m = ORIENTATIONS[orientation]
    point = (el - 0.5, et - 0.5)  # and geometry.py's matrix agrees
    shown_point = [m[i][0] * point[0] + m[i][1] * point[1] + 0.5 for i in (0, 1)]
    assert shown_point[0] == pytest.approx(l) or shown_point[0] == pytest.approx(r)
    assert shown_point[1] == pytest.approx(t) or shown_point[1] == pytest.approx(b)


def test_dimensions_in_either_frame_are_accepted():
    export = (2000, 3000)
    assert find_frame((4000, 6000), "BC", FULL, export) == (6000, 4000)
    assert find_frame((6000, 4000), "BC", FULL, export) == (6000, 4000)
    assert find_frame((6000, 4000), "AB", FULL, export) is None


@pytest.mark.parametrize("orientation", [None, "", "XY"])
def test_unknown_orientation_is_left_unchanged(orientation):
    plan = plan_crop((100, 100, 500, 300), (3000, 2000), (W, H), orientation, FULL)
    assert plan.crop is None and plan.reasons == ["orientation unknown"]


OFF_CENTRE = "fuselage not centered vertically"


@pytest.mark.parametrize("orientation", ORIENTATIONS)
@pytest.mark.parametrize("angle", [0, 0.3, 3.5, -7])
@pytest.mark.parametrize("height", [0.3, 0.75])
def test_fuselage_on_the_centre_line(orientation, angle, height):
    current = Crop(0.1, 0.1, 0.9, 0.85, angle)
    w, h = visual_size(orientation, 600, 300)
    stored = np.zeros((H, W), np.uint8)
    stored[1800:1800 + h, 2600:2600 + w] = 200
    export = render(stored, orientation, current)
    size = (export.shape[1], export.shape[0])
    x0, y0, x1, y1 = marked_box(export)
    middle = y0 + height * (y1 - y0)
    plan = plan_crop((x0, y0, x1, y1), size, visual_size(orientation, W, H),
                     orientation, current, middle=middle)
    assert plan.crop is not None and OFF_CENTRE not in plan.reasons
    assert_inside(plan.crop, W, H)

    # a line at the fuselage, drawn in the export, turned back into the stored image
    centre, size_now = crop_rect(current, W, H)
    view_h = size_now[0] if ORIENTATIONS[orientation][0][0] == 0 else size_now[1]
    (cx, cy), _ = crop_rect(plan.crop, W, H)
    m = ORIENTATIONS[orientation]
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    dx, dy = cx - centre[0], cy - centre[1]
    level = c * dx + s * dy, -s * dx + c * dy
    shown_y = m[1][0] * level[0] + m[1][1] * level[1]
    assert shown_y == pytest.approx((middle / size[1] - 0.5) * view_h, abs=0.1)

    after = render(stored, orientation, plan.crop)
    ax0, ay0, ax1, ay1 = marked_box(after)
    assert ax0 > 0 and ay0 > 0 and ax1 < after.shape[1] and ay1 < after.shape[0]


def edges_of(crop):
    return crop.left * W, crop.top * H, crop.right * W, crop.bottom * H


@pytest.mark.parametrize("box,middle", [((2500, 100, 3500, 600), 400),
                                        ((2500, 3400, 3500, 3900), 3600)])
def test_near_top_or_bottom_is_tightened(box, middle):
    plan = plan_crop(box, (W, H), (W, H), "AB", FULL, middle=middle)
    left, top, right, bottom = edges_of(plan.crop)
    assert (top + bottom) / 2 == pytest.approx(middle, abs=0.1)
    assert right - left == pytest.approx(ASPECT * 800, abs=0.1)  # not 1600, as asked
    assert plan.reasons == BOTH_SIDES + ["crop under 1920 px on its long side"]


def test_tightened_above_and_below_only_is_flagged():
    plan = plan_crop((2800, 60, 3200, 1060), (W, H), (W, H), "AB", FULL, middle=560)
    _, top, _, bottom = edges_of(plan.crop)
    assert (top, bottom) == pytest.approx((0, 1120), abs=0.1)
    assert plan.reasons == ["less than 10% space above", "less than 10% space below"]


def test_impossible_to_centre_is_off_centre_and_flagged():
    box = (1000, 10, 5000, 2000)
    plan = plan_crop(box, (W, H), (W, H), "AB", FULL, middle=100)
    left, top, right, bottom = edges_of(plan.crop)
    assert left <= box[0] and top <= box[1] and right >= box[2] and bottom >= box[3]
    assert (top + bottom) / 2 > 1000
    assert OFF_CENTRE in plan.reasons


def test_fin_and_gear_are_never_cut_off():
    rng = np.random.default_rng(3)
    for _ in range(300):
        bw, bh = rng.uniform(100, 4000), rng.uniform(50, 2000)
        x0, y0 = rng.uniform(5, W - 5 - bw), rng.uniform(5, H - 5 - bh)
        middle = y0 + rng.uniform(0, 1) * bh
        plan = plan_crop((x0, y0, x0 + bw, y0 + bh), (W, H), (W, H), "AB", FULL,
                         *rng.uniform(0, 1, 2), *rng.uniform(0, 1, 2), middle=middle,
                         aspect=rng.uniform(0.2, 5))
        if plan.crop is None:
            continue
        left, top, right, bottom = edges_of(plan.crop)
        assert left <= x0 + 0.5 and top <= y0 + 0.5
        assert right >= x0 + bw - 0.5 and bottom >= y0 + bh - 0.5
        assert_inside(plan.crop, W, H)
        if OFF_CENTRE not in plan.reasons:
            assert (top + bottom) / 2 == pytest.approx(middle, abs=0.1)


@pytest.mark.parametrize("orientation", ORIENTATIONS)
def test_left_and_right_are_as_displayed(orientation):
    w, h = visual_size(orientation, 600, 300)
    plan, after = run(orientation, mark=(2400, 1500, 2400 + w, 1500 + h), left=0.6, right=0.2)
    left, right, _, _ = margins(after)
    assert (left, right) == pytest.approx((0.6, 0.2), abs=0.01)
    assert not any("space on" in reason for reason in plan.reasons)


def test_extra_width_is_shared_equally():
    # tall aircraft: the ratio makes the crop wider than 0.2 and 0.6 ask for
    plan = plan_crop((2500, 1000, 3500, 3000), (W, H), (W, H), "AB", FULL, 0.2, 0.6)
    left, _, right, _ = edges_of(plan.crop)
    assert (right - 3500) - (2500 - left) == pytest.approx(0.4 * 1000, abs=0.1)
    assert plan.reasons == []


def test_different_up_and_down_keep_the_fuselage_centred():
    box, middle = (2500, 1800, 3500, 2100), 2000
    plan = plan_crop(box, (W, H), (W, H), "AB", FULL, 0, 0, 0.8, 0.1, middle=middle)
    _, top, _, bottom = edges_of(plan.crop)
    assert (top + bottom) / 2 == pytest.approx(middle, abs=0.1)
    assert box[1] - top == pytest.approx(0.8 * 300, abs=0.1)  # the larger one decides
    assert bottom - box[3] > 0.1 * 300


@pytest.mark.parametrize("left,right", [(0.6, 0.2), (0.6, 0)])
def test_a_tightened_crop_keeps_the_proportion(left, right):
    box = (2500, 100, 3500, 600)  # near the top, so centring the fuselage tightens it
    plan = plan_crop(box, (W, H), (W, H), "AB", FULL, left, right, middle=400)
    x0, _, x1, _ = edges_of(plan.crop)
    spare = (x1 - x0) - 1000
    assert x1 - x0 == pytest.approx(ASPECT * 800, abs=0.1)  # less than asked
    assert box[0] - x0 == pytest.approx(spare * left / (left + right), abs=0.1)
    assert x1 - box[2] == pytest.approx(spare * right / (left + right), abs=0.1)
    assert "less than 60% space on the left" in plan.reasons
    assert ("less than 20% space on the right" in plan.reasons) == bool(right)


# the crops of the version with one value for both sides and 10% above and below
@pytest.mark.parametrize("box,angle,margin,middle,expected", [
    ((2500, 1900, 3500, 2050), 0, 0.3, None, (0.366667, 0.38125, 0.633333, 0.60625)),
    ((100, 1850, 1600, 2150), 0, 0.3, None, (0.0, 0.33125, 0.399998, 0.66875)),
    ((2800, 60, 3200, 1060), 0, 0.3, 560, (0.334071, 0.0, 0.665929, 0.280002)),
    ((1000, 10, 5000, 2000), 0, 0.3, 100, (0.0, 0.0, 1.0, 0.84375)),
])
def test_equal_sides_give_the_same_crop_as_before(box, angle, margin, middle, expected):
    plan = plan_crop(box, (W, H), (W, H), "AB", Crop(0, 0, 1, 1, angle), margin, margin,
                     middle=middle)
    assert (plan.crop.left, plan.crop.top, plan.crop.right, plan.crop.bottom) == pytest.approx(
        expected, abs=1e-6)


def test_a_turned_crop_is_the_same_as_before():
    plan = plan_crop((2000, 1500, 2800, 1800), (4986, 2901), (W, H), "AB",
                     Crop(0.1, 0.1, 0.9, 0.9, 3.5), 0.5, 0.5, middle=1700)
    assert (plan.crop.left, plan.crop.top, plan.crop.right, plan.crop.bottom) == pytest.approx(
        (0.353473, 0.436329, 0.610505, 0.685349), abs=1e-6)


@pytest.mark.parametrize("orientation", ORIENTATIONS)
@pytest.mark.parametrize("angle", [0, 5])
@pytest.mark.parametrize("ratio", ["3:2", "1:1", "9:16"])
def test_other_ratios(orientation, angle, ratio):
    aspect = int(ratio.split(":")[0]) / int(ratio.split(":")[1])
    w, h = visual_size(orientation, 600, 300)
    plan, after = run(orientation, Crop(0.1, 0.1, 0.9, 0.85, angle),
                      (2400, 1500, 2400 + w, 1500 + h), aspect=aspect, ratio=ratio)
    assert plan.crop is not None, plan.reasons
    assert_inside(plan.crop, W, H)
    assert after.shape[1] / after.shape[0] == pytest.approx(aspect, rel=0.01)
    x0, y0, x1, y1 = marked_box(after)
    assert x0 > 0 and y0 > 0 and x1 < after.shape[1] and y1 < after.shape[0]


def test_an_upright_crop_is_judged_by_its_long_side():
    box = (2700, 1500, 3300, 2500)  # a crop about 1100 wide and 1900 to 2100 high
    plan = plan_crop(box, (W, H), (W, H), "AB", FULL, 0.4, 0.4, 0.45, 0.45,
                     aspect=9 / 16, ratio="9:16")
    left, top, right, bottom = edges_of(plan.crop)
    assert right - left < 1920 <= bottom - top
    assert not any("1920" in reason for reason in plan.reasons)


def test_cannot_fit_names_the_ratio():
    plan = plan_crop((100, 1500, 5900, 2500), (W, H), (W, H), "AB", FULL,
                     aspect=1.0, ratio="1:1")
    assert plan.crop is None and plan.reasons == ["aircraft cannot fit whole in 1:1"]
