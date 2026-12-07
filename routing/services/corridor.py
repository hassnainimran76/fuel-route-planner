"""
Find the fuel stations that sit along a route.

1. Pull only stations inside the route's bounding box (+ corridor margin) from the DB.
2. Densify the route to a point every mile and put the points in a coarse grid.
3. For each station, check the points in its grid cell and the 8 neighbours,
   keep it if it is within `corridor_miles` of the route, and record the mile
   marker where it is closest. That mile marker is what the optimizer uses.
"""
import math
from collections import defaultdict
from dataclasses import dataclass

from ..models import FuelStation
from .geo import densify, haversine

CELL_DEG = 0.25  # ~17 miles of latitude; larger than any corridor we allow


@dataclass
class RouteStation:
    station: FuelStation
    mile: float          # distance along the route where the station is closest
    offset: float        # straight-line miles from the route at that point
    price: float


def _cell(lat, lon):
    return (math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG))


def stations_along_route(coords, corridor_miles, mile_scale=1.0):
    """
    coords: route as [(lat, lon)].
    mile_scale: multiply geometric miles by this so mile markers match the
    routing service's reported distance.
    Returns RouteStation list sorted by mile.
    """
    points, miles = densify(coords, step_miles=1.0)

    grid = defaultdict(list)
    for idx, (lat, lon) in enumerate(points):
        grid[_cell(lat, lon)].append(idx)

    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    margin_lat = corridor_miles / 69.0
    mid_lat = math.radians((min(lats) + max(lats)) / 2)
    margin_lon = corridor_miles / (69.0 * max(0.2, math.cos(mid_lat)))
    candidates = FuelStation.objects.filter(
        lat__gte=min(lats) - margin_lat, lat__lte=max(lats) + margin_lat,
        lon__gte=min(lons) - margin_lon, lon__lte=max(lons) + margin_lon,
    ).only("id", "opis_id", "name", "address", "city", "state", "price", "lat", "lon")

    found = []
    for st in candidates:
        cy, cx = _cell(st.lat, st.lon)
        best_d, best_i = None, None
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for i in grid.get((cy + dy, cx + dx), ()):
                    d = haversine(st.lat, st.lon, points[i][0], points[i][1])
                    if best_d is None or d < best_d:
                        best_d, best_i = d, i
        if best_d is not None and best_d <= corridor_miles:
            found.append(RouteStation(st, miles[best_i] * mile_scale, best_d, float(st.price)))

    found.sort(key=lambda r: (r.mile, r.price))
    return found
