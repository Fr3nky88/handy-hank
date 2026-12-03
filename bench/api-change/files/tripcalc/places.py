"""The nearest of a few known places."""

from geokit import distance_km, parse_coords

PLACES = {"Turin": "45.0703,7.6869", "Milan": "45.4642,9.1900", "Genoa": "44.4056,8.9463"}


def nearest(text):
    """The name of the place nearest to "lat,lon", or None when the text does not parse."""
    here = parse_coords(text)
    if here is None:
        return None
    lat, lon = here
    return min(PLACES, key=lambda name: distance_km(lat, lon, *parse_coords(PLACES[name])))
