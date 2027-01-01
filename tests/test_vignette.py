import numpy as np
import pytest

import vignette
from geometry import ORIENTATIONS, Crop, corners
from synthetic import H, TABLE, W, analyse, even, lens, scene, slider, table_data


def corner_error(sample, reading, falloff):
    """EV left at the largest visible radius after applying the chosen sliders."""
    r = sample.visible
    return float(TABLE.gain(r, reading.amount, reading.midpoint)[0] + falloff(np.array(r)))


@pytest.mark.parametrize("falloff", [
    lens(30), lens(60, 25), lens(45, 80),
    lambda r: -(0.3 * r ** 2 + 0.4 * r ** 4),  # not a shape the slider has
])
def test_recovers_darkening_with_slope_noise_aircraft_and_cloud(falloff):
    sample, reading = analyse(falloff=falloff, gradient=0.4, slope=0.15,
                              clouds=5, aircraft=True)
    assert abs(corner_error(sample, reading, falloff)) < 0.05
    assert reading.darkness == pytest.approx(-falloff(np.array(sample.visible)), abs=0.05)
    assert not reading.uneven


def test_strong_natural_gradient_on_an_even_lens_needs_nothing():
    _, reading = analyse(falloff=even, gradient=1.2, slope=0.3)
    assert abs(reading.darkness) < 0.04


@pytest.mark.parametrize("orientation", ORIENTATIONS)
@pytest.mark.parametrize("crop", [Crop(0.2, 0.05, 0.95, 0.8, 0), Crop(0.1, 0.15, 0.8, 0.9, 6)])
def test_every_orientation_with_a_rotated_or_off_centre_crop(orientation, crop):
    sample, reading = analyse(falloff=lens(60), orientation=orientation, crop=crop,
                              gradient=0.25)
    far = max(np.hypot(x - W / 2, y - H / 2) for x, y in corners(crop, W, H))
    assert sample.visible == pytest.approx(far / np.hypot(W / 2, H / 2), abs=0.005)
    assert abs(corner_error(sample, reading, lens(60))) < 0.05


def test_radius_of_each_block_matches_the_stored_frame():
    """Paint the stored radius into an image and read it back through the export."""
    y, x = np.mgrid[0:H, 0:W] + 0.5
    stored = np.rint(np.hypot(x - W / 2, y - H / 2) / np.hypot(W / 2, H / 2) * 200 + 20)
    from test_geometry import render, visual_size
    for orientation in ORIENTATIONS:
        crop = Crop(0.1, 0.2, 0.7, 0.9, -5)
        shown = render(stored.astype(np.uint8), orientation, crop)
        sample = vignette.prepare(np.repeat(shown[..., None], 3, axis=2), [],
                                  visual_size(orientation, W, H), orientation, crop,
                                  sky=np.ones(vignette.blocks(
                                      np.repeat(shown[..., None], 3, axis=2))[0].shape, bool))
        linear = 2 ** sample.ev
        painted = np.where(linear <= 0.0031308, 12.92 * linear,
                           1.055 * linear ** (1 / 2.4) - 0.055) * 255
        assert np.abs((painted - 20) / 200 - sample.radius).max() < 0.01, orientation


def test_adds_to_sliders_that_are_already_set():
    sample, reading = analyse(amount=30, falloff=lens(60))
    assert abs(corner_error(sample, reading, lens(60))) < 0.05
    assert reading.darkness == pytest.approx(slider(sample.visible, 30, 50), abs=0.05)


def test_over_corrected_is_negative():
    _, reading = analyse(amount=70, falloff=lens(30))
    assert reading.darkness < -0.4 and reading.amount < 45


def test_more_than_the_slider_can_do():
    _, reading = analyse(falloff=lambda r: -1.7 * r ** 3)
    assert reading.amount == 100 and reading.darkness > 1.45


def test_a_table_that_is_15_percent_off():
    table = vignette.Table(table_data(strength=1.19, power=2.2))
    sample, reading = analyse(falloff=lens(50), table=table)
    assert reading.darkness == pytest.approx(0.7, abs=0.07)


@pytest.mark.parametrize("sky", [
    (0, 0, 0.2, 0.15),       # tiny patch
    (0.3, 0.25, 0.7, 0.75),  # middle only: no corner visible
    (0, 0, 0.3, 1),          # one side only, too little to pin it down
])
def test_not_enough_sky(sky):
    with pytest.raises(vignette.NoSky):
        analyse(sky=sky)


def test_sky_on_top_is_enough():
    sample, reading = analyse(sky=(0, 0, 1, 0.55), falloff=lens(50))
    assert abs(corner_error(sample, reading, lens(50))) < 0.07


def test_one_dark_corner_is_uneven():
    y, x = np.mgrid[0:H, 0:W]

    def one_corner(r):
        return lens(40)(r) - 0.45 * np.exp(-(((W - x) / 250) ** 2 + (y / 200) ** 2))

    _, reading = analyse(falloff=one_corner)
    assert reading.uneven


@pytest.mark.parametrize("args,reason", [
    (((900, 600), "", Crop(0, 0, 1, 1)), "orientation unknown"),
    (((900, 600), "AB", Crop(0, 0, 1, 0.5)), "photo size does not match its crop settings"),
])
def test_unusable(args, reason):
    pixels, _ = scene()
    with pytest.raises(vignette.Unusable, match=reason):
        vignette.prepare(pixels, [], *args)


def test_reused_sky_mask_drops_newly_clipped_blocks():
    pixels, _ = scene()
    first = vignette.prepare(pixels, [], (W, H), "AB", Crop(0, 0, 1, 1))
    pixels = pixels.copy()
    pixels[:100, :100] = 255
    again = vignette.prepare(pixels, [], (W, H), "AB", Crop(0, 0, 1, 1), sky=first.mask)
    assert 0 < first.mask.sum() - again.mask.sum() < 250


def guess(falloff=even, orientation="AB", crop=Crop(0, 0, 1, 1, 0), **kwargs):
    pixels, _ = scene(falloff=falloff, orientation=orientation, crop=crop, busy=True, **kwargs)
    from test_geometry import visual_size
    return vignette.estimate(pixels, TABLE, visual_size(orientation, W, H), orientation,
                             crop, 0.07)


@pytest.mark.parametrize("orientation,crop", [("AB", Crop(0, 0, 1, 1, 0)),
                                              ("BC", Crop(0.1, 0.05, 0.95, 0.9, 4))])
def test_estimates_dark_corners_of_a_busy_photo(orientation, crop):
    assert guess(lens(25), orientation, crop) == pytest.approx(25, abs=5)


def test_a_busy_even_photo_is_estimated_at_nothing():
    assert guess() == 0


def test_the_estimate_stops_at_40():
    assert guess(lens(90)) == 40


def test_three_dark_corners_are_not_enough():
    y, x = np.mgrid[0:H, 0:W]
    assert guess(lambda r: np.where((x > W / 2) & (y < H / 2), 0, lens(30)(r))) == 0


def test_brighter_corners_are_not_darkened():
    assert guess(lambda r: 0.5 * r ** 2) == 0


def test_a_clipped_photo_cannot_be_estimated():
    with pytest.raises(vignette.NoSky):
        vignette.estimate(np.full((H, W, 3), 255, np.uint8), TABLE, (W, H), "AB",
                          Crop(0, 0, 1, 1, 0))


ACROSS = (0, 0.4, 1, 0.6)  # an aircraft from edge to edge, as in a tight crop


def test_sky_on_both_sides_of_an_aircraft_is_used():
    sample, reading = analyse(aircraft=ACROSS, falloff=lens(50))
    assert sample.y.min() < -0.3 and sample.y.max() > 0.3
    one_part = vignette.largest_region(np.zeros(sample.mask.shape), sample.mask)
    assert one_part.sum() < 0.6 * sample.mask.sum()  # all that was used before
    assert abs(corner_error(sample, reading, lens(50))) < 0.05


def test_a_much_brighter_half_is_not_joined():
    sample, _ = analyse(aircraft=ACROSS, gradient=1.2)
    assert np.ptp(np.sign(sample.y)) == 0


def striped(boxes):
    """The mask for a plain picture with a textured stripe across it."""
    pixels = np.full((H, W, 3), (120, 160, 205), np.uint8)
    noise = np.random.default_rng(1).integers(20, 230, (100, W, 1))
    pixels[300:400] = noise
    return vignette.prepare(pixels, boxes, (W, H), "AB", Crop(0, 0, 1, 1, 0))


@pytest.mark.parametrize("boxes,joined", [
    ([], False),                                              # no aircraft: sky and water
    ([(100, 50, 200, 100), (100, 450, 200, 500)], False),     # one aircraft in each part
    ([(100, 280, 200, 420)], True),                           # one between them
])
def test_parts_are_joined_only_across_the_same_aircraft(boxes, joined):
    sample = striped(boxes)
    assert (sample.y.min() < 0 and sample.y.max() > 0.2) == joined
