"""
One call to the public OSRM server for the driving route between two points.
OSRM is free and needs no API key. The full route geometry comes back in that
single response, so the rest of the work (stations, costs, map) happens locally.
"""
import requests
from django.conf import settings


class RoutingError(RuntimeError):
    pass


METERS_PER_MILE = 1609.344


def fetch_route(start, finish, session=None):
    """start/finish: objects with .lat/.lon. Returns dict with coords [(lat, lon)], miles, hours."""
    cfg = settings.FUEL_PLANNER
    url = (
        f"{cfg['OSRM_URL'].rstrip('/')}/route/v1/driving/"
        f"{start.lon:.6f},{start.lat:.6f};{finish.lon:.6f},{finish.lat:.6f}"
    )
    params = {"overview": "full", "geometries": "geojson", "alternatives": "false", "steps": "false"}
    http = session or requests
    try:
        resp = http.get(url, params=params, timeout=cfg["ROUTE_TIMEOUT_SECONDS"])
    except requests.RequestException as exc:
        raise RoutingError(f"Routing service unreachable: {exc}") from exc
    if resp.status_code != 200:
        raise RoutingError(f"Routing service returned HTTP {resp.status_code}.")
    data = resp.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(f"No route found ({data.get('code')}).")

    route = data["routes"][0]
    coords = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
    return {
        "coords": coords,
        "miles": route["distance"] / METERS_PER_MILE,
        "hours": route["duration"] / 3600.0,
    }
