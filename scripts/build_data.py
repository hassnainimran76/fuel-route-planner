"""
One-off data preparation.

Reads the fuel price CSV from the assessment and the US Census Gazetteer files
(places + county subdivisions), and writes two small CSVs that the app uses:

  data/us_places.csv              name, state, lat, lon   (for geocoding inputs offline)
  data/fuel_stations_geocoded.csv the fuel stations with lat/lon added

Stations are placed at the centre of their city (the price file has no
coordinates). Stations outside the USA (Canadian provinces) are dropped,
because routes are USA-only.

Usage:
  python scripts/build_data.py <fuel_prices.csv> <gazetteer_dir>
"""
import csv
import re
import sys
from pathlib import Path

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
    "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT",
    "VT", "VA", "WA", "WV", "WI", "WY",
}

SUFFIX = re.compile(
    r"\s+(city|town|village|cdp|borough|municipality|township|charter township|plantation|"
    r"unorganized territory|city and borough)$",
    re.I,
)

# Consolidated city-county governments whose Gazetteer name differs from the common name.
ALIASES = {
    ("IN", "indianapolis"): ("IN", "indianapolis city balance"),
    ("GA", "augusta"): ("GA", "augustarichmond county consolidated government balance"),
    ("GA", "macon"): ("GA", "maconbibb county"),
    ("GA", "athens"): ("GA", "athensclarke county unified government balance"),
    ("GA", "columbus"): ("GA", "columbus"),
    ("KY", "louisville"): ("KY", "louisvillejefferson county metro government balance"),
    ("KY", "lexington"): ("KY", "lexingtonfayette urban county"),
    ("TN", "nashville"): ("TN", "nashvilledavidson metropolitan government balance"),
    ("ID", "boise"): ("ID", "boise city"),
    ("MT", "butte"): ("MT", "buttesilver bow balance"),
    ("MT", "anaconda"): ("MT", "anacondadeer lodge county"),
}
ALIASES = {(a[0], a[1].replace(" ", "")): (b[0], b[1].replace(" ", "")) for a, b in ALIASES.items()}


def norm(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"^(saint|st\.?)\s+", "st ", s)
    s = re.sub(r"^(ft\.?)\s+", "fort ", s)
    s = re.sub(r"^(mt\.?)\s+", "mount ", s)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    # "Mc Calla" / "McCalla", "De Forest" / "DeForest": compare without spaces
    return re.sub(r"\s+", "", s)


def load_gazetteer(gaz_dir: Path):
    index = {}
    rows_out = []
    for fn in ("2023_Gaz_place_national.txt", "2023_Gaz_cousubs_national.txt"):
        with open(gaz_dir / fn, encoding="latin-1") as f:
            reader = csv.reader(f, delimiter="\t")
            hdr = [h.strip() for h in next(reader)]
            i_st, i_name = hdr.index("USPS"), hdr.index("NAME")
            i_lat, i_lon = hdr.index("INTPTLAT"), hdr.index("INTPTLONG")
            for row in reader:
                st = row[i_st].strip()
                if st not in US_STATES:
                    continue
                raw = row[i_name].strip()
                clean = SUFFIX.sub("", raw)
                lat, lon = float(row[i_lat]), float(row[i_lon].strip())
                for key in {(st, norm(clean)), (st, norm(raw))}:
                    if key not in index:
                        index[key] = (lat, lon)
                        if fn.startswith("2023_Gaz_place") and key[1] == norm(clean):
                            rows_out.append((clean, st, lat, lon))
    return index, rows_out


def main():
    fuel_csv, gaz_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir = Path(__file__).resolve().parent.parent / "data"
    out_dir.mkdir(exist_ok=True)

    index, places = load_gazetteer(gaz_dir)

    with open(out_dir / "us_places.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "state", "lat", "lon"])
        for name, st, lat, lon in places:
            w.writerow([name, st, f"{lat:.6f}", f"{lon:.6f}"])

    total = kept = non_us = 0
    unmatched = {}
    with open(fuel_csv, encoding="utf-8") as f, \
         open(out_dir / "fuel_stations_geocoded.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["opis_id", "name", "address", "city", "state", "rack_id", "price", "lat", "lon"])
        for row in csv.DictReader(f):
            total += 1
            st = row["State"].strip()
            if st not in US_STATES:
                non_us += 1
                continue
            key = (st, norm(row["City"]))
            key = ALIASES.get(key, key)
            coords = index.get(key)
            if not coords:
                unmatched[key] = unmatched.get(key, 0) + 1
                continue
            kept += 1
            w.writerow([
                row["OPIS Truckstop ID"].strip(), row["Truckstop Name"].strip(),
                re.sub(r"\s+", " ", row["Address"]).strip(), row["City"].strip(), st,
                row["Rack ID"].strip(), row["Retail Price"].strip(),
                f"{coords[0]:.6f}", f"{coords[1]:.6f}",
            ])

    print(f"rows={total} non_us={non_us} geocoded={kept} unmatched={sum(unmatched.values())}")
    print("top unmatched:", sorted(unmatched.items(), key=lambda x: -x[1])[:15])


if __name__ == "__main__":
    main()
