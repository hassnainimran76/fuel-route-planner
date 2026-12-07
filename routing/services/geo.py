"""Small geometry helpers. Distances are in statute miles."""
import math

EARTH_RADIUS_MILES = 3958.8


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def cumulative_miles(coords):
    """coords: list of (lat, lon). Returns list of miles from the first point."""
    out = [0.0]
    for (a_lat, a_lon), (b_lat, b_lon) in zip(coords, coords[1:]):
        out.append(out[-1] + haversine(a_lat, a_lon, b_lat, b_lon))
    return out


def densify(coords, step_miles=1.0):
    """
    Return (points, miles) with a point at least every `step_miles` along the line,
    so a station can be matched to the nearest point without missing long straight
    segments (OSRM puts very few points on long interstate stretches).
    """
    points = [coords[0]]
    for (a_lat, a_lon), (b_lat, b_lon) in zip(coords, coords[1:]):
        seg = haversine(a_lat, a_lon, b_lat, b_lon)
        n = int(seg // step_miles)
        for i in range(1, n + 1):
            t = i / (n + 1)
            points.append((a_lat + (b_lat - a_lat) * t, a_lon + (b_lon - a_lon) * t))
        points.append((b_lat, b_lon))
    return points, cumulative_miles(points)


def simplify(coords, max_points=1500):
    """Keep every k-th point (plus the last) so the JSON response stays small."""
    if len(coords) <= max_points:
        return list(coords)
    k = math.ceil(len(coords) / max_points)
    out = coords[::k]
    if out[-1] != coords[-1]:
        out.append(coords[-1])
    return out
