"""
Turn a user's location text into coordinates without calling an external API.

Accepted inputs:
  "Chicago, IL"            city + 2-letter state (looked up in the US Census places table)
  "Chicago, Illinois"      full state names work too
  "41.8781,-87.6298"       raw latitude,longitude
"""
import re
from dataclasses import dataclass

from ..models import Place

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
STATE_CODES = set(STATE_NAMES.values())

# The 48 contiguous states + DC, roughly. Used to reject coordinates outside the USA.
USA_BBOX = (24.0, -125.0, 49.6, -66.5)  # min_lat, min_lon, max_lat, max_lon
LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


class GeocodeError(ValueError):
    pass


@dataclass
class Location:
    query: str
    label: str
    lat: float
    lon: float

    def as_dict(self):
        return {"query": self.query, "label": self.label, "lat": round(self.lat, 6), "lon": round(self.lon, 6)}


def name_key(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"^(saint|st\.?)\s+", "st ", s)
    s = re.sub(r"^(ft\.?)\s+", "fort ", s)
    s = re.sub(r"^(mt\.?)\s+", "mount ", s)
    s = re.sub(r"[^a-z0-9]", "", s)
    return s


def in_usa(lat, lon) -> bool:
    min_lat, min_lon, max_lat, max_lon = USA_BBOX
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def geocode(text: str) -> Location:
    if not text or not text.strip():
        raise GeocodeError("Location is empty.")
    text = text.strip()

    m = LATLON.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not in_usa(lat, lon):
            raise GeocodeError(f"'{text}' is outside the continental USA.")
        return Location(text, f"{lat:.4f},{lon:.4f}", lat, lon)

    if "," not in text:
        raise GeocodeError(f"Use 'City, ST' (e.g. 'Dallas, TX') or 'lat,lon'. Got '{text}'.")
    city, state = [p.strip() for p in text.rsplit(",", 1)]
    st = state.upper() if state.upper() in STATE_CODES else STATE_NAMES.get(state.lower())
    if not st:
        raise GeocodeError(f"Unknown US state '{state}'.")
    if st in {"AK", "HI"}:
        raise GeocodeError("Only the contiguous USA is supported (no road route to AK/HI).")

    place = Place.objects.filter(state=st, name_key=name_key(city)).first()
    if not place:
        raise GeocodeError(f"Could not find '{city}, {st}'. Check the spelling or pass 'lat,lon'.")
    return Location(text, f"{place.name}, {place.state}", place.lat, place.lon)
