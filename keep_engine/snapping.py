"""Snapping: while you drag or resize a note it jumps into line with nearby notes and the
screen edges, leaving an even gap. Plain integer maths so it can be tested without Qt.

A rectangle is (x, y, w, h) of the visible card, without the shadow around it.
"""
from __future__ import annotations

Rect = tuple[int, int, int, int]

DEFAULTS = {"enabled": True, "gap": 10, "distance": 12}
GAP_MIN, GAP_MAX = 0, 40
DIST_MIN, DIST_MAX = 4, 40


def normalize(raw) -> dict:
    s = dict(DEFAULTS)
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
                s[k] = v
    s["gap"] = max(GAP_MIN, min(GAP_MAX, s["gap"]))
    s["distance"] = max(DIST_MIN, min(DIST_MAX, s["distance"]))
    return s


def _space(a0: int, a1: int, b0: int, b1: int) -> int:
    """Empty space between the ranges a0..a1 and b0..b1 (0 when they overlap)."""
    return max(0, b0 - a1, a0 - b1)


def _nearest(value: int, candidates: list[int], dist: int) -> int:
    best, best_d = value, dist + 1
    for c in candidates:
        d = abs(c - value)
        if d < best_d:
            best, best_d = c, d
    return best


def _areas_touching(r: Rect, areas: list[Rect], dist: int) -> list[Rect]:
    x, y, w, h = r
    return [a for a in areas
            if _space(x, x + w, a[0], a[0] + a[2]) <= dist and _space(y, y + h, a[1], a[1] + a[3]) <= dist]


def snap_move(r: Rect, others: list[Rect], areas: list[Rect], gap: int, dist: int) -> tuple[int, int]:
    """Where to put a note that is being dragged to r. Returns its new (x, y).

    Next to a note: a gap of `gap` between them, and tops or bottoms line up.
    Above or below a note: the same gap, and left or right sides line up.
    At a screen edge: the same gap from the edge of the work area (the taskbar stays free).
    """
    x, y, w, h = r
    xs: list[int] = []
    ys: list[int] = []
    for ox, oy, ow, oh in others:
        beside = _space(y, y + h, oy, oy + oh) <= gap + dist      # level with it: can sit left or right
        stacked = _space(x, x + w, ox, ox + ow) <= gap + dist     # in its column: can sit above or below
        if beside:
            xs += [ox + ow + gap, ox - gap - w]
        if stacked:
            ys += [oy + oh + gap, oy - gap - h]
        if beside and stacked:
            xs += [ox, ox + ow - w]
            ys += [oy, oy + oh - h]
    for ax, ay, aw, ah in _areas_touching(r, areas, dist):
        xs += [ax + gap, ax + aw - gap - w]
        ys += [ay + gap, ay + ah - gap - h]
    return _nearest(x, xs, dist), _nearest(y, ys, dist)


def snap_resize(r: Rect, others: list[Rect], areas: list[Rect], gap: int, dist: int,
                min_w: int, min_h: int) -> tuple[int, int]:
    """New (w, h) for a note whose bottom-right corner is being dragged. Its top-left stays put."""
    x, y, w, h = r
    rights: list[int] = []
    bottoms: list[int] = []
    for ox, oy, ow, oh in others:
        beside = _space(y, y + h, oy, oy + oh) <= gap + dist
        stacked = _space(x, x + w, ox, ox + ow) <= gap + dist
        if beside:
            rights.append(ox - gap)           # stop a gap short of the note on the right
        if stacked:
            bottoms.append(oy - gap)          # stop a gap short of the note below
        if beside and stacked:
            rights.append(ox + ow)            # line up with its right side
            bottoms.append(oy + oh)           # line up with its bottom
    for ax, ay, aw, ah in _areas_touching(r, areas, dist):
        rights.append(ax + aw - gap)
        bottoms.append(ay + ah - gap)
    right = _nearest(x + w, [c for c in rights if c - x >= min_w], dist)
    bottom = _nearest(y + h, [c for c in bottoms if c - y >= min_h], dist)
    return right - x, bottom - y
