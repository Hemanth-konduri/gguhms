"""Small planar geometry for the pilot survey (no PostGIS needed).

A hostel is a few hundred metres across, so latitude/longitude are projected to
local metres with a flat-earth approximation; the error at that size is well
under a centimetre. Phase 2 moves the production checks into PostGIS.
"""

import math

Point = tuple[float, float]  # (lat, lng)


def to_xy(p: Point, origin: Point) -> tuple[float, float]:
    lat0 = math.radians(origin[0])
    x = (p[1] - origin[1]) * 111_320.0 * math.cos(lat0)
    y = (p[0] - origin[0]) * 110_540.0
    return x, y


def _inside(pt: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _dist_to_segment(pt, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = pt, a, b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def signed_edge_distance(p: Point, polygon: list[Point]) -> float:
    """Metres from the point to the nearest polygon edge: positive inside, negative outside."""
    origin = polygon[0]
    poly = [to_xy(c, origin) for c in polygon]
    pt = to_xy(p, origin)
    d = min(_dist_to_segment(pt, poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))
    return d if _inside(pt, poly) else -d


def median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
