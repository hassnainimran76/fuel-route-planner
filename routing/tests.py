from dataclasses import dataclass
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase

from .models import FuelStation, Place
from .services.geocoding import GeocodeError, geocode
from .services.optimizer import NoFeasiblePlan, plan_fuel


@dataclass
class S:
    mile: float
    price: float


class OptimizerTests(TestCase):
    def test_no_stop_when_trip_fits_in_tank(self):
        plan = plan_fuel([S(100, 3.0)], total_miles=400, max_range=500, mpg=10)
        self.assertEqual(plan.purchases, [])
        self.assertEqual(plan.total_cost, 0)

    def test_buys_just_enough_to_finish(self):
        # 700 miles, full tank covers 500, one station at mile 300 -> buy 200 miles = 20 gal
        plan = plan_fuel([S(300, 3.0)], total_miles=700, max_range=500, mpg=10)
        self.assertEqual(len(plan.purchases), 1)
        self.assertAlmostEqual(plan.total_gallons, 20)
        self.assertAlmostEqual(plan.total_cost, 60)

    def test_prefers_cheaper_station_ahead(self):
        # Expensive station at 200, cheap at 450. Start full: drive to 450 without buying at 200.
        stations = [S(200, 4.0), S(450, 2.0)]
        plan = plan_fuel(stations, total_miles=900, max_range=500, mpg=10)
        self.assertEqual([p.index for p in plan.purchases], [1])
        self.assertAlmostEqual(plan.total_gallons, 40)      # 450 miles left after mile 450 minus 50 in tank
        self.assertAlmostEqual(plan.total_cost, 80)

    def test_fills_up_when_next_stations_are_pricier(self):
        # Cheap at 100: fill there (500 miles) because the only other station is expensive.
        stations = [S(100, 2.0), S(550, 5.0)]
        plan = plan_fuel(stations, total_miles=800, max_range=500, mpg=10)
        bought = {p.index: p.gallons(10) for p in plan.purchases}
        self.assertAlmostEqual(bought[0], 10)               # top up the 100 miles used to reach it
        # arrive at 550 with 50 miles left, 250 to go -> buy 200 miles = 20 gal
        self.assertAlmostEqual(bought[1], 20)

    def test_empty_start_must_buy_at_first_station(self):
        stations = [S(0, 3.0), S(300, 3.0)]
        plan = plan_fuel(stations, total_miles=600, max_range=500, mpg=10, start_range=0)
        self.assertAlmostEqual(plan.total_gallons, 60)

    def test_gap_longer_than_range_is_reported(self):
        with self.assertRaises(NoFeasiblePlan):
            plan_fuel([S(100, 3.0), S(700, 3.0)], total_miles=1200, max_range=500, mpg=10)

    def test_practical_mode_merges_tiny_top_ups(self):
        # Strict plan stops at 480 (2.99) for a few gallons before the cheaper 490 (2.98).
        stations = [S(470, 3.00), S(480, 2.99), S(490, 2.98)]
        strict = plan_fuel(stations, total_miles=900, max_range=500, mpg=10)
        practical = plan_fuel(stations, total_miles=900, max_range=500, mpg=10, min_stop_gallons=15)
        self.assertLessEqual(len(practical.purchases), len(strict.purchases))
        self.assertAlmostEqual(practical.total_gallons, strict.total_gallons)
        self.assertLess(practical.total_cost - strict.total_cost, 1.0)


class GeocodeTests(TestCase):
    def setUp(self):
        Place.objects.create(name="Dallas", name_key="dallas", state="TX", lat=32.78, lon=-96.80)
        Place.objects.create(name="St. Louis", name_key="stlouis", state="MO", lat=38.63, lon=-90.24)

    def test_city_state(self):
        loc = geocode("Dallas, TX")
        self.assertAlmostEqual(loc.lat, 32.78)

    def test_full_state_name_and_saint(self):
        self.assertEqual(geocode("Saint Louis, Missouri").label, "St. Louis, MO")

    def test_lat_lon(self):
        self.assertAlmostEqual(geocode("40.7,-74.0").lon, -74.0)

    def test_rejects_outside_usa(self):
        with self.assertRaises(GeocodeError):
            geocode("51.5,-0.12")

    def test_unknown_city(self):
        with self.assertRaises(GeocodeError):
            geocode("Atlantis, TX")


def fake_route(start, finish, session=None):
    # Straight line along latitude 35 from lon -100 to about -88.9 (~620 miles)
    coords = [(35.0, -100.0 + i * 0.1) for i in range(112)]
    return {"coords": coords, "miles": 625.0, "hours": 9.5}


class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        Place.objects.create(name="Westtown", name_key="westtown", state="OK", lat=35.0, lon=-100.0)
        Place.objects.create(name="Easttown", name_key="easttown", state="TN", lat=35.0, lon=-88.9)
        FuelStation.objects.create(opis_id=1, name="Cheap Stop", address="I-40", city="Mid",
                                   state="AR", price=Decimal("2.50"), lat=35.02, lon=-94.0)
        FuelStation.objects.create(opis_id=2, name="Far Away", address="x", city="Nowhere",
                                   state="KS", price=Decimal("1.00"), lat=38.5, lon=-97.0)

    @mock.patch("routing.services.planner.fetch_route", side_effect=fake_route)
    def test_route_plan(self, fetch):
        r = self.client.get("/api/route/", {"start": "Westtown, OK", "finish": "Easttown, TN"})
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertEqual(len(data["fuel_stops"]), 1)
        stop = data["fuel_stops"][0]
        self.assertEqual(stop["name"], "Cheap Stop")              # off-corridor cheaper one ignored
        self.assertAlmostEqual(stop["gallons"], 12.5, places=1)   # 625 - 500 miles / 10 mpg
        self.assertEqual(data["route"]["type"], "LineString")
        self.assertIn("/route/map/", data["map_url"])

        # second request is served from cache: still exactly one routing call
        self.client.get("/api/route/", {"start": "Westtown, OK", "finish": "Easttown, TN"})
        self.client.get("/api/route/", {"start": "Westtown, OK", "finish": "Easttown, TN",
                                        "strategy": "cheapest"})
        self.assertEqual(fetch.call_count, 1)

        page = self.client.get(data["map_url"])
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Cheap Stop")

    def test_post_json(self):
        with mock.patch("routing.services.planner.fetch_route", side_effect=fake_route):
            r = self.client.post("/api/route/", {"start": "Westtown, OK", "finish": "Easttown, TN"},
                                 content_type="application/json")
        self.assertEqual(r.status_code, 200)

    def test_validation_errors(self):
        self.assertEqual(self.client.get("/api/route/", {"start": "Westtown, OK"}).status_code, 400)
        self.assertEqual(self.client.get("/api/route/", {"start": "Nope, OK", "finish": "Easttown, TN"}).status_code, 400)
        self.assertEqual(self.client.get("/api/route/", {"start": "Westtown, OK", "finish": "Easttown, TN",
                                                         "strategy": "fast"}).status_code, 400)
