"""Exact coordinates from Lake County's public address points.

Every address is looked up once and cached in state/geocode.json. An address the county layer cannot match gets no
coordinates: the event is listed but not pinned, and the run report names it so the address can be fixed in venues.json.
"""

import json
import re
import urllib.parse

from common import STATE, get, read_json, write_json

LAYER = "https://gis.lakecountyfl.gov/lakegis/rest/services/OpenData/OpenData1/MapServer/11/query"
CACHE_FILE = STATE / "geocode.json"
VENUES_FILE = STATE.parent / "venues.json"

WORDS = {
    "STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "DRIVE": "DR", "BOULEVARD": "BLVD", "HIGHWAY": "HWY",
    "PARKWAY": "PKWY", "LANE": "LN", "COURT": "CT", "PLACE": "PL", "CIRCLE": "CIR", "TRAIL": "TRL",
    "FIRST": "1ST", "SECOND": "2ND", "THIRD": "3RD", "FOURTH": "4TH", "FIFTH": "5TH", "SIXTH": "6TH",
    "SEVENTH": "7TH", "EIGHTH": "8TH", "NINTH": "9TH", "TENTH": "10TH",
}
SKIP = {"N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST", "ST", "AVE", "RD", "DR", "BLVD", "HWY", "PKWY", "LN",
        "CT", "PL", "CIR", "TRL", "US", "SR", "CR", "STATE", "COUNTY", "U", "FL", "CLERMONT", "SUITE", "STE", "UNIT"}


class Geocoder:
    def __init__(self):
        self.cache = read_json(CACHE_FILE, {})
        self.venues = read_json(VENUES_FILE, [])
        self.misses = set()
        self.lookups = 0

    def save(self):
        write_json(CACHE_FILE, dict(sorted(self.cache.items())))

    def venue(self, text):
        """A known venue named in the text, or None."""
        low = (text or "").lower()
        for v in self.venues:
            if any(alias in low for alias in v["match"]):
                return v
        return None

    def locate(self, address):
        """(lat, lng) for a street address, or (None, None)."""
        key = normalize(address)
        if not key:
            return None, None
        hit = self.cache.get(key)
        if not hit:  # misses are not cached: a fixed address in venues.json or a new county point is picked up next run
            hit = self._query(key)
            if hit:
                self.cache[key] = hit
        if not hit:
            self.misses.add(address.strip())
            return None, None
        return hit[0], hit[1]

    def _query(self, key):
        number, rest = key.split(" ", 1)
        tokens = [t for t in rest.split() if t not in SKIP]
        if not tokens:  # "490 WEST AVE": the street's name is a direction word
            tokens = [t for t in rest.split() if t in {"NORTH", "SOUTH", "EAST", "WEST"}]
        if not tokens:  # "US HWY 27": the route number is the street
            tokens = [t for t in rest.split() if t.isdigit()]
        if not tokens:
            return None
        street = max(tokens, key=len)
        where = f"AddressNumber={int(number)} AND FullAddress LIKE '%{street}%'"
        params = urllib.parse.urlencode({
            "where": where, "outFields": "FullAddress,PostalCity", "outSR": "4326",
            "resultRecordCount": "20", "f": "json",
        })
        self.lookups += 1
        data = get(f"{LAYER}?{params}", as_json=True)
        feats = data.get("features") or []
        if not feats:
            return None
        # prefer the building's own point over its units, then the Clermont-area postal cities
        def rank(f):
            a = f["attributes"]
            return ("UNIT" in (a.get("FullAddress") or ""), a.get("PostalCity") != "CLERMONT")
        best = sorted(feats, key=rank)[0]
        return [round(best["geometry"]["y"], 6), round(best["geometry"]["x"], 6)]


def normalize(address):
    """'3700 S. U.S. Highway 27, Clermont FL' -> '3700 S US HWY 27'; None when there is no street number."""
    if not address:
        return None
    a = address.upper().replace(".", "")
    a = re.split(r"\bCLERMONT\b|\bFL\b \d{5}", a)[0]
    # the street is the first part with a house number: "Commission Chambers, 315 W Main St, Tavares" has a room before it
    a = next((part for part in a.split(",") if re.search(r"\b\d{1,6}\s+[A-Z0-9]", part)), "")
    m = re.search(r"\b(\d{1,6})\s+([A-Z0-9][A-Z0-9 '&-]+)", a)
    if not m:
        return None
    words = [WORDS.get(w, w) for w in re.findall(r"[A-Z0-9]+", m.group(2))]
    return f"{m.group(1)} {' '.join(words)}".strip()
