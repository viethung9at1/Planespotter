"""Detect aircraft and plan crops.

usage: main.py JOB.tsv RESULT.tsv [--cpu]

JOB columns:    id, image path, orientation, width, height,
                CropLeft, CropTop, CropRight, CropBottom, CropAngle,
                and, all optional:
                left, right (space on each side as displayed, x aircraft length),
                up, down (least space above and below, x aircraft height),
                straightened (1 = may have empty white corners),
                several aircraft (flag = crop and flag (default), ignore = crop,
                skip = do not crop), ratio "W:H" (default 16:9)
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
from geometry import MARGIN, VERTICAL_MARGIN, Crop, Plan, plan_crop

BIG_TURN = 3.0     # degrees; straightening by more than this is flagged
SECOND_SIZE = 0.5  # a second aircraft at least this big (x main) counts as several


def process(detector, outliner, fields):
    path, orientation = fields[0], fields[1]
    dimensions = (float(fields[2]), float(fields[3]))
    crop = Crop(*(float(v) for v in fields[4:9]))
    defaults = [MARGIN, MARGIN, VERTICAL_MARGIN, VERTICAL_MARGIN, "0", "flag", "16:9"]
    options = fields[9:16] + defaults[len(fields[9:16]):]
    left, right, up, down = (float(v) for v in options[:4])
    straightened, several, ratio = options[4] == "1", options[5], options[6]
    ratio_width, ratio_height = (float(v) for v in ratio.split(":"))
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    found = detector.detect(image)
    if not found:
        return Plan(reasons=["no aircraft found"])
    score, box = found[0]

    def length(b):
        return max(b[2] - b[0], b[3] - b[1])

    crowded = any(length(b) >= SECOND_SIZE * length(box) for _, b in found[1:])
    if crowded and several == "skip":
        return Plan(reasons=["several aircraft"])
    limits, turned = visible_area(image) if straightened else ((), 0.0)
    outline = outliner.outline(image, box)
    middle = None
    if outline:
        mask, (_, top, _, bottom) = outline
        middle = top + fuselage.middle(mask) * (bottom - top) / mask.shape[0]
    plan = plan_crop(box, image.size, dimensions, orientation, crop, left, right, up, down,
                     limits, middle, ratio_width / ratio_height, ratio)
    if not outline:
        plan.reasons.append("fuselage not found")
    if turned > BIG_TURN:
        plan.reasons.append("turned more than 3 degrees")
    if score < SURE_SCORE:
        plan.reasons.append("low confidence")
    if crowded and several != "ignore":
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
