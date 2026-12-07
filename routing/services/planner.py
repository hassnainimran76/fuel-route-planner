"""Glue: geocode -> one routing call -> stations on the corridor -> cheapest plan -> response."""
import hashlib
import json

from django.conf import settings
from django.core.cache import cache

from .corridor import stations_along_route
from .geo import cumulative_miles, simplify
from .geocoding import geocode
from .optimizer import plan_fuel
from .routing_api import fetch_route


STRATEGIES = {
    # purchases smaller than this many gallons are merged into a neighbouring stop
    "practical": 15.0,
    "cheapest": 0.0,
}


def _cache_key(start, finish, start_tank, corridor, strategy):
    raw = json.dumps([round(start.lat, 5), round(start.lon, 5), round(finish.lat, 5),
                      round(finish.lon, 5), start_tank, corridor, strategy])
    return "fuelplan:" + hashlib.sha1(raw.encode()).hexdigest()[:20]


def _route_key(start, finish):
    raw = json.dumps([round(start.lat, 5), round(start.lon, 5), round(finish.lat, 5), round(finish.lon, 5)])
    return "route:" + hashlib.sha1(raw.encode()).hexdigest()[:20]


def build_plan(start_text, finish_text, start_tank="full", corridor_miles=None, strategy="practical"):
    cfg = settings.FUEL_PLANNER
    max_range = cfg["MAX_RANGE_MILES"]
    mpg = cfg["MPG"]
    corridor = float(corridor_miles or cfg["CORRIDOR_MILES"])

    start = geocode(start_text)
    finish = geocode(finish_text)
    key = _cache_key(start, finish, start_tank, corridor, strategy)
    cached = cache.get(key)
    if cached:
        return {**cached, "cached": True}

    # The only external call. Cached per start/finish pair, so changing the
    # tank/strategy/corridor options re-plans without calling the routing API again.
    rkey = _route_key(start, finish)
    route = cache.get(rkey)
    if route is None:
        route = fetch_route(start, finish)
        cache.set(rkey, route, cfg["ROUTE_CACHE_SECONDS"])
    coords = route["coords"]
    geom_miles = cumulative_miles(coords)[-1] or 1.0
    scale = route["miles"] / geom_miles                     # align mile markers with OSRM distance

    on_route = stations_along_route(coords, corridor, mile_scale=scale)
    start_range = max_range if start_tank == "full" else 0.0
    plan = plan_fuel(on_route, route["miles"], max_range, mpg, start_range=start_range,
                     min_stop_gallons=STRATEGIES[strategy])
    cheapest = plan if strategy == "cheapest" else plan_fuel(
        on_route, route["miles"], max_range, mpg, start_range=start_range, min_stop_gallons=0.0)

    stops = []
    for p in plan.purchases:
        rs = plan.stations[p.index]
        st = rs.station
        gallons = p.gallons(mpg)
        stops.append({
            "stop_number": len(stops) + 1,
            "route_mile": round(rs.mile, 1),
            "opis_id": st.opis_id,
            "name": st.name,
            "address": st.address,
            "city": st.city,
            "state": st.state,
            "lat": st.lat,
            "lon": st.lon,
            "off_route_miles": round(rs.offset, 1),
            "price_per_gallon": round(rs.price, 3),
            "gallons": round(gallons, 2),
            "cost": round(gallons * rs.price, 2),
        })

    trip_gallons = route["miles"] / mpg
    result = {
        "start": start.as_dict(),
        "finish": finish.as_dict(),
        "distance_miles": round(route["miles"], 1),
        "drive_time_hours": round(route["hours"], 2),
        "vehicle": {"max_range_miles": max_range, "mpg": mpg, "start_tank": start_tank},
        "strategy": strategy,
        "assumptions": [
            f"Vehicle starts with a {'full' if start_tank == 'full' else 'empty'} tank "
            f"({max_range} mile range, {mpg} mpg).",
            "Fuel cost counts only fuel bought on this trip; the plan buys just enough to finish.",
            f"Stations within {corridor:g} miles of the route are considered; each station is "
            "placed at its city's centre because the price file has no coordinates.",
            f"Strategy 'practical' moves top-ups under {STRATEGIES['practical']:g} gallons into a "
            "neighbouring stop when the tank allows; 'cheapest' is the strict minimum-cost plan.",
        ],
        "fuel_stops": stops,
        "total_fuel_cost": round(plan.total_cost, 2),
        "cheapest_possible_cost": round(cheapest.total_cost, 2),
        "cheapest_possible_stops": len(cheapest.purchases),
        "total_gallons_purchased": round(plan.total_gallons, 2),
        "trip_gallons_used": round(trip_gallons, 2),
        "stations_considered": len(on_route),
        "route": {
            "type": "LineString",
            "coordinates": [[round(lon, 5), round(lat, 5)] for lat, lon in simplify(coords)],
        },
        "map_key": key.split(":", 1)[1],
        "cached": False,
    }
    cache.set(key, result, cfg["ROUTE_CACHE_SECONDS"])
    cache.set("fuelmap:" + result["map_key"], result, cfg["ROUTE_CACHE_SECONDS"])
    return result


def get_cached_plan(map_key):
    return cache.get("fuelmap:" + map_key)

