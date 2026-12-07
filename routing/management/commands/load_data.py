"""Load data/fuel_stations_geocoded.csv and data/us_places.csv into the database."""
import csv
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from routing.models import FuelStation, Place
from routing.services.geocoding import name_key

DATA_DIR = Path(settings.BASE_DIR) / "data"


class Command(BaseCommand):
    help = "Load fuel stations (cheapest row per OPIS id) and US places for geocoding."

    @transaction.atomic
    def handle(self, *args, **opts):
        stations = {}
        with open(DATA_DIR / "fuel_stations_geocoded.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sid = int(row["opis_id"])
                price = Decimal(row["price"])
                # The price file repeats some stations; keep the cheapest listing.
                if sid not in stations or price < stations[sid].price:
                    stations[sid] = FuelStation(
                        opis_id=sid, name=row["name"], address=row["address"], city=row["city"],
                        state=row["state"], price=price, lat=float(row["lat"]), lon=float(row["lon"]),
                    )
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations.values(), batch_size=2000)

        places, seen = [], set()
        with open(DATA_DIR / "us_places.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                key = (row["state"], name_key(row["name"]))
                if key in seen:
                    continue
                seen.add(key)
                places.append(Place(name=row["name"], name_key=key[1], state=row["state"],
                                    lat=float(row["lat"]), lon=float(row["lon"])))
        Place.objects.all().delete()
        Place.objects.bulk_create(places, batch_size=5000)

        self.stdout.write(self.style.SUCCESS(
            f"Loaded {len(stations)} fuel stations and {len(places)} places."))
