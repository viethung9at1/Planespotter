"""Read the registrations on the aircraft in each photo and look up their types.

usage: identify.py JOB.tsv RESULT.tsv [--cpu]

JOB columns:    id, image path (empty if the registration is known), known registration,
                online (1 = may search online)
RESULT columns: id, status (found|review|none; none = no aircraft), registration,
                type code, type name, reason, main (1 = read on the main aircraft)
A photo with several registrations read has one "found" row for each. Its reason is empty,
or says why something is still to be checked: why the main (largest) aircraft was not read,
on every row, or why one of several registrations on it got no type.
A "review" row can have a registration without a type: one read surely that is not in the
database (reason "registration not in the database"), or one with several types.
Both are UTF-8, tab separated.

The matching thresholds are at the top of registry.py, those for reading in ocr.py.
"""
import os
import sys
import time
from dataclasses import replace
from functools import partial

import numpy as np
from PIL import Image, ImageOps

import registry
from detect import Detector
from fuselage import Outliner
from ocr import VARIANTS, Reader
from online import Online

NO_AIRCRAFT = "no aircraft found"
FAILED = "could not be analysed"
SMALLEST_OTHER = 400  # px, long side; lettering on smaller further aircraft is not legible


class Models:
    """The aircraft and text models, loaded only when a photo has to be read."""

    def __init__(self, gpu, settle=None):
        self.detector = Detector(gpu=gpu)
        print(f"Detector running on {self.detector.device}", flush=True)
        self.outliner = Outliner(gpu=gpu)
        print(f"Outline model running on {self.outliner.device}", flush=True)
        self.reader = Reader()
        self.reader.settle = settle  # for lines that stay weak, see Reader

    def read(self, path):
        """The [(text, score)] on each aircraft, the main (largest) one first; None if
        there is no aircraft. Further aircraft that cannot be read are left out."""
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
        found = self.detector.detect(image)
        if not found:
            return None
        aircraft = [self._read(image, found[0][1], True)]
        for _, box in found[1:]:
            if max(box[2] - box[0], box[3] - box[1]) < SMALLEST_OTHER:
                continue
            try:  # one of these must not lose what was read on the main one
                readings = self._read(image, self.detector.tighten(image, box), False)
            except Exception as error:
                print(f"{path}: another aircraft: {error!r}", file=sys.stderr)
                continue
            if readings is not None:
                aircraft.append(readings)
        return aircraft

    def _read(self, image, box, main):
        """The text on one aircraft; None if a further one has no outline."""
        outline = self.outliner.outline(image, box)
        if outline:
            mask, region = outline
        elif main:  # the box will do
            region = (max(0, int(box[0])), max(0, int(box[1])),
                      min(image.width, int(box[2]) + 1), min(image.height, int(box[3]) + 1))
            mask = np.ones((64, 64), bool)
        else:  # its box could hold a neighbour's lettering
            return None
        return self.reader.read(image, mask, region)


def combine(aircraft):
    """(status, [(Match, read on the main aircraft)]) from the matches on each aircraft,
    the main one first. Each registration counts once."""
    found = {}  # registration: (Match, on the main aircraft)
    for index, results in enumerate(aircraft):
        for result in results:
            if result.status == "found":
                found.setdefault(result.registration, (result, index == 0))
    main = aircraft[0]
    if not found:
        return "review", [(main[0], False)]
    # still to be checked: the main aircraft, or a registration on it without a type
    reason = next((result.reason for result in main if result.status != "found"), "")
    return "found", [(replace(result, reason=reason), on_main)
                     for result, on_main in found.values()]


def process(database, models, online, path, registration):
    """(status, [(Match, main)], the readings of each aircraft)."""
    if registration:
        result = registry.known(database, registration, online)
        return result.status, [(result, False)], []
    readings = models.read(path)
    if readings is None:
        return "none", [], []
    aircraft = []
    for index, texts in enumerate(readings):
        try:
            aircraft.append(registry.matches(database, texts, online))
        except Exception as error:
            if index == 0:
                raise
            print(f"{path}: another aircraft: {error!r}", file=sys.stderr)
    return (*combine(aircraft), readings)


def result_lines(photo_id, status, results):
    if status == "none":
        rows = [["", "", "", NO_AIRCRAFT, "0"]]
    elif not results:
        rows = [["", "", "", FAILED, "0"]]
    else:
        rows = [[r.registration, r.type, r.name, r.reason, "1" if main else "0"]
                for r, main in results]
    return ["\t".join([photo_id, status] + [" ".join(v.split()) for v in row]) for row in rows]


def describe(status, results, readings):
    text = status
    for result, main in results:
        text += " [" + " ".join(v for v in (result.registration, result.type, result.reason) if v)
        text += (", main" if main else "") + "]"
    for number, texts in enumerate(readings, 1):
        if texts:
            text += f" (aircraft {number} read: " + ", ".join(
                f"{t!r} {s:.2f}"
                + "".join(f" {n}/{len(VARIANTS)}" for n in agreed if n is not None)
                for t, s, *agreed in texts) + ")"
    return text


def main(argv):
    job_path, result_path = argv[0], argv[1]
    with open(job_path, encoding="utf-8-sig") as job:
        rows = [line.rstrip("\r\n").split("\t") for line in job if line.strip()]
    rows = [(row + [""] * 4)[:4] for row in rows]
    database = registry.Registry()
    models = None
    if any(row[1] for row in rows):
        models = Models("--cpu" not in argv, partial(registry.settle, database))
    online = Online() if any(row[3] == "1" for row in rows) else None
    lines = []
    for photo_id, path, registration, search in rows:
        started = time.perf_counter()
        try:
            status, results, readings = process(database, models,
                                                online if search == "1" else None,
                                                path, registration)
        except Exception as error:  # one bad photo must not stop the batch
            print(f"photo {photo_id}: {error!r}", file=sys.stderr)
            status, results, readings = "review", [], []
        lines += result_lines(photo_id, status, results)
        print(f"photo {photo_id}: {time.perf_counter() - started:.2f} s "
              f"{describe(status, results, readings)}", flush=True)
    with open(result_path + ".part", "w", encoding="utf-8", newline="\n") as out:
        out.write("".join(line + "\n" for line in lines))
    os.replace(result_path + ".part", result_path)
    database.close()
    if online:
        online.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    main(sys.argv[1:])
