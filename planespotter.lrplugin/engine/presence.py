"""Choose Texture, Clarity and Dehaze for each photo from what the aircraft looks like.

usage: presence.py JOB.tsv RESULT.tsv [--cpu]

JOB columns:    id, image path, highest Texture, highest Clarity, highest Dehaze (0..100;
                0 = that slider is left alone)
RESULT columns: id, action (set|keep), Texture, Clarity, Dehaze (integers; 0 for keep),
                reason (empty for set)
Both are UTF-8, tab separated.
"""
import math
import os
import sys
import time
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

import vignette
from detect import SURE_SCORE, Detector

# Thresholds: estimates, tuned on synthetic images only. (from, to) of each ramp 0..1.
VEIL = (25, 80)          # darkest parts inside the box (8-bit luma); grey darks mean haze
DARKEST = 0.3            # percentile; windows and tyres can cover under 1% of the box
CONTRAST = (90, 200)     # 98th minus 2nd percentile inside the box
NOISE = (1.5, 5.0)       # fine grain in smooth areas
LENGTH = (300, 1000)     # aircraft length in export px
UNKNOWN_NOISE = 0.5      # ramp value when there is no smooth area to measure
CLARITY_BASE = 0.3       # share of the Clarity limit that even a contrasty aircraft gets
HAZE_DAMPING = 0.5       # Clarity and Dehaze add up
NOISE_DAMPING = 0.5
MIN_BLOCKS = 20          # fewer usable blocks say nothing about the noise
NOISE_PERCENTILE = 25    # the smoother blocks, so that clouds and buildings do not count


@dataclass
class Measurement:
    veil: float
    contrast: float
    noise: "float | None"
    length: float


def clip_box(box, width, height):
    """The box in whole pixels inside the image."""
    x0, y0 = max(0, math.floor(box[0])), max(0, math.floor(box[1]))
    x1, y1 = min(width, math.ceil(box[2])), min(height, math.ceil(box[3]))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("the aircraft box is outside the image")
    return x0, y0, x1, y1


def fine_residual(luma):
    """Luma minus its 3x3 mean: grain, without gradients."""
    padded = np.pad(luma, 1, mode="edge")
    rows = padded[:-2] + padded[1:-1] + padded[2:]
    return luma - (rows[:, :-2] + rows[:, 1:-1] + rows[:, 2:]) / 9


def fine_noise(pixels, luma, box):
    """Grain of the smoother areas beside the aircraft; None if there are too few."""
    # Not the "textured" flag: it would reject a grainy sky, which is what we look for.
    _, unclipped, _, rows, cols = vignette.blocks(pixels)
    x0, y0, x1, y1 = box
    hit_x = (cols[1:] > x0) & (cols[:-1] < x1)
    hit_y = (rows[1:] > y0) & (rows[:-1] < y1)
    usable = unclipped & ~np.outer(hit_y, hit_x)
    if usable.sum() < MIN_BLOCKS:
        return None
    count = np.outer(np.diff(rows), np.diff(cols))

    def mean(values):
        total = np.add.reduceat(values, rows[:-1], axis=0, dtype=np.float64)
        return np.add.reduceat(total, cols[:-1], axis=1) / count

    residual = fine_residual(luma)
    deviation = np.sqrt(np.maximum(mean(residual ** 2) - mean(residual) ** 2, 0))
    return float(np.percentile(deviation[usable], NOISE_PERCENTILE))


def measure(pixels, box):
    """Measure an export (uint8, height x width x 3) with the aircraft box in its px."""
    height, width = pixels.shape[:2]
    x0, y0, x1, y1 = box = clip_box(box, width, height)
    luma = (pixels @ vignette.WEIGHTS).astype(np.float32)
    darkest, dark, bright = np.percentile(luma[y0:y1, x0:x1], (DARKEST, 2, 98))
    return Measurement(float(darkest), float(bright - dark), fine_noise(pixels, luma, box),
                       float(max(x1 - x0, y1 - y0)))


def ramp(value, limits):
    low, high = limits
    return min(max((value - low) / (high - low), 0.0), 1.0)


def amounts(measurement, limits):
    """(Texture, Clarity, Dehaze) from the highest amounts allowed, in that order."""
    haze = ramp(measurement.veil, VEIL)
    flat = 1 - ramp(measurement.contrast, CONTRAST)
    noise = UNKNOWN_NOISE if measurement.noise is None else ramp(measurement.noise, NOISE)
    size = ramp(measurement.length, LENGTH)
    damping = HAZE_DAMPING * haze if limits[2] > 0 else 0  # nothing to add up without Dehaze
    shares = ((1 - noise) * size,
              (CLARITY_BASE + (1 - CLARITY_BASE) * flat)
              * (1 - damping) * (1 - NOISE_DAMPING * noise),
              haze)
    return tuple(min(max(math.floor(limit * share + 0.5), 0), limit)
                 for limit, share in zip(limits, shares))


def process(detector, fields):
    """(amounts, measurement, reason); amounts is None if the photo is left alone."""
    path = fields[0]
    limits = tuple(int(v) for v in fields[1:4])
    if len(limits) != 3:
        raise ValueError("incomplete job row")
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    found = detector.detect(image)
    if not found or found[0][0] < SURE_SCORE:
        return None, None, "no sure aircraft found"
    measurement = measure(np.asarray(image), found[0][1])
    return amounts(measurement, limits), measurement, ""


def result_line(photo_id, chosen, reason):
    action = "keep" if chosen is None else "set"
    return "\t".join([photo_id, action] + [str(v) for v in chosen or (0, 0, 0)] + [reason])


def describe(chosen, measurement, reason):
    if chosen is None:
        return f"keep, {reason}"
    noise = "unknown" if measurement.noise is None else f"{measurement.noise:.2f}"
    return (f"veil {measurement.veil:.1f}, contrast {measurement.contrast:.1f}, "
            f"noise {noise}, length {measurement.length:.0f} px -> "
            f"Texture {chosen[0]}, Clarity {chosen[1]}, Dehaze {chosen[2]}")


def main(argv):
    job_path, result_path = argv[0], argv[1]
    with open(job_path, encoding="utf-8-sig") as job:
        rows = [line.rstrip("\r\n").split("\t") for line in job if line.strip()]
    detector = Detector(gpu="--cpu" not in argv)
    print(f"Detector running on {detector.device}", flush=True)
    lines = []
    for row in rows:
        started = time.perf_counter()
        try:
            chosen, measurement, reason = process(detector, row[1:])
        except Exception as error:  # one bad photo must not stop the batch
            print(f"photo {row[0]}: {error!r}", file=sys.stderr)
            chosen, measurement, reason = None, None, "could not be analysed"
        lines.append(result_line(row[0], chosen, reason))
        print(f"photo {row[0]}: {time.perf_counter() - started:.2f} s "
              f"{describe(chosen, measurement, reason)}", flush=True)
    with open(result_path + ".part", "w", encoding="utf-8", newline="\n") as out:
        out.write("".join(line + "\n" for line in lines))
    os.replace(result_path + ".part", result_path)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    main(sys.argv[1:])
