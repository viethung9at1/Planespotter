"""Crop maths. No Lightroom or image library dependency.

Lightroom crop settings, per John R. Ellis, "SDK: Computing the corners of a
crop rectangle" (Adobe community, June 2022, script crop-corners.lua):
https://community.adobe.com/questions-675/sdk-computing-the-corners-of-a-crop-rectangle-962108

* CropLeft/Top and CropRight/Bottom are the upper-left and lower-right corners of
  the crop rectangle, normalised to the stored (not yet oriented, "AB") image,
  origin upper-left.
* The rectangle is rotated about its centre by CropAngle, positive = clockwise
  (on screen, with y pointing down).
* orientation is two letters naming the stored corners that end up at the bottom
  left and bottom right of the displayed photo (A = stored lower left, B = lower
  right, C = upper right, D = upper left).
* getRawMetadata("dimensions") is in the displayed orientation; the script swaps
  it for 90-degree orientations. find_frame() checks this against the export.
"""
import math
from dataclasses import dataclass, field

MARGIN = 0.30           # default space on the left and on the right, x aircraft length
MARGIN_TOLERANCE = 0.005  # do not flag 29.5% when 30% is asked: detector precision
VERTICAL_MARGIN = 0.10  # default minimum space above and below, x aircraft height
ASPECT = 16 / 9         # default width / height of the displayed crop
MIN_SIDE = 1920         # full-resolution px; crops with a shorter long side are flagged
EDGE_TOLERANCE = 3      # export px; a box this close to the border is cut off

# Matrix taking a vector in the stored frame to the displayed frame.
ORIENTATIONS = {
    "AB": ((1, 0), (0, 1)),    # normal
    "BC": ((0, -1), (1, 0)),   # rotated 90 clockwise
    "CD": ((-1, 0), (0, -1)),  # rotated 180
    "DA": ((0, 1), (-1, 0)),   # rotated 270 clockwise
    "BA": ((-1, 0), (0, 1)),   # the four above, then mirrored left-right
    "CB": ((0, 1), (1, 0)),
    "DC": ((1, 0), (0, -1)),
    "AD": ((0, -1), (-1, 0)),
}


@dataclass
class Crop:
    left: float
    top: float
    right: float
    bottom: float
    angle: float = 0.0


@dataclass
class Plan:
    crop: Crop = None                            # None = leave the photo unchanged
    reasons: list = field(default_factory=list)  # why it needs review


def _apply(m, x, y):
    return m[0][0] * x + m[0][1] * y, m[1][0] * x + m[1][1] * y


def _transpose(m):
    return (m[0][0], m[1][0]), (m[0][1], m[1][1])


def _rotation(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (c, -s), (s, c)


def _swap_if_rotated(m, w, h):
    """Size of a w x h rectangle after orientation m (the same both ways)."""
    return (h, w) if m[0][0] == 0 else (w, h)


def crop_rect(crop, width, height):
    """Centre and unrotated size, in stored full-resolution px, of a crop."""
    x0, y0 = crop.left * width, crop.top * height
    x1, y1 = crop.right * width, crop.bottom * height
    w, h = _apply(_rotation(-crop.angle), x1 - x0, y1 - y0)
    return ((x0 + x1) / 2, (y0 + y1) / 2), (w, h)


def corners(crop, width, height):
    """The four corners (UL, UR, LR, LL) in stored full-resolution px."""
    (cx, cy), (w, h) = crop_rect(crop, width, height)
    r = _rotation(crop.angle)
    result = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        dx, dy = _apply(r, sx * w / 2, sy * h / 2)
        result.append((cx + dx, cy + dy))
    return result


def find_frame(dimensions, orientation, crop, export_size):
    """Stored-frame (width, height) that agrees with the export's shape, or None."""
    m = ORIENTATIONS[orientation]
    expected = export_size[0] / export_size[1]
    candidates = [_swap_if_rotated(m, *dimensions)]
    if m[0][0] == 0:  # 90 degrees: in case dimensions is already the stored frame
        candidates.append(tuple(dimensions))
    for width, height in candidates:
        _, size = crop_rect(crop, width, height)
        if size[0] <= 0 or size[1] <= 0:
            continue
        w, h = _swap_if_rotated(m, *size)
        # 1% plus one pixel of export rounding
        if abs(w / h / expected - 1) <= 0.01 + 1 / min(export_size):
            return width, height
    return None


def _widest(limits):
    """(w, lo, hi): the largest width w allowed by the limits (a, b, c), meaning
    a * x + b * w <= c, and the range of x at that width; None if there is none."""
    lower = [limit for limit in limits if limit[0] < -1e-9]
    upper = [limit for limit in limits if limit[0] > 1e-9]
    widths = [(b, c) for a, b, c in limits if abs(a) <= 1e-9]
    widths += [(u[0] * l[1] - l[0] * u[1], u[0] * l[2] - l[0] * u[2])  # x cancels out
               for l in lower for u in upper]
    least, most = 0.0, math.inf
    for b, c in widths:
        if b > 1e-9:
            most = min(most, c / b)
        elif b < -1e-9:
            least = max(least, c / b)
        elif c < 0:
            return None
    if least > most or math.isinf(most):
        return None
    lo = max((c - b * most) / a for a, b, c in lower)
    hi = min((c - b * most) / a for a, b, c in upper)
    return most, lo, hi


def plan_crop(box, export_size, dimensions, orientation, crop, left=MARGIN, right=MARGIN,
              up=VERTICAL_MARGIN, down=VERTICAL_MARGIN, limits=(), middle=None,
              aspect=ASPECT, ratio="16:9"):
    """Plan a crop around an aircraft, with the fuselage on its horizontal centre line.

    box          (x0, y0, x1, y1) in export px
    export_size  (width, height) of the export, which shows the current crop
    dimensions   getRawMetadata("dimensions") of the uncropped photo
    orientation  getDevelopSettings().orientation, may be empty or None
    crop         the current Crop
    left, right  space wanted on each side as displayed, x aircraft length
    up, down     least space above and below, x aircraft height
    limits       (nx, ny, c): the crop stays where nx * x + ny * y <= c, in export px
    middle       height of the fuselage's centre in export px; None = the box centre
    aspect       width / height of the displayed crop
    ratio        its name, for the review reason
    """
    if orientation not in ORIENTATIONS:
        return Plan(reasons=["orientation unknown"])
    frame = find_frame(dimensions, orientation, crop, export_size)
    if frame is None:
        return Plan(reasons=["photo size does not match its crop settings"])

    ew, eh = export_size
    if (box[0] <= EDGE_TOLERANCE or box[1] <= EDGE_TOLERANCE
            or box[2] >= ew - EDGE_TOLERANCE or box[3] >= eh - EDGE_TOLERANCE):
        return Plan(reasons=["aircraft cut off at the edge"])

    m = ORIENTATIONS[orientation]
    mt = _transpose(m)
    r = _rotation(crop.angle)
    r_inv = _rotation(-crop.angle)
    width, height = frame
    centre, size = crop_rect(crop, width, height)

    # "View" coordinates: the displayed, straightened photo in full-res px,
    # with the origin at the centre of the current crop.
    view_w, view_h = _swap_if_rotated(m, *size)
    x0 = (box[0] / ew - 0.5) * view_w
    x1 = (box[2] / ew - 0.5) * view_w
    y0 = (box[1] / eh - 0.5) * view_h
    y1 = (box[3] / eh - 0.5) * view_h
    bw, bh = x1 - x0, y1 - y0
    fy = (y0 + y1) / 2 if middle is None else min(max((middle / eh - 0.5) * view_h, y0), y1)
    reach = max(fy - y0, y1 - fy)  # from the fuselage to the farther of top and bottom

    def to_stored(q):
        dx, dy = _apply(r, *_apply(mt, *q))
        return centre[0] + dx, centre[1] + dy

    def to_view(p):
        return _apply(m, *_apply(r_inv, p[0] - centre[0], p[1] - centre[1]))

    def half_extent(w):
        """Half size of the upright box around a rotated crop of view width w."""
        sw, sh = _swap_if_rotated(m, w, w / aspect)
        c, s = abs(r[0][0]), abs(r[1][0])
        return (sw * c + sh * s) / 2, (sw * s + sh * c) / 2

    # The limits in view coordinates, with (nx, ny) of length 1.
    edges = []
    for nx, ny, c in limits:
        c -= nx * ew / 2 + ny * eh / 2
        nx, ny = nx * ew / view_w, ny * eh / view_h
        size_n = math.hypot(nx, ny)
        edges.append((nx / size_n, ny / size_n, c / size_n))

    def past(q, w, limit):
        """How far the corners of a crop are past a limit (negative = inside)."""
        nx, ny, c = limit
        return nx * q[0] + ny * q[1] + (abs(nx) * w + abs(ny) * w / aspect) / 2 - c

    def keep_visible(q, w):
        """Move a crop centre inside each limit in turn."""
        for limit in edges:
            over = max(0.0, past(q, w, limit))
            q = q[0] - limit[0] * over, q[1] - limit[1] * over
        return q

    def clamp(v, lo, hi):
        return (lo + hi) / 2 if lo > hi else min(max(v, lo), hi)

    wide = (1 + left + right) * bw

    def wanted_x(w):
        """Crop centre that shares the space beside the aircraft as asked."""
        if w >= wide or left + right == 0:  # any extra is shared equally
            return (x0 + x1) / 2 + (right - left) * bw / 2
        return x0 - (w - bw) * left / (left + right) + w / 2

    def centred(target, smallest):
        """(w, q): the widest crop up to `target` whose centre line is at the
        fuselage, or None."""
        p = to_stored((0, fy))
        d = to_stored((1, fy))[0] - p[0], to_stored((1, fy))[1] - p[1]
        unit = half_extent(1)
        rules = [(0, 1, target),
                 (-1, -0.5, -x1 + 0.01), (1, -0.5, x0 + 0.01)]  # aircraft inside
        for i, size_i in enumerate((width, height)):  # crop inside the photo
            rules.append((-d[i], unit[i], p[i] + 0.01))
            rules.append((d[i], unit[i], size_i - p[i] + 0.01))
        for nx, ny, c in edges:
            rules.append((nx, (abs(nx) + abs(ny) / aspect) / 2, c - ny * fy + 0.01))
        best = _widest(rules)
        if best is None or best[0] < smallest - 0.5:
            return None
        w, lo, hi = best
        return w, (clamp(wanted_x(w), lo, hi), fy)

    def place(w):
        """Crop centre nearest the wanted one that keeps the aircraft inside the
        crop and the crop inside the photo; None if there is none."""
        h = w / aspect
        ex, ey = half_extent(w)
        q = (wanted_x(w), clamp(fy, y1 - h / 2, y0 + h / 2))
        for _ in range(500):  # alternate between the two constraints
            p = to_stored(q)
            inside = (clamp(p[0], ex, width - ex), clamp(p[1], ey, height - ey))
            if math.dist(p, inside) < 0.01 and all(past(q, w, e) < 0.01 for e in edges):
                return q
            v = keep_visible(to_view(inside), w)
            last, q = q, (clamp(v[0], x1 - w / 2, x0 + w / 2),
                          clamp(v[1], y1 - h / 2, y0 + h / 2))
            if math.dist(q, last) < 1e-4:
                return None  # settled where the constraints cannot all be met
        return None

    # room for the fin and the gear around a centred fuselage
    half = max(fy - y0 + up * bh, y1 - fy + down * bh)
    target = max(wide, aspect * 2 * half)
    off_centre = False
    found = centred(target, max(bw, aspect * 2 * reach))
    if found:
        w, q = found
    else:  # no size can centre the fuselage: keep the whole aircraft in the crop
        off_centre = True
        target = max(wide, aspect * (1 + up + down) * bh)
        smallest = max(bw, aspect * bh)  # aircraft exactly fills the crop
        unit_x, unit_y = half_extent(1)
        largest = min(width / 2 / unit_x, height / 2 / unit_y)
        w = min(target, largest)
        q = place(w) if w >= smallest - 0.5 else None
        step = (w - smallest) / 200
        while q is None and step > 0 and w - step >= smallest - 0.5:
            w -= step
            q = place(w)
        if q is None:
            return Plan(reasons=[f"aircraft cannot fit whole in {ratio}"])

    def short(space, asked, size):
        return space < (asked - MARGIN_TOLERANCE) * size

    reasons = []
    if short(x0 - (q[0] - w / 2), left, bw):
        reasons.append(f"less than {left:.0%} space on the left")
    if short((q[0] + w / 2) - x1, right, bw):
        reasons.append(f"less than {right:.0%} space on the right")
    if not reasons and w < target - 0.5:  # tightened, but only above or below is short
        if short(y0 - (q[1] - w / aspect / 2), up, bh):
            reasons.append(f"less than {up:.0%} space above")
        if short((q[1] + w / aspect / 2) - y1, down, bh):
            reasons.append(f"less than {down:.0%} space below")
    if off_centre:
        reasons.append("fuselage not centered vertically")
    if max(w, w / aspect) < MIN_SIDE - 0.5:
        reasons.append("crop under 1920 px on its long side")

    px, py = to_stored(q)
    sw, sh = _swap_if_rotated(m, w, w / aspect)
    dx, dy = _apply(r, sw / 2, sh / 2)

    def unit(v):
        return min(max(v, 0.0), 1.0)  # remove floating-point noise at the edges

    return Plan(Crop(unit((px - dx) / width), unit((py - dy) / height),
                     unit((px + dx) / width), unit((py + dy) / height),
                     crop.angle), reasons)
