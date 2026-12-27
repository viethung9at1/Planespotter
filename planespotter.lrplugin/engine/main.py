"""Detect aircraft and plan crops.

usage: main.py JOB.tsv RESULT.tsv [--cpu]

JOB columns:    id, image path, orientation, width, height,
                CropLeft, CropTop, CropRight, CropBottom, CropAngle,
                margin (optional: space on each side, x aircraft length),
                straightened (optional: 1 = may have empty white corners)
RESULT columns: id, action (crop|keep), CropLeft, CropTop, CropRight,
                CropBottom, CropAngle, review reasons (empty = none)
Both are UTF-8, tab separated, with "." as the decimal mark.
"""
import os
import sys
import time

from PIL import Image, ImageOps

import fuselage
from blank import visible_area
from detect import SURE_SCORE, Detector
from fuselage import Outliner
from geometry import MARGIN, Crop, Plan, plan_crop

BIG_TURN = 3.0     # degrees; straightening by more than this is flagged
SECOND_SIZE = 0.5  # a second aircraft at least this big (x main) is flagged


def process(detector, outliner, fields):
    path, orientation = fields[0], fields[1]
    dimensions = (float(fields[2]), float(fields[3]))
    crop = Crop(*(float(v) for v in fields[4:9]))
    margin = float(fields[9]) if len(fields) > 9 else MARGIN
    straightened = len(fields) > 10 and fields[10] == "1"
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    found = detector.detect(image)
    if not found:
        return Plan(reasons=["no aircraft found"])
    score, box = found[0]
    limits, turned = visible_area(image) if straightened else ((), 0.0)
    outline = outliner.outline(image, box)
    middle = None
    if outline:
        mask, (_, top, _, bottom) = outline
        middle = top + fuselage.middle(mask) * (bottom - top) / mask.shape[0]
    plan = plan_crop(box, image.size, dimensions, orientation, crop, margin, limits,
                     middle)
    if not outline:
        plan.reasons.append("fuselage not found")
    if turned > BIG_TURN:
        plan.reasons.append("turned more than 3 degrees")

    def length(b):
        return max(b[2] - b[0], b[3] - b[1])

    if score < SURE_SCORE:
        plan.reasons.append("low confidence")
    if any(length(b) >= SECOND_SIZE * length(box) for _, b in found[1:]):
        plan.reasons.append("several aircraft")
    return plan


def result_line(photo_id, plan):
    if plan.crop is None:
        values = ["keep"] + [""] * 5
    else:
        c = plan.crop
        values = ["crop"] + [f"{v:.10f}" for v in (c.left, c.top, c.right, c.bottom, c.angle)]
    return "\t".join([photo_id] + values + ["; ".join(plan.reasons)])


def main(argv):
    job_path, result_path = argv[0], argv[1]
    with open(job_path, encoding="utf-8-sig") as job:
        rows = [line.rstrip("\r\n").split("\t") for line in job if line.strip()]
    detector = Detector(gpu="--cpu" not in argv)
    print(f"Detector running on {detector.device}", flush=True)
    outliner = Outliner(gpu="--cpu" not in argv)
    print(f"Outline model running on {outliner.device}", flush=True)
    lines = []
    for row in rows:
        started = time.perf_counter()
        try:
            plan = process(detector, outliner, row[1:])
        except Exception as error:  # one bad photo must not stop the batch
            print(f"photo {row[0]}: {error!r}", file=sys.stderr)
            plan = Plan(reasons=["could not be analysed"])
        lines.append(result_line(row[0], plan))
        print(f"photo {row[0]}: {time.perf_counter() - started:.2f} s "
              f"{'crop' if plan.crop else 'keep'} {plan.reasons}", flush=True)
    with open(result_path + ".part", "w", encoding="utf-8", newline="\n") as out:
        out.write("".join(line + "\n" for line in lines))
    os.replace(result_path + ".part", result_path)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    main(sys.argv[1:])
