"""Measure how dark the corners of a photo are. NumPy only.

The clear sky is assumed to be  c + a*x + b*y + d*y^2  (EV) in the displayed
photo, so that everything left over that is radial about the centre of the
UNCROPPED frame is taken to be lens darkening. The shape of the correction comes
from the calibration table, so the fit gives slider values directly.
"""
from dataclasses import dataclass

import numpy as np

from geometry import ORIENTATIONS, crop_rect, find_frame

# Sky sampling
BLOCK = 12 / 1500        # block size as a fraction of the long edge
CLIPPED = (3, 253)       # a channel at or beyond these is near black or clipped
CLIPPED_PIXELS = 0.05    # fraction of such pixels that rejects a block
TEXTURE = 5.0            # std of the 8-bit luma above which a block is textured
BOX_GROWTH = 0.10        # margin added around aircraft boxes, x box size
SIMILAR = 0.15           # EV; neighbouring blocks closer than this join
MIN_SKY = 0.05           # fraction of the frame
SAME_SKY = 0.4           # EV; sky split off by an aircraft is this close to the rest

# Fit
FIT_LIMIT = 250          # fit far past 100, so that the darkness measured is not cut short
AMOUNTS = np.arange(FIT_LIMIT + 1)
MIDPOINTS = np.arange(101)
SCALE_FLOOR = 0.02       # EV; smallest residual scale for the robust weights
SAME_FIT = (0.005, 0.002)    # (relative cost, EV rms): fits that are as good
NEAR_FIT = (0.05, 0.006)     # fits that are nearly as good
MAX_SPREAD = 0.3         # EV; darkness spread over near fits that is too vague
OUTER_RING = 0.75        # x the largest visible radius
CORNER_BLOCKS = 8        # outer-ring blocks that make a corner count
UNEVEN = 0.15            # EV spread between the corners
CORNER_RING = 0.9        # x the largest visible radius; the corners themselves
TOO_BRIGHT = 0.04        # EV a correction may leave the corners above the sky around them

# Estimate, for a photo with nothing smooth to fit
MIDDLE_RING = (0.35, 0.6)  # x the largest visible radius
MAX_ESTIMATE = 40          # the highest Amount; it is a guess, so it is kept low

_VALUES = np.arange(256) / 255
LINEAR = np.where(_VALUES <= 0.04045, _VALUES / 12.92, ((_VALUES + 0.055) / 1.055) ** 2.4)
WEIGHTS = np.array((0.2126, 0.7152, 0.0722))


class Unusable(Exception):
    """The photo cannot be measured at all; the message is the review reason."""


class NoSky(Exception):
    pass


class Table:
    """The calibrated gain G(radius; Amount, Midpoint) in EV."""

    def __init__(self, data):
        self.radius = np.array(data["radius"], float)
        self.amounts = np.array(data["amounts"], float)
        self.midpoints = np.array(data["midpoints"], float)
        self.curves = np.array(data["gain"], float).reshape(
            len(self.amounts) * len(self.midpoints), len(self.radius))
        self.crop_ok = data.get("crop_check", {}).get("passed", True)
        amount, midpoint = np.meshgrid(AMOUNTS, MIDPOINTS, indexing="ij")
        self.grid_amount, self.grid_midpoint = amount.ravel(), midpoint.ravel()
        self.grid_weights = self.weights(self.grid_amount, self.grid_midpoint)

    def weights(self, amount, midpoint):
        """Bilinear weights of the table's curves; amounts above 100 extrapolate."""
        def along(nodes, values):
            values = np.maximum(np.atleast_1d(values).astype(float), nodes[0])
            low = np.clip(np.searchsorted(nodes, values, "right") - 1, 0, len(nodes) - 2)
            part = (values - nodes[low]) / (nodes[low + 1] - nodes[low])
            out = np.zeros((len(values), len(nodes)))
            rows = np.arange(len(values))
            out[rows, low] = 1 - part
            out[rows, low + 1] = part
            return out

        a = along(self.amounts, amount)
        m = along(self.midpoints, np.minimum(midpoint, self.midpoints[-1]))
        return (a[:, :, None] * m[:, None, :]).reshape(len(a), -1)

    def at(self, radius):
        """Every table curve at the given radii: (len(radius), curves)."""
        return np.stack([np.interp(radius, self.radius, c) for c in self.curves], axis=-1)

    def gain(self, radius, amount, midpoint):
        return self.at(np.atleast_1d(radius)) @ self.weights(amount, midpoint)[0]


@dataclass
class Sample:
    ev: np.ndarray       # log2 linear luminance of each sky block
    x: np.ndarray        # position in the displayed photo, -0.5 .. 0.5
    y: np.ndarray
    radius: np.ndarray   # from the uncropped centre, 1 = full-frame corner
    visible: float       # largest radius in the photo
    mask: np.ndarray     # which blocks of the grid are sky


@dataclass
class Reading:
    amount: int          # slider values that would even out the corners
    midpoint: int
    darkness: float      # EV missing at the largest visible radius; negative = too bright
    uneven: bool
    fitted: float        # the darkness before the corners were kept from getting too bright


def blocks(pixels):
    """Per block: mean linear luminance, usable (not clipped), textured."""
    height, width = pixels.shape[:2]
    size = max(4, BLOCK * max(width, height))
    rows = np.linspace(0, height, max(1, round(height / size)) + 1).astype(int)
    cols = np.linspace(0, width, max(1, round(width / size)) + 1).astype(int)
    count = np.outer(np.diff(rows), np.diff(cols))

    def mean(values):
        total = np.add.reduceat(values, rows[:-1], axis=0, dtype=np.float64)
        return np.add.reduceat(total, cols[:-1], axis=1) / count

    low, high = CLIPPED
    clipped = (pixels.min(axis=2) <= low) | (pixels.max(axis=2) >= high)
    linear = LINEAR[pixels] @ WEIGHTS
    luma = pixels @ WEIGHTS
    deviation = np.sqrt(np.maximum(mean(luma ** 2) - mean(luma) ** 2, 0))
    return (mean(linear), mean(clipped) <= CLIPPED_PIXELS, deviation > TEXTURE,
            rows, cols)


def label_regions(ev, usable):
    """A number for each block: usable blocks connected through similar neighbours
    share one. -1 for the others."""
    height, width = ev.shape
    parent = list(range(height * width))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    index = np.arange(height * width).reshape(height, width)
    for a, b in (((slice(None), slice(None, -1)), (slice(None), slice(1, None))),
                 ((slice(None, -1), slice(None)), (slice(1, None), slice(None)))):
        join = usable[a] & usable[b] & (np.abs(ev[a] - ev[b]) <= SIMILAR)
        for i, j in zip(index[a][join].tolist(), index[b][join].tolist()):
            parent[find(i)] = find(j)
    labels = np.array([find(i) for i in range(height * width)])
    labels[~usable.ravel()] = -1
    return labels.reshape(height, width)


def biggest(labels):
    """The blocks of the largest region; none if there is no region."""
    found = labels[labels >= 0]
    if not found.size:
        return labels >= 0
    return labels == np.bincount(found).argmax()


def largest_region(ev, usable):
    """The largest set of usable blocks connected through similar neighbours."""
    return biggest(label_regions(ev, usable))


def grown(mask):
    """The mask and the blocks above, below, left and right of it."""
    out = mask.copy()
    out[1:] |= mask[:-1]
    out[:-1] |= mask[1:]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def across_aircraft(ev, labels, sky, cut):
    """`sky` and the other parts of the same sky that an aircraft splits off from it.

    `cut` holds the blocks taken out for each aircraft. A part counts if it is large
    enough, lies against an aircraft that `sky` lies against too, and is about as bright.
    """
    if not sky.any():
        return sky
    beside = [grown(blocks_out) for blocks_out in cut if (grown(blocks_out) & sky).any()]
    level = np.median(ev[sky])
    joined = sky.copy()
    sizes = np.bincount(labels[labels >= 0])
    for label in np.flatnonzero(sizes >= MIN_SKY * labels.size):
        part = labels == label
        if (any((near & part).any() for near in beside)
                and abs(np.median(ev[part]) - level) <= SAME_SKY):
            joined |= part
    return joined


def prepare(pixels, boxes, dimensions, orientation, crop, sky=None):
    """Sample the clear sky of an export (uint8, height x width x 3).

    `boxes` are aircraft in export px. `sky` is the mask found in an earlier pass;
    reusing it compares the same blocks before and after a change.
    """
    if orientation not in ORIENTATIONS:
        raise Unusable("orientation unknown")
    export = pixels.shape[1], pixels.shape[0]
    frame = find_frame(dimensions, orientation, crop, export)
    if frame is None:
        raise Unusable("photo size does not match its crop settings")

    linear, unclipped, textured, rows, cols = blocks(pixels)
    ev = np.log2(np.maximum(linear, LINEAR[1]))
    if sky is None or sky.shape != ev.shape:
        usable = unclipped & ~textured
        cut = []
        for x0, y0, x1, y1 in boxes:
            dx, dy = BOX_GROWTH * (x1 - x0), BOX_GROWTH * (y1 - y0)
            hit_x = (cols[1:] > x0 - dx) & (cols[:-1] < x1 + dx)
            hit_y = (rows[1:] > y0 - dy) & (rows[:-1] < y1 + dy)
            cut.append(np.outer(hit_y, hit_x))
            usable &= ~cut[-1]
        labels = label_regions(ev, usable)
        sky = biggest(labels)
        # without an aircraft nothing splits the sky, and water would be taken for it
        if cut:
            sky = across_aircraft(ev, labels, sky, cut)
    else:
        sky = sky & unclipped
    if sky.sum() < MIN_SKY * sky.size:
        raise NoSky

    # Displayed position -> stored full-resolution position (see geometry.py).
    centre, size = crop_rect(crop, *frame)
    m = np.array(ORIENTATIONS[orientation], float)
    angle = np.radians(crop.angle)
    rotation = np.array(((np.cos(angle), -np.sin(angle)), (np.sin(angle), np.cos(angle))))
    view = np.abs(m @ np.array(size))

    def radius(x, y):
        offset = np.stack((x * view[0], y * view[1]), axis=-1) @ (rotation @ m.T).T
        offset += np.array(centre) - np.array(frame) / 2
        return np.hypot(offset[..., 0], offset[..., 1]) / (np.hypot(*frame) / 2)

    u = (cols[:-1] + cols[1:]) / 2 / export[0] - 0.5
    v = (rows[:-1] + rows[1:]) / 2 / export[1] - 0.5
    x, y = np.meshgrid(u, v)
    corners = radius(np.array((-0.5, 0.5, 0.5, -0.5)), np.array((-0.5, -0.5, 0.5, 0.5)))
    return Sample(ev[sky], x[sky], y[sky], radius(x[sky], y[sky]),
                  float(corners.max()), sky)


def estimate(pixels, table, dimensions, orientation, crop, even=0.0):
    """A guess at the Amount, at Midpoint 50, from the whole of an export.

    In each quarter, how much darker the outer ring is than a middle one gives an
    Amount. The smallest counts, so all four corners have to be dark. 0 if they are
    not, or if it would brighten by less than `even` EV at the corners. Raises NoSky
    if nearly everything is clipped.
    """
    # an all-True mask makes prepare() position every block that is not clipped
    sample = prepare(pixels, [], dimensions, orientation, crop,
                     sky=np.ones(blocks(pixels)[0].shape, bool))
    part = sample.radius / sample.visible
    outer = part > OUTER_RING
    middle = (part >= MIDDLE_RING[0]) & (part <= MIDDLE_RING[1])
    # what each Amount would add to every block
    gain = table.at(sample.radius) @ table.weights(AMOUNTS[:MAX_ESTIMATE + 1], 50).T

    smallest = MAX_ESTIMATE
    for right in (False, True):
        for low in (False, True):
            quarter = ((sample.x > 0) == right) & ((sample.y > 0) == low)
            far, near = quarter & outer, quarter & middle
            if min(far.sum(), near.sum()) < CORNER_BLOCKS:
                return 0
            darker = np.median(sample.ev[near]) - np.median(sample.ev[far])
            lifted = np.median(gain[far], axis=0) - np.median(gain[near], axis=0)
            smallest = min(smallest, int(np.abs(lifted - darker).argmin()))
    return smallest if table.gain(sample.visible, smallest, 50)[0] >= even else 0


def fit(sample, table, amount, midpoint, tone=1.0, curved=False):
    """Find the slider values that leave a plain sky.

    `amount` and `midpoint` are what the export was rendered with; `tone` is how
    strongly this photo reacts compared with the calibration.

    `curved` also lets the sky itself curve from side to side. Together with the
    vertical curve that can imitate a broad vignette, so only darkening that rises
    towards the corners more steeply than a natural glow is still found.
    """
    outer = sample.radius > OUTER_RING * sample.visible
    quadrants = [outer & ((sample.x > 0) == right) & ((sample.y > 0) == low)
                 for right in (False, True) for low in (False, True)]
    quadrants = [q for q in quadrants if q.sum() >= CORNER_BLOCKS]
    if len(quadrants) < 2:
        raise NoSky

    sky = np.stack((np.ones_like(sample.x), sample.x, sample.y, sample.y ** 2), axis=1)
    if curved:
        sky = np.column_stack((sky, sample.x ** 2))
    curves = table.at(sample.radius)
    current = table.weights(amount, midpoint)[0]
    # residual of a candidate = data @ (1, tone * its weights), sky terms removed
    data = np.column_stack((sample.ev - tone * (curves @ current), curves))
    candidates = np.column_stack((np.ones(len(table.grid_amount)),
                                  tone * table.grid_weights))

    def solve(weight):
        root = np.sqrt(weight)[:, None]
        q = np.linalg.qr(sky * root)[0]
        rest = data * root - q @ (q.T @ (data * root))
        cost = np.einsum("ij,ij->i", candidates @ (rest.T @ rest), candidates)
        return np.maximum(cost, 0), int(cost.argmin())

    def residuals(best, weight):
        values = data @ candidates[best]
        root = np.sqrt(weight)
        coefficients = np.linalg.lstsq(sky * root[:, None], values * root, rcond=None)[0]
        return values - sky @ coefficients

    weight = np.ones(len(sample.ev))
    cost, best = solve(weight)
    for step in range(6):  # Huber first, then Tukey to drop cloud altogether
        error = residuals(best, weight)
        error = error - np.median(error)
        scale = max(1.4826 * np.median(np.abs(error)), SCALE_FLOOR)
        if step < 3:
            weight = np.minimum(1, 1.345 * scale / np.maximum(np.abs(error), 1e-9))
        else:
            weight = np.maximum(1 - (error / (4.685 * scale)) ** 2, 0) ** 2
        cost, best = solve(weight)

    at_edge = table.at(np.array([sample.visible]))[0]
    darkness = tone * (table.grid_weights @ at_edge - current @ at_edge)

    def as_good(limits):
        relative, rms = limits
        return np.flatnonzero(cost <= cost[best] * (1 + relative) + weight.sum() * rms ** 2)

    near = as_good(NEAR_FIT)
    if not curved and np.ptp(darkness[near]) > MAX_SPREAD:
        raise NoSky

    def choose():
        # prefer Midpoint 50, then the smaller correction
        same = as_good(SAME_FIT)
        order = np.lexsort((cost[same], np.abs(darkness[same]),
                            np.abs(table.grid_midpoint[same] - 50)))
        return same[order[0]]

    chosen = choose()
    fitted = float(darkness[chosen])
    # The weights may have dropped the corners as outliers, so look at them on their own:
    # no correction may leave them brighter than the rest of the sky.
    corner = sample.radius > CORNER_RING * sample.visible
    groups = [q & corner for q in quadrants if (q & corner).sum() >= CORNER_BLOCKS]
    if groups and not curved:
        root = np.sqrt(weight)[:, None]
        rest = data - sky @ np.linalg.lstsq(sky * root, data * root, rcond=None)[0]
        corners = np.stack([rest[g].mean(axis=0) for g in groups])
        excess = np.median(candidates @ corners.T, axis=1)
        # as bright as the photo's own corners at Amount 0 is not the correction's doing
        allowed = max(TOO_BRIGHT, excess[table.grid_amount == 0].min())
        cost = np.where(excess <= allowed, cost, np.inf)
        best = int(cost.argmin())
        chosen = choose()

    error = residuals(chosen, weight)
    medians = [np.median(error[q]) for q in quadrants]
    return Reading(int(min(table.grid_amount[chosen], 100)), int(table.grid_midpoint[chosen]),
                   float(darkness[chosen]), bool(np.ptp(medians) > UNEVEN), fitted)
