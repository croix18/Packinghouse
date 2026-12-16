"""Rebuild pipeline/schools_ref.json: every Lake County school's id on the district's school platform, joined to the
federal school directory (address, grades, enrollment, coordinates). Run it once a year, or when a school opens.

    python3 tools/refresh_schools.py [year]      # year of the federal directory, default 2023 (the 2023-24 school year)

The ids come from the school list in www.lake.k12.fl.us's own page data; the directory from the Urban Institute's
Education Data API (NCES Common Core of Data). Check the printed matches: a new school with no federal record yet is kept
without address or enrollment, and the OVERRIDE table says where it is.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from common import ROOT, get  # noqa: E402

YEAR = sys.argv[1] if len(sys.argv) > 1 else "2023"
SOUTH = {"CLERMONT", "MINNEOLA", "GROVELAND", "MASCOTTE", "MONTVERDE", "CLEMONT"}
OVERRIDE = {"mha": "Minneola", "ae": "Astatula", "lpec": "Clermont"}   # no federal record yet, or a wrong one
STOP = {"school", "academy", "charter", "the", "of", "at", "conversion", "center", "early", "learning", "education",
        "franchise", "sch"}


def toks(s):
    return {t for t in re.findall(r"[a-z]+", s.lower().replace("mt.", "mount")) if t not in STOP}


def level(name):
    n = name.lower()
    return 1 if "elementary" in n else 2 if "middle" in n else 3 if "high" in n else None


def grade(n):
    return {-1: "PK", 0: "K"}.get(n, str(n))


def main():
    page = get("https://www.lake.k12.fl.us/")
    orgs = {}
    for name, alias, url, oid in re.findall(r'\\"name\\":\\"([^\\"]+)\\",\\"path_prefix\\":\\"/o/([a-z0-9]+)\\",'
                                            r'\\"alias\\":\\"[a-z0-9]+\\",\\"primary\\":(?:true|false),\\"org_url\\":\\"([^\\"]+)\\",'
                                            r'\\"id\\":(\d+)', page):
        orgs[int(oid)] = {"name": name.strip(), "alias": alias.strip(), "url": url}
    if not orgs:
        sys.exit("refresh_schools: no school list on the district's page (has its page changed?)")
    api = "https://educationdata.urban.org/api/v1/schools/ccd"
    ccd = [c for c in get(f"{api}/directory/{YEAR}/?fips=12&leaid=1201050", as_json=True)["results"]
           if c["school_status"] in (1, 3, 4, 5, 8)]
    enr = {r["ncessch"]: r["enrollment"] for r in
           get(f"{api}/enrollment/{YEAR}/grade-99/?fips=12&leaid=1201050&sex=99&race=99", as_json=True)["results"]}
    rows = []
    for oid, o in orgs.items():
        best, score = None, 0
        for c in ccd:
            if level(o["name"]) and level(c["school_name"]) and level(o["name"]) != level(c["school_name"]):
                continue
            a, b = toks(o["name"]), toks(c["school_name"])
            s = len(a & b) / len(a | b) if a | b else 0
            if s > score:
                best, score = c, s
        c = best if score >= 0.5 and o["alias"] not in OVERRIDE else None
        print(f"{score:.2f} {o['alias']:7} {o['name'][:34]:34} -> {c['school_name'] if c else '(none)'}")
        city = c["city_location"].title().replace("Clemont", "Clermont").replace("Iin ", "In ") if c else OVERRIDE.get(o["alias"], "")
        lo, hi = (c["lowest_grade_offered"], c["highest_grade_offered"]) if c else (None, None)
        n = o["name"]
        lvl = ("High" if "High" in n else "Middle" if "Middle" in n else
               "Elementary" if "Elementary" in n or (hi is not None and hi <= 5) else
               "K–8" if hi == 8 and lo is not None and lo <= 0 else "Other")
        rows.append({
            "org": oid, "alias": o["alias"], "name": n, "level": lvl, "url": "https://" + o["url"].split("/o/")[0],
            "grades": f"{grade(lo)}–{grade(hi)}" if lo is not None and hi is not None else None,
            "enrollment": enr.get(c["ncessch"]) if c else None,
            "address": c["street_location"].title() if c else None, "city": city, "zip": c["zip_location"] if c else None,
            "lat": c["latitude"] if c else None, "lng": c["longitude"] if c else None, "phone": c["phone"] if c else None,
            "charter": bool(c and c["charter"] == 1) or "Charter" in n, "nces": c["ncessch"] if c else None,
            "area": "South Lake" if city.upper() in SOUTH else "North Lake",
        })
    rows.sort(key=lambda r: (r["area"] != "South Lake", r["name"]))
    path = ROOT / "pipeline" / "schools_ref.json"
    old = json.loads(path.read_text())
    old["schools"] = rows
    path.write_text(json.dumps(old, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(rows)} schools written to {path}")


if __name__ == "__main__":
    main()
