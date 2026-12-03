# Changelog

## 2.0.0

Breaking changes:

- `distance_km(lat1, lon1, lat2, lon2)` is replaced by `distance(a, b, *, unit="km")`, which takes two `Point`s.
  Pass `unit="mi"` for miles.
- `parse_coords(text)` is renamed `parse_point(text)` and returns a `Point` instead of a `(lat, lon)` tuple. It
  raises `ValueError` for text that is not a valid "lat,lon" pair, where `parse_coords` returned `None`.
- `bearing()` is removed.

New:

- `Point`, a named tuple with the fields `lat` and `lon`.

## 1.3.0

- `parse_coords` accepts spaces around the comma.

## 1.2.0

- `distance_km` uses a mean Earth radius of 6371 km.
