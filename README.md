# Fuel Route Planner API (Django)

Give it a start and finish inside the USA. It returns the driving route, where to
buy fuel along the way so the trip costs as little as possible, and the total fuel
cost. Vehicle: 500 mile range, 10 miles per gallon. Prices come from the provided
`fuel-prices-for-be-assessment.csv`.

## Quick start

```bash
python -m venv .venv && .venv/Scripts/activate      # or: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_data          # loads 6,418 stations + 31,801 US places (a few seconds)
python manage.py runserver
```

Open http://127.0.0.1:8000/ for a small form, or call the API directly. Opening the API URL
in a browser shows Django REST Framework's browsable view; API clients get plain JSON.
`postman_collection.json` has ready-made requests.

## API

`GET /api/route/?start=New York, NY&finish=Los Angeles, CA`
or `POST /api/route/` with JSON `{"start": "New York, NY", "finish": "Los Angeles, CA"}`

| Parameter | Default | Notes |
|---|---|---|
| `start`, `finish` | required | `"City, ST"`, `"City, State"` or `"lat,lon"` (contiguous USA) |
| `start_tank` | `full` | `full` or `empty` |
| `strategy` | `practical` | `practical` (fewer stops) or `cheapest` (strict minimum cost) |
| `corridor_miles` | `10` | how far off the route a station may be (1-25) |

Response (shortened):

```json
{
  "distance_miles": 2810.5,
  "drive_time_hours": 50.31,
  "fuel_stops": [
    {"stop_number": 1, "route_mile": 396.1, "name": "SHEETZ #639", "city": "Youngstown", "state": "OH",
     "price_per_gallon": 3.059, "gallons": 6.16, "cost": 18.83, "lat": 41.099095, "lon": -80.645902}
  ],
  "total_fuel_cost": 700.79,
  "cheapest_possible_cost": 698.63,
  "total_gallons_purchased": 231.05,
  "route": {"type": "LineString", "coordinates": [[-73.93872, 40.6631], "..."]},
  "map_url": "http://127.0.0.1:8000/route/map/0a641f5fa40a1be7496e/"
}
```

`map_url` opens a Leaflet map of the route with every fuel stop. The map is served
from the cached result, so it does not call the routing service again.

Errors: `400` bad input or unknown place, `422` no feasible plan (a stretch longer
than 500 miles with no station), `502` routing service problem.

## How it works

1. **Geocoding, no external call.** `"City, ST"` is looked up in a table of US Census
   places (`data/us_places.csv`, built from the 2023 Census Gazetteer).
2. **Routing, one external call.** One request to the free public
   [OSRM](https://project-osrm.org/) server returns the full route geometry, distance and
   time. It is cached per start/finish pair, so changing options (tank, strategy, corridor)
   or opening the map does not call it again.
3. **Stations on the route.** The price file has no coordinates, so each station was placed
   at the centre of its city (Census Gazetteer) by `scripts/build_data.py`; 7,296 of the
   7,531 US rows matched (unmatched rows are small unincorporated places), Canadian rows are
   dropped, and duplicate OPIS ids keep their cheapest price (6,418 stations). For a request,
   only stations inside the route's bounding box are read from the DB, the route is densified
   to a point every mile in a coarse grid, and a station is kept if it is within the corridor;
   its mile marker along the route is recorded.
4. **Cheapest plan.** The classic greedy for this problem, which is optimal when any amount of
   fuel can be bought: at each station, if a cheaper station is reachable on a full tank, buy
   just enough to reach the first one; otherwise, if the destination is within range, buy just
   enough to finish; otherwise fill up and go to the cheapest station in range.
5. **Practical plan (default).** The strict plan often adds 1-2 gallon top-ups to save a cent
   per gallon. Purchases under 15 gallons are moved into the neighbouring stop when the tank
   allows. On New York to Los Angeles this gives 9 stops for $700.79 instead of 15 stops for
   $698.63; both numbers are in the response.

Assumptions: the vehicle starts with a full tank (configurable), the cost counts only fuel
bought on the trip, and the plan buys just enough to arrive (not a full tank at the end).

Typical speed on a laptop: 1-3 s for a coast-to-coast route (most of it is the OSRM call),
about 40 ms when the same route is requested again.

## Project layout

```
routing/
  services/geocoding.py    "City, ST" / lat,lon -> coordinates (local)
  services/routing_api.py  the single OSRM call
  services/corridor.py     stations near the route + mile markers
  services/optimizer.py    cheapest refuelling plan (+ practical clean-up)
  services/planner.py      ties it together, caching, response
  views.py                 API view + map page
  management/commands/load_data.py
scripts/build_data.py      one-off: geocode the price file with the Census Gazetteer
data/                      generated CSVs loaded by load_data
```

## Tests

```bash
python manage.py test routing
```

15 tests: optimizer cases (no stop needed, buy-to-finish, skip an expensive station,
fill-up, empty start, infeasible gap, practical merge), geocoding, and the API end to end
with the routing call mocked (also checks that repeat requests make no extra routing call).
