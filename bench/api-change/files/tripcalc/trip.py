"""Trips: stops typed by users as "lat,lon" text."""

from geokit import distance_km, parse_coords

KM_PER_MILE = 1.609344


def stops(texts):
    """The stops that parse, in order; the others are skipped."""
    return [p for p in map(parse_coords, texts) if p is not None]


def trip_length(texts, unit="km"):
    """The length of the trip through the stops, in "km" or "mi", rounded to 0.1."""
    points = stops(texts)
    km = sum(distance_km(*a, *b) for a, b in zip(points, points[1:]))
    return round(km if unit == "km" else km / KM_PER_MILE, 1)
