"""Read the text on an aircraft: PP-OCRv5 mobile detector and English recogniser.

Both run on the CPU. Preprocessing is as in the models' inference.yml. Only text that
lies on the aircraft's outline is read.

A blurred registration can be misread with every character looking sure, so each line is
read several times, slightly differently, and the readings have to agree. A line that stays
weak may lean, as lettering seen at an angle does: it is read again with the lean undone.
"""
import math
import re
from itertools import groupby
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from detect import tile_starts
from registry import DASHES, LOOKALIKE_SCORE, fold, normalise

MODELS = Path(__file__).parent / "models"
DETECTOR = MODELS / "ocr-det.onnx"
RECOGNISER = MODELS / "ocr-rec.onnx"
CHARACTERS = MODELS / "ocr-rec.yml"

# Text detector
SIDE = 960          # long side of its input, and the size of the tiles
THRESH = 0.3        # a pixel is text above this probability
BOX_THRESH = 0.6    # a box must average this
UNCLIP = 1.5        # how much the found text core is grown
MEAN = np.array([0.485, 0.456, 0.406], np.float32)  # in this order on BGR, as trained
STD = np.array([0.229, 0.224, 0.225], np.float32)
# Recogniser
HEIGHT = 48
MIN_WIDTH, MAX_WIDTH = 320, 3200
FLIP_BELOW = 0.95   # a reading under this mean score is also tried upside down
# (padding at each end, padding above and below, both x the box height; horizontal stretch)
VARIANTS = ((0, 0, 1), (0.15, 0, 1), (0, 0, 1.5), (0.15, 0, 1.5), (0, 0, 2), (0.15, 0, 2),
            (0.3, 0.15, 1.5))
STRETCHED = 2       # this variant also decides whether a line is worth all of them
VOTE_LENGTH = 4     # letters and digits from which all variants are read
AGREE = 6           # of them must read the same, look-alikes folded
DOUBT = 0.5         # factor on the score when fewer agree
# A weak line is read again slanted. A slant is the shift sideways per px of height.
SHAPE = (1.3, 6)    # width / height, both excluded, of a box that could hold a registration
KINDS = 3           # different characters it must read as; a row of windows is "0000000"
SLANTS = (-0.4, -0.2, 0.2, 0.4, 0.6)  # the one with the best reading is used
# A line that is still weak is read many times, for registry.consensus()
MANY_HEIGHT = 16    # px; smaller boxes are not read that often
CLOSE_UP = 480      # px; side of the cut-out in which such a line is found again first
LEAN_VARIANT = (0.15, 0.05, 1)  # shows whether the letters lean right (+) or left (-)
LEAN_SLANTS = (0.4, 0.8)        # tried on each side for that
MANY_SLANTS = (0.2, 0.4, 0.6, 0.8, 1.0, 1.2)  # on the side found
MANY_ALONG = 0.15               # padding at each end
MANY_ACROSS = (-0.1, 0.05)      # paddings above and below
MANY_STRETCHES = (0.7, 1, 1.5, 2)
# Which text boxes are read
SLACK = 0.02        # the outline is widened by this, x its long side
INSIDE = 0.6        # share of a box that must lie on the aircraft
MIN_HEIGHT = 8      # px; smaller lettering cannot be read
STEEP = 1.5         # a box this much taller than wide is rotated too steeply
SAME_HEIGHT = 2     # a box this many times taller than another is other lettering


def load_characters(path):
    """The recogniser's characters, with the CTC blank first and the space last."""
    text = Path(path).read_text(encoding="utf-8")
    characters = []
    for line in text.split("character_dict:", 1)[1].split("\n")[1:]:
        line = line.rstrip("\r")
        if not line.startswith("  - "):
            break
        value = line[4:]
        if len(value) > 1 and value[0] == value[-1] == "'":
            value = value[1:-1].replace("''", "'")
        characters.append(value)
    if not characters:
        raise ValueError(f"no characters in {path}")
    return [""] + characters + [" "]


def order(points):
    """The smallest rectangle around the points, as corners top left, top right,
    bottom right, bottom left of the text in it (leaning less than 45 degrees)."""
    corners = cv2.boxPoints(cv2.minAreaRect(np.asarray(points, np.float32)))
    centre = corners.mean(axis=0)
    u, v = corners[1] - corners[0], corners[2] - corners[1]
    if abs(v[0]) / (np.linalg.norm(v) or 1) > abs(u[0]) / (np.linalg.norm(u) or 1):
        u, v = v, u
    u = -u if u[0] < 0 else u
    v = -v if v[1] < 0 else v
    return np.array([centre - u / 2 - v / 2, centre + u / 2 - v / 2,
                     centre + u / 2 + v / 2, centre - u / 2 + v / 2], np.float32)


def sides(quad):
    """(width, height) of the text box."""
    return (float(np.linalg.norm(quad[1] - quad[0])),
            float(np.linalg.norm(quad[3] - quad[0])))


def text_boxes(probability):
    """Text boxes in the detector's probability map (DB post-processing)."""
    binary = (probability > THRESH).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        centre, (width, height), angle = cv2.minAreaRect(contour)
        if min(width, height) < 3:
            continue
        core = cv2.boxPoints((centre, (width, height), angle))
        x, y, w, h = cv2.boundingRect(contour)
        inside = np.zeros((h, w), np.uint8)
        cv2.fillPoly(inside, [np.round(core - (x, y)).astype(np.int32)], 1)
        if not inside.any() or cv2.mean(probability[y:y + h, x:x + w], inside)[0] < BOX_THRESH:
            continue
        grow = width * height * UNCLIP / (2 * (width + height))  # on each side
        boxes.append(cv2.boxPoints((centre, (width + 2 * grow, height + 2 * grow), angle)))
    return boxes


def _same_text(a, b):
    """Whether two boxes are the same lettering, seen twice or in two halves."""
    wa, ha = sides(a)
    wb, hb = sides(b)
    smaller = min(wa * ha, wb * hb)
    if smaller <= 0 or max(ha, hb) >= SAME_HEIGHT * min(ha, hb):  # a line inside a big box
        return False
    share = cv2.intersectConvexConvex(a, b)[0] / smaller
    if share > 0.5:
        return True
    u, v = a[1] - a[0], b[1] - b[0]
    cross = u[0] * v[1] - u[1] * v[0]
    angle = math.degrees(math.atan2(abs(cross), abs(float(u @ v))))
    offset = b.mean(axis=0) - a.mean(axis=0)
    across = abs(float(u[0] * offset[1] - u[1] * offset[0])) / wa
    return (share > 0.15 and max(ha, hb) < 1.5 * min(ha, hb) and angle < 10
            and across < 0.4 * min(ha, hb))


def merge(boxes):
    """Joins the boxes that overlapping tiles give for the same lettering."""
    kept = []
    for box in sorted(boxes, key=lambda b: -math.prod(sides(b))):
        again = True
        while again:
            again = False
            for i, other in enumerate(kept):
                if _same_text(box, other):
                    box = order(np.vstack([box, kept.pop(i)]))
                    again = True
                    break
        kept.append(box)
    return kept


def on_aircraft(box, mask, region):
    """Whether most of the box lies on the mask, which covers `region` of the image."""
    s, t = np.meshgrid(np.linspace(0.05, 0.95, 9), np.linspace(0.1, 0.9, 5))
    points = (box[0] + s.reshape(-1, 1) * (box[1] - box[0])
              + t.reshape(-1, 1) * (box[3] - box[0]))
    left, top, right, bottom = region
    x = np.floor((points[:, 0] - left) * mask.shape[1] / (right - left)).astype(int)
    y = np.floor((points[:, 1] - top) * mask.shape[0] / (bottom - top)).astype(int)
    within = (x >= 0) & (y >= 0) & (x < mask.shape[1]) & (y < mask.shape[0])
    return float(mask[y[within], x[within]].sum()) / len(points) >= INSIDE


def widen(mask):
    """The outline a little wider, since lettering can reach its edge."""
    size = 2 * max(1, round(SLACK * max(mask.shape))) + 1
    padded = np.pad(mask.astype(np.uint8), size)
    return cv2.dilate(padded, np.ones((size, size), np.uint8))[size:-size, size:-size] > 0


def stretched(line, stretch):
    """The line image made wider by this factor."""
    if stretch == 1:
        return line
    height, width = line.shape[:2]
    return cv2.resize(line, (round(width * stretch), height), interpolation=cv2.INTER_CUBIC)


def slanted(line, slant):
    """The line image sheared: a positive slant sets upright letters that lean right."""
    height, width = line.shape[:2]
    pad = int(round(abs(slant) * height))
    shear = np.float32([[1, slant, pad if slant < 0 else 0], [0, 1, 0]])
    return cv2.warpAffine(line, shear, (width + pad, height), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def decode(probabilities, characters):
    """(text, mean score, lowest character's score, words) from the recogniser's output for
    one line (CTC). The words are (word, its lowest character's score)."""
    best = probabilities.argmax(axis=1)
    kept = (best != 0) & (best != np.concatenate(([-1], best[:-1])))
    text = "".join(characters[i] for i in best[kept])
    if not kept.any():
        return "", 0.0, 0.0, []
    scores = probabilities.max(axis=1)[kept]
    words = []
    for space, run in groupby(zip(best[kept], scores), lambda c: characters[c[0]].isspace()):
        if not space:
            run = list(run)
            words.append(("".join(characters[i] for i, _ in run), float(min(s for _, s in run))))
    return text.strip(), float(scores.mean()), float(scores.min()), words


def _dash_rank(text):
    """How clearly the reading shows the dash."""
    text = text.translate(DASHES)
    return 2 if "-" in text else 1 if "." in text or "=" in text else 0


def vote(readings):
    """(text, score, number agreeing) from the (text, score) readings of one line."""
    groups = {}
    for text, score in readings:
        groups.setdefault(fold(normalise(text)), []).append((text, score))
    group = max(groups.values(), key=lambda g: (len(g), max(s for _, s in g)))
    spellings = {}
    for text, score in group:
        spellings[normalise(text)] = spellings.get(normalise(text), 0) + score
    spelling = max(spellings, key=spellings.get)
    forms = [(t, s) for t, s in group if normalise(t) == spelling]
    text = max(forms, key=lambda r: (_dash_rank(r[0]), r[1]))[0]
    score = max(s for _, s in group)
    if len(group) < AGREE:
        score *= DOUBT
    elif len(forms) < AGREE:  # sure only up to look-alikes: it must not beat one
        score = min(score, LOOKALIKE_SCORE - 0.01)
    return text, score, len(group)


def word_votes(variants):
    """Readings for the words with a dash that enough variants agree on, from each variant's
    words. A messy rest of the line can spoil the vote on the whole line."""
    groups = {}  # folded word: {variant: (word, score)}
    for number, words in enumerate(variants):
        for word, score in words:
            groups.setdefault(fold(normalise(word)), {}).setdefault(number, (word, score))
    readings = []
    for forms in groups.values():
        text, score, agreeing = vote(list(forms.values()))
        # only with a dash: "A888" of "VN A888" could be another aircraft
        if (agreeing >= AGREE and re.search(r"[A-Za-z0-9]-[A-Za-z0-9]", text.translate(DASHES))
                and len(normalise(text)) >= VOTE_LENGTH):
            readings.append((text, score, agreeing))
    return readings


def _session(path):
    options = ort.SessionOptions()
    options.log_severity_level = 3  # the models carry unused initialisers
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class Reader:
    # None, or a function(readings, more) that gives the registration of a weak line or None:
    # `readings` are the (text, score) so far, more() reads the line many times for more.
    settle = None

    def __init__(self, detector=DETECTOR, recogniser=RECOGNISER, characters=CHARACTERS):
        self.characters = load_characters(characters)
        self.detector = _session(detector)
        self.recogniser = _session(recogniser)
        size = self.recogniser.get_outputs()[0].shape[-1]
        if isinstance(size, int) and size != len(self.characters):
            raise ValueError(f"{characters} does not fit the recogniser")

    def _run(self, session, tensor):
        return session.run(None, {session.get_inputs()[0].name: tensor})[0]

    def find(self, bgr):
        """Text boxes in a BGR image, in its pixels."""
        height, width = bgr.shape[:2]
        scale = SIDE / max(height, width)
        w, h = (max(32, round(v * scale / 32) * 32) for v in (width, height))
        small = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_LINEAR)
        tensor = ((small.astype(np.float32) / 255 - MEAN) / STD).transpose(2, 0, 1)[None]
        probability = self._run(self.detector, tensor)[0, 0]
        ratio = np.array([width / w, height / h], np.float32)
        return [order(box * ratio) for box in text_boxes(probability)]

    def recognise(self, line):
        """(text, mean score, lowest score, words) of a BGR image of one line of text."""
        height, width = line.shape[:2]
        w = max(1, min(MAX_WIDTH, math.ceil(HEIGHT * width / height)))
        resized = cv2.resize(line, (w, HEIGHT), interpolation=cv2.INTER_LINEAR)
        tensor = np.zeros((1, 3, HEIGHT, max(MIN_WIDTH, w)), np.float32)
        tensor[0, :, :, :w] = ((resized.astype(np.float32) / 255 - 0.5) / 0.5).transpose(2, 0, 1)
        return decode(self._run(self.recogniser, tensor)[0], self.characters)

    def _line(self, bgr, box, variant, slant=0):
        """The box's lettering, straightened, padded and stretched as the variant says, and
        slanted by `slant` times the stretch."""
        px, py, stretch = variant
        width, height = sides(box)
        along = (box[1] - box[0]) / width * (px * height)
        down = (box[3] - box[0]) / height * (py * height)
        quad = (box + np.array([-along - down, along - down, along + down, down - along]))
        size = (max(1, round(width + 2 * px * height)), max(1, round(height * (1 + 2 * py))))
        target = np.array([(0, 0), (size[0], 0), size, (0, size[1])], np.float32)
        line = cv2.warpPerspective(
            bgr, cv2.getPerspectiveTransform(quad.astype(np.float32), target), size,
            flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        line = stretched(line, stretch)
        return slanted(line, slant * stretch) if slant else line

    def _image(self, bgr, box, variant, upside_down, slant=0):
        """_line(), turned if the lettering is upside down."""
        line = self._line(bgr, box, variant, slant)
        return cv2.rotate(line, cv2.ROTATE_180) if upside_down else line

    def _read_box(self, bgr, box):
        """[(text, score, number of variants agreeing, or None if only one was needed)]: the
        line's reading, then those of single words if the line's variants disagree."""
        line = self._line(bgr, box, VARIANTS[0])
        first = self.recognise(line)
        upside_down = False
        if first[1] < FLIP_BELOW:  # as under a wing
            flipped = self.recognise(cv2.rotate(line, cv2.ROTATE_180))
            if flipped[1] > first[1]:
                first, upside_down = flipped, True

        def read(variant):
            return self.recognise(self._image(bgr, box, variant, upside_down))

        readings = [first, read(VARIANTS[STRETCHED])]
        if all(len(normalise(text)) < VOTE_LENGTH for text, *_ in readings):
            return [(first[0], first[2], None)]
        readings += [read(v) for i, v in enumerate(VARIANTS) if i not in (0, STRETCHED)]
        line = vote([(text, lowest) for text, _, lowest, _ in readings])
        if line[2] < AGREE or line[1] < LOOKALIKE_SCORE:
            better = self._read_weak(bgr, box, upside_down, line, readings)
            if better:
                return [better]
        if line[2] >= AGREE:
            return [line]
        return [line] + word_votes([words for *_, words in readings])

    def _read_weak(self, bgr, box, upside_down, line, readings):
        """A better reading of a weak line: slanted, or settled by many readings; else None.
        `line` is the vote on its upright `readings`."""
        width, height = sides(box)
        text, score, agreeing = line
        if not (SHAPE[0] < width / height < SHAPE[1]
                and len(set(fold(normalise(text)))) >= KINDS):
            return None

        base = self._image(bgr, box, VARIANTS[1], upside_down)
        tried = [self.recognise(slanted(base, slant)) for slant in SLANTS]
        slant, _ = max(zip(SLANTS, tried), key=lambda pair: pair[1][1])  # by mean score
        again = [self.recognise(self._image(bgr, box, v, upside_down, slant)) for v in VARIANTS]
        leaned = vote([(t, lowest) for t, _, lowest, _ in again])
        contradicts = agreeing >= AGREE and fold(normalise(text)) != fold(normalise(leaned[0]))
        if (leaned[2] >= AGREE and leaned[1] >= LOOKALIKE_SCORE
                and (leaned[2], leaned[1]) > (agreeing, score) and not contradicts):
            return leaned

        if not self.settle or height < MANY_HEIGHT:
            return None
        seen = [(t, lowest) for t, _, lowest, _ in readings + tried + again]
        registration = self.settle(seen, lambda: self._read_many(bgr, box, upside_down))
        return (registration, LOOKALIKE_SCORE, AGREE) if registration else None

    def _close_up(self, bgr, box):
        """The box of the same lettering found again in a cut-out around it, which can follow
        the line's tilt better than a box from a large tile; else the given box."""
        if sides(box)[0] > CLOSE_UP:
            return box
        height, width = bgr.shape[:2]
        left, top = (int(round(float(v) - CLOSE_UP / 2)) for v in box.mean(axis=0))
        x0, y0 = max(0, left), max(0, top)
        part = bgr[y0:min(height, top + CLOSE_UP), x0:min(width, left + CLOSE_UP)]
        found = [other + np.array([x0, y0], np.float32)
                 for other in self.find(np.ascontiguousarray(part))]
        same = [other for other in found if _same_text(box, other)]
        return max(same, key=lambda other: sides(other)[0], default=box)

    def _read_many(self, bgr, box, upside_down):
        """[(text, lowest score)] of the line at many slants, paddings and stretches."""
        box = self._close_up(bgr, box)

        def best(side):
            return max(self.recognise(self._image(bgr, box, LEAN_VARIANT, upside_down,
                                                  side * slant))[1] for slant in LEAN_SLANTS)

        side = max((1, -1), key=best)
        readings = []
        for slant in MANY_SLANTS:
            for across in MANY_ACROSS:
                line = self._image(bgr, box, (MANY_ALONG, across, 1), upside_down, side * slant)
                for stretch in MANY_STRETCHES:  # after the slant, which it leaves as it is
                    text, _, lowest, _ = self.recognise(stretched(line, stretch))
                    readings.append((text, lowest))
        return readings

    def read(self, image, mask, region):
        """[(text, score, agreeing)] of the lettering on the aircraft. `mask` is its outline,
        covering the region (left, top, right, bottom) of the RGB image."""
        mask = widen(mask)
        left, top, right, bottom = region
        sx, sy = (right - left) / mask.shape[1], (bottom - top) / mask.shape[0]
        rows, columns = np.nonzero(mask)
        # the part of the image that the outline covers
        area = (max(0, int(left + columns.min() * sx)), max(0, int(top + rows.min() * sy)),
                min(image.width, math.ceil(left + (columns.max() + 1) * sx)),
                min(image.height, math.ceil(top + (rows.max() + 1) * sy)))
        bgr = np.ascontiguousarray(np.asarray(image)[:, :, ::-1])

        def look(x0, y0, x1, y1):
            return [box + np.array([x0, y0], np.float32)
                    for box in self.find(bgr[y0:y1, x0:x1])]

        x0, y0, x1, y1 = area
        boxes = look(*area)  # the whole aircraft once, for lettering larger than a tile
        if max(x1 - x0, y1 - y0) > SIDE:
            for y in (y0 + start for start in tile_starts(y1 - y0, SIDE)):
                for x in (x0 + start for start in tile_starts(x1 - x0, SIDE)):
                    end_x, end_y = min(x1, x + SIDE), min(y1, y + SIDE)
                    part = mask[max(0, int((y - top) / sy)):math.ceil((end_y - top) / sy),
                                max(0, int((x - left) / sx)):math.ceil((end_x - left) / sx)]
                    if part.any():
                        boxes += look(x, y, end_x, end_y)
        readings = []
        for box in merge(boxes):
            width, height = sides(box)
            if height < MIN_HEIGHT or height > STEEP * width:
                continue
            if not on_aircraft(box, mask, region):
                continue
            readings += [r for r in self._read_box(bgr, box) if r[0]]
        return readings
