"""Give a photo without a registration that of a similar photo taken at nearly the same time.

usage: similar.py JOB.tsv RESULT.tsv [--cpu]

JOB columns:    id, image path, capture time (seconds), camera (any text), registration
                (empty = the photo wants one), similarity needed (0..100), seconds before,
                seconds after (how long before and after a photo with a registration)
RESULT columns, for the photos that want one: id, status (found|review), id of the photo it
                comes from, similarity (0..100, of the weakest link on the way there),
                reason (empty: keep the reason that the photo had)
Both are UTF-8, tab separated, with "." as the decimal mark.

Similarity compares the aircraft only (DINOv2 Small on the cut-out aircraft). Two photos taken
within a few seconds of each other need less of it (QUICK and QUICK_SLACK).
"""
import heapq
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from detect import MEAN, Detector, Model
from fuselage import Outliner
from registry import normalise

MODEL = Path(__file__).parent / "models" / "dinov2-small.onnx"
SIZE = 224
MARGIN = 0.05  # space around the aircraft's box, x its long side
BACKGROUND = tuple(int(round(float(v) * 255)) for v in MEAN)  # nothing, to the model
SEVERAL = "similar to several registrations"
QUICK = 5         # seconds; photos this close in time very likely show the same aircraft
QUICK_SLACK = 10  # so their similarity may be this much under the limit


@dataclass(frozen=True)
class Photo:
    id: str
    time: float
    camera: str
    registration: str  # empty: wants one


def links(source, members, similarity, limit):
    """{id: (weakest link on the best path, photo)} for the members that a chain of
    similar photos joins to the source (the widest path). A link needs `limit`, or
    QUICK_SLACK less between photos at most QUICK seconds apart."""
    best = {}
    queue = [(-100.0, 0, source)]  # (-weakest link so far, order of adding, photo)
    order = 0
    while queue:
        strength, _, photo = heapq.heappop(queue)
        strength = -strength
        if photo is not source:
            if photo.id in best:
                continue
            best[photo.id] = (strength, photo)
        for other in members:
            if other is photo or other.id in best:
                continue
            link = similarity(photo, other)
            quick = abs(other.time - photo.time) <= QUICK
            if link >= (limit - QUICK_SLACK if quick else limit):
                order += 1
                heapq.heappush(queue, (-min(strength, link), order, other))
    return best


def decide(photos, similarity, limit, before, after):
    """{id of a photo that wants a registration: (source Photo or None, similarity,
    reason)}. `similarity(a, b)` is 0..100.

    Only photos of the source's camera taken up to `before` seconds before the source and
    `after` seconds after it take part, so a chain cannot run on. Sources are never links.
    """
    wanted = [p for p in photos if not p.registration]
    claims = {p.id: {} for p in wanted}  # id: {registration: (rank, source)}
    for source in (p for p in photos if p.registration):
        def near(photo):
            return photo.camera == source.camera and -before <= photo.time - source.time <= after

        members = [p for p in wanted if near(p)]
        for photo_id, (strength, photo) in links(source, members, similarity, limit).items():
            registration = normalise(source.registration)
            rank = (strength, -abs(photo.time - source.time))
            if registration not in claims[photo_id] or rank > claims[photo_id][registration][0]:
                claims[photo_id][registration] = (rank, source)
    results = {}
    for photo_id, claim in claims.items():
        if len(claim) == 1:
            (rank, source), = claim.values()
            results[photo_id] = (source, rank[0], "")
        else:
            results[photo_id] = (None, 0.0, SEVERAL if claim else "")
    return results


def cut_out(image, box, outline):
    """The aircraft alone on a plain square around its box, not distorted. `outline` is
    Outliner.outline's result; without one the whole box is kept."""
    side = max(1, round(max(box[2] - box[0], box[3] - box[1]) * (1 + 2 * MARGIN)))
    left = round((box[0] + box[2] - side) / 2)
    top = round((box[1] + box[3] - side) / 2)
    keep = Image.new("L", image.size)
    if outline:
        mask, region = outline
        size = (region[2] - region[0], region[3] - region[1])
        keep.paste(Image.fromarray(mask.astype(np.uint8) * 255).resize(size, Image.NEAREST),
                   region[:2])
    else:
        ImageDraw.Draw(keep).rectangle([round(v) for v in box], fill=255)
    square = Image.new("RGB", (side, side), BACKGROUND)
    square.paste(image, (-left, -top), keep)
    return square


class Features:
    """The models, and the feature of a photo's aircraft."""

    def __init__(self, gpu=True):
        self.detector = Detector(gpu=gpu)
        print(f"Detector running on {self.detector.device}", flush=True)
        self.outliner = Outliner(gpu=gpu)
        print(f"Outline model running on {self.outliner.device}", flush=True)
        self.model = Model(MODEL, SIZE, ["last_hidden_state"], gpu)
        print(f"Similarity model running on {self.model.device}", flush=True)

    def __call__(self, path):
        """A unit vector; None if there is no aircraft."""
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
        found = self.detector.detect(image)
        if not found:
            return None
        box = found[0][1]
        square = cut_out(image, box, self.outliner.outline(image, box))
        states, = self.model.run(square, (0, 0) + square.size)
        token = states[0, 0]  # the CLS token sums up the picture
        return token / (np.linalg.norm(token) or 1)


def cosine(features):
    """similarity(a, b) 0..100 of two photos."""
    def similarity(a, b):
        return float(np.clip(features[a.id] @ features[b.id] * 100, 0, 100))

    return similarity


def main(argv):
    job_path, result_path = argv[0], argv[1]
    with open(job_path, encoding="utf-8-sig") as job:
        rows = [line.rstrip("\r\n").split("\t") for line in job if line.strip()]
    rows = [(row + [""] * 8)[:8] for row in rows]
    extract = Features("--cpu" not in argv) if rows else None
    photos, features, wanted = [], {}, []
    limit, before, after = 100.0, 0.0, 0.0
    for photo_id, path, taken, camera, registration, similar, earlier, later in rows:
        started = time.perf_counter()
        if not registration:
            wanted.append(photo_id)
        try:
            limit, before, after = float(similar), float(earlier), float(later)
            photo = Photo(photo_id, float(taken), camera, registration)
            feature = extract(path)
        except Exception as error:  # one bad photo must not stop the batch
            print(f"photo {photo_id}: {error!r}", file=sys.stderr)
            continue
        if feature is None:
            print(f"photo {photo_id}: no aircraft, takes no part", flush=True)
            continue
        photos.append(photo)
        features[photo_id] = feature
        print(f"photo {photo_id}: {time.perf_counter() - started:.2f} s "
              f"{registration or 'wants a registration'}", flush=True)

    decided = decide(photos, cosine(features), limit, before, after)
    lines = []
    for photo_id in wanted:
        source, strength, reason = decided.get(photo_id, (None, 0.0, ""))
        status = "found" if source else "review"
        lines.append("\t".join([photo_id, status, source.id if source else "",
                                f"{strength:.1f}" if source else "", reason]))
        if source:
            print(f"photo {photo_id}: {source.registration} from photo {source.id}, "
                  f"similarity {strength:.1f}", flush=True)
        elif reason:
            print(f"photo {photo_id}: {reason}", flush=True)
    with open(result_path + ".part", "w", encoding="utf-8", newline="\n") as out:
        out.write("".join(line + "\n" for line in lines))
    os.replace(result_path + ".part", result_path)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    main(sys.argv[1:])
