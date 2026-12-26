"""Measure the brightness curves of Lightroom's Lens Vignetting sliders.

usage: calibrate.py RENDERS.tsv RESULT.tsv [TABLE.json]

RENDERS columns: image path, VignetteAmount, VignetteMidpoint,
                 CropLeft, CropTop, CropRight, CropBottom (never rotated)
RESULT columns:  ok, corner gain in EV at Amount 100 / Midpoint 50,
                 crop check (pass|fail), max deviation in EV, table path
            or:  error, message
Gains are log2 of linear luminance relative to the Amount 0 render with the same
crop. Radius 0 is the centre of the uncropped frame and 1 its corner.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

NODES = np.linspace(0, 1, 41)
BINS = 400
SMOOTHING = 1.0          # keeps sparse nodes (centre, corner) on the trend
CHECK_MIN_PIXELS = 50    # bins smaller than this are too noisy for the crop check
MIN_EFFECT = 0.05        # EV
CROP_TOLERANCE = 0.05    # EV
CLIPPED_FRACTION = 1e-4
FULL = (0.0, 0.0, 1.0, 1.0)

_VALUES = np.arange(256) / 255
LINEAR = np.where(_VALUES <= 0.04045, _VALUES / 12.92, ((_VALUES + 0.055) / 1.055) ** 2.4)


class CalibrationError(Exception):
    pass


def load(path):
    """Linear luminance of a render."""
    with Image.open(path) as opened:
        pixels = np.asarray(opened.convert("RGB"))
    clipped = ((pixels >= 254) | (pixels <= 1)).any(axis=2).mean()
    if clipped > CLIPPED_FRACTION:
        raise CalibrationError(f"{clipped:.1%} of a render is clipped")
    return LINEAR[pixels] @ (0.2126, 0.7152, 0.0722)


def radial_gain(render, reference, crop, frame):
    """Per radius bin: (mean radius, gain in EV, pixel count)."""
    if render.shape != reference.shape:
        raise CalibrationError("renders of the same crop differ in size")
    left, top, right, bottom = crop
    height, width = render.shape
    x = (left + (right - left) * (np.arange(width) + 0.5) / width - 0.5) * frame[0]
    y = (top + (bottom - top) * (np.arange(height) + 0.5) / height - 0.5) * frame[1]
    radius = (np.hypot(x[None, :], y[:, None]) / np.hypot(*frame) * 2).ravel()
    index = np.minimum((radius * BINS).astype(int), BINS - 1)
    count = np.bincount(index, minlength=BINS)
    used = count > 0

    def total(values):
        return np.bincount(index, values.ravel(), minlength=BINS)[used]

    return (total(radius) / count[used],
            np.log2(total(render) / total(reference)), count[used])


def fit_curve(radius, gain, count):
    """Gain at NODES: a weighted, lightly smoothed piecewise linear fit."""
    n = len(NODES)
    position = np.clip(radius, 0, 1) * (n - 1)
    node = np.minimum(position.astype(int), n - 2)
    part = position - node
    basis = np.zeros((len(radius), n))
    rows = np.arange(len(radius))
    basis[rows, node] = 1 - part
    basis[rows, node + 1] = part
    weight = np.sqrt(count)
    smooth = SMOOTHING * np.diff(np.eye(n), 2, axis=0)
    a = np.vstack([basis * weight[:, None], smooth])
    b = np.concatenate([gain * weight, np.zeros(len(smooth))])
    return np.linalg.lstsq(a, b, rcond=None)[0]


def measure(rows):
    """The table and crop check for the rows of RENDERS."""
    renders = []
    for row in rows:
        crop = tuple(float(v) for v in row[3:7])
        renders.append((int(row[1]), int(row[2]), crop, load(row[0])))
    references = {crop: image for amount, _, crop, image in renders if amount == 0}
    height, width = references[FULL].shape
    frame = (width, height)

    curves, cropped = {}, []
    for amount, midpoint, crop, image in renders:
        if amount == 0:
            continue
        measured = radial_gain(image, references[crop], crop, frame)
        if crop == FULL:
            curves[amount, midpoint] = fit_curve(*measured)
        else:
            cropped.append((amount, midpoint, measured))

    amounts = sorted({0} | {a for a, _ in curves})
    midpoints = sorted({m for _, m in curves})
    zero = np.zeros(len(NODES))
    gain = np.array([[curves[a, m] if a else zero for m in midpoints] for a in amounts])

    strongest = gain[amounts.index(100)]
    if np.abs(strongest[:, -1]).max() < MIN_EFFECT:
        raise CalibrationError("Amount 100 had no measurable effect at the corner")
    if np.ptp(strongest, axis=0).max() < MIN_EFFECT:
        raise CalibrationError("Midpoint had no measurable effect")

    deviation = 0.0
    for amount, midpoint, (radius, measured, count) in cropped:
        predicted = np.interp(radius, NODES, curves[amount, midpoint])
        difference = np.abs(measured - predicted)[count >= CHECK_MIN_PIXELS]
        deviation = max(deviation, float(difference.max()))
    if not cropped:
        raise CalibrationError("there is no cropped render")

    return {
        "version": 1,
        "radius": NODES.round(5).tolist(),
        "amounts": amounts,
        "midpoints": midpoints,
        "gain": gain.round(5).tolist(),
        "crop_check": {"max_deviation_ev": round(deviation, 5),
                       "passed": deviation <= CROP_TOLERANCE},
    }


def write_text(path, text):
    with open(f"{path}.part", "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    os.replace(f"{path}.part", path)


def main(argv):
    job_path, result_path = argv[0], argv[1]
    table_path = argv[2] if len(argv) > 2 else Path(__file__).with_name("vignette_response.json")
    with open(job_path, encoding="utf-8-sig") as job:
        rows = [line.rstrip("\r\n").split("\t") for line in job if line.strip()]
    try:
        table = measure(rows)
    except CalibrationError as error:
        print(f"calibration failed: {error}", file=sys.stderr)
        write_text(result_path, f"error\t{error}.\n")
        return
    write_text(table_path, json.dumps(table))

    check = table["crop_check"]
    corner = table["gain"][table["amounts"].index(100)][table["midpoints"].index(50)][-1]
    verdict = "pass" if check["passed"] else "fail"
    deviation = f"{check['max_deviation_ev']:.3f}"
    print(f"corner gain {corner:+.3f} EV, crop check {verdict} ({deviation} EV)", flush=True)
    write_text(result_path, "\t".join(
        ["ok", f"{corner:+.2f}", verdict, deviation, str(table_path)]) + "\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    main(sys.argv[1:])
