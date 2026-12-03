"""geokit: small geodesy helpers."""

import math
from typing import NamedTuple

__version__ = "2.0.0"
EARTH_RADIUS_KM = 6371.0
KM_PER_MILE = 1.609344


class Point(NamedTuple):
    lat: float
    lon: float


def parse_point(text: str) -> Point:
    """Parse "lat,lon" (spaces allowed) into a Point; ValueError for anything else or out of range."""
    parts = text.split(",")
    if len(parts) != 2:
        raise ValueError(f"not a 'lat,lon' pair: {text!r}")
    lat, lon = float(parts[0]), float(parts[1])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"out of range: {text!r}")
    return Point(lat, lon)


def distance(a: Point, b: Point, *, unit: str = "km") -> float:
    """Great-circle distance between two points (haversine), in "km" or "mi"."""
    if unit not in ("km", "mi"):
        raise ValueError(f"unknown unit: {unit!r}")
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))
    return km if unit == "km" else km / KM_PER_MILE
