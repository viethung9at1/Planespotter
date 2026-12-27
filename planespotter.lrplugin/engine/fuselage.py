"""Where the fuselage is: outline the aircraft with RF-DETR Seg Small (COCO)."""
from pathlib import Path

import numpy as np
from PIL import Image

from detect import MIN_SCORE, Model, airplanes, overlap

MODEL = Path(__file__).parent / "models" / "rfdetr-seg-small.onnx"
SIZE = 384
PAD = 0.60        # the area looked at: this far from the box centre, x its long side
MATCH = 0.50      # least overlap (intersection over union) of outline and detected box
GRID = 384        # longer side of the returned mask
BOX_SLACK = 0.03  # the outline may pass the detected box by this, x box size
THICK = 0.70      # parts thinner than this, x the thickest, are not the fuselage


class Outliner(Model):
    def __init__(self, gpu=True, model=MODEL):
        super().__init__(model, SIZE, ["logits", "pred_boxes", "pred_masks"], gpu)

    def outline(self, image, box):
        """(mask, region): the outline of the aircraft in `box`, as a boolean
        array covering the region (left, top, right, bottom) of the image; None
        if no outline matches the box."""
        width, height = image.size
        half = max(box[2] - box[0], box[3] - box[1], 40) * PAD
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        region = (max(0, int(cx - half)), max(0, int(cy - half)),
                  min(width, int(cx + half + 1)), min(height, int(cy + half + 1)))
        left, top, right, bottom = region
        w, h = right - left, bottom - top
        logits, boxes, masks = self.run(image.convert("RGB"), region)
        keep, _ = airplanes(logits[0])
        best, match = None, MATCH
        for i in np.nonzero(keep)[0]:
            x, y, bw, bh = boxes[0][i]
            found = (left + (x - bw / 2) * w, top + (y - bh / 2) * h,
                     left + (x + bw / 2) * w, top + (y + bh / 2) * h)
            iou = overlap(found, box)[0]
            if iou > match:
                best, match = i, iou
        if best is None:
            return None
        k = GRID / max(w, h)
        size = (max(1, round(w * k)), max(1, round(h * k)))
        soft = Image.fromarray(masks[0][best].astype(np.float32))
        mask = np.array(soft.resize(size, Image.BILINEAR)) > 0
        # a neighbouring aircraft can be joined to the outline: keep to the box
        sx, sy = size[0] / w, size[1] / h
        px = BOX_SLACK * (box[2] - box[0])
        py = BOX_SLACK * (box[3] - box[1])
        inside = np.zeros_like(mask)
        inside[max(0, int((box[1] - py - top) * sy)):int((box[3] + py - top) * sy) + 1,
               max(0, int((box[0] - px - left) * sx)):int((box[2] + px - left) * sx) + 1] = True
        mask &= inside
        return (mask, region) if mask.any() else None


def _distance(mask):
    """Distance of every True pixel to the nearest False one; outside is False."""
    padded = np.pad(mask, 1)
    column = np.zeros(padded.shape, np.float32)  # distance within each column
    for y in range(1, len(padded)):
        column[y] = np.where(padded[y], column[y - 1] + 1, 0)
    for y in range(len(padded) - 2, -1, -1):
        column[y] = np.minimum(column[y], np.where(padded[y], column[y + 1] + 1, 0))
    square = column * column
    best = square.copy()
    for dx in range(1, int(column.max()) + 1):
        best[:, dx:] = np.minimum(best[:, dx:], square[:, :-dx] + dx * dx)
        best[:, :-dx] = np.minimum(best[:, :-dx], square[:, dx:] + dx * dx)
    return np.sqrt(best[1:-1, 1:-1])


def _largest(mask):
    """Rows of the pixels of the largest connected piece."""
    height, width = mask.shape
    left = set(np.flatnonzero(mask).tolist())
    best = []
    while left:
        piece = [left.pop()]
        for i in piece:  # grows while it is walked
            x = i % width
            for j, there in ((i - width, True), (i + width, True),
                             (i - 1, x > 0), (i + 1, x < width - 1)):
                if there and j in left:
                    left.remove(j)
                    piece.append(j)
        if len(piece) > len(best):
            best = piece
    return np.array(best) // width


def middle(mask):
    """Height of the fuselage's centre in the mask, in rows from its top edge
    (a pixel row's centre is at its number + 0.5); None if the mask is empty.

    The fuselage is the thickest body. A morphological opening removes what is
    clearly thinner (wings, fin, gear, most engines); the centre is that of the
    area of the largest piece left.
    """
    if not mask.any():
        return None
    distance = _distance(mask)
    radius = THICK * distance.max()
    core = distance > radius
    opened = mask & (_distance(~core) <= radius)
    return float(_largest(opened).mean()) + 0.5
