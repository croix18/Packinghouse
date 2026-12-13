"""The nightly build: read every source, merge, place on the map, write the site's JSON.

    python pipeline/build.py

Writes site/data/events.json, meetings.json and home.json, and pipeline/state/ (the geocode cache, each source's last good
copy, run.json). Exit code 0 when every source was read; 2 when one or more failed and its last good copy was used instead,
so the GitHub Action can publish what it has and still fail loudly.
"""

import sys
from datetime import date, datetime, timedelta

from common import SITE_DATA, STATE, SourceError, now, read_json, title_key, today, write_json
from geocode import Geocoder
from sources import EVENT_SOURCES, MEETING_SOURCES

EVENT_DAYS_AHEAD = 180
MEETING_DAYS_BACK = 60
MEETING_DAYS_AHEAD = 365


def run_source(src, report):
    """Fetch one source; on failure, or a suspicious drop to nothing, use its last good copy."""
    path = STATE / "sources" / f"{src['key']}.json"
    last = read_json(path, None)
    entry = {"key": src["key"], "name": src["name"], "url": src["url"]}
    try:
        items = src["fetch"]()
        if not items and last and len(last["items"]) >= 3:
            raise SourceError(f"returned nothing (last good run had {len(last['items'])})")
        write_json(path, {"fetched": now().isoformat(timespec="seconds"), "items": items})
        entry.update(ok=True, count=len(items), fetched=now().isoformat(timespec="seconds"))
        return items, entry
    except Exception as exc:  # any failure in one source must not take the others down
        entry.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        if last:
            entry.update(count=len(last["items"]), fetched=last["fetched"], stale=True)
            print(f"  ! {src['key']}: {exc} (using copy from {last['fetched']})", file=sys.stderr)
            return last["items"], entry
        entry["count"] = 0
        print(f"  ! {src['key']}: {exc} (no earlier copy)", file=sys.stderr)
        return [], entry


def place(item, geo):
    """Fill venue, lat and lng from venues.json or the county address points."""
    named = item.get("venue") or ""
    venue = geo.venue(named) or geo.venue(item.get("address") or "")
    if venue:
        low = named.lower()
        alias = next((a for a in venue["match"] if a in low), None)
        if alias and not item.get("room"):  # "Clermont Arts & Recreation Center Gymnasium" -> room "Gymnasium"
            rest = named[low.index(alias) + len(alias):].strip(" ,-")
            if rest:
                item["room"] = rest
        item["venue"] = venue["name"]
        item["address"] = item.get("address") or venue["address"]
        item["lat"], item["lng"] = geo.locate(venue["address"])
    elif item.get("address"):
        item["lat"], item["lng"] = geo.locate(item["address"])
    return item


def build_events(geo, report):
    t = today()
    last_day = t + timedelta(days=EVENT_DAYS_AHEAD)
    seen, events = {}, []
    for src in EVENT_SOURCES:  # listed in order of trust: the first source to list an event keeps it
        items, entry = run_source(src, report)
        report["sources"].append(entry)
        for ev in items:
            ends = date.fromisoformat(ev.get("end_date") or ev["date"])
            if ends < t or date.fromisoformat(ev["date"]) > last_day:
                continue
            key = (ev["date"], title_key(ev["title"]))
            if key in seen:
                continue
            seen[key] = True
            events.append(place(dict(ev), geo))
    events.sort(key=lambda e: (e["sort"], e["title"]))
    return events


def _same_meeting(a, b):
    if a["date"] != b["date"]:
        return False
    x, y = set(title_key(a["title"]).split()), set(title_key(b["title"]).split())
    if not x or not y:
        return False
    return len(x & y) / min(len(x), len(y)) >= 0.6


def build_meetings(report):
    t = today()
    lo, hi = t - timedelta(days=MEETING_DAYS_BACK), t + timedelta(days=MEETING_DAYS_AHEAD)
    got = {}
    for src in MEETING_SOURCES:
        items, entry = run_source(src, report)
        report["sources"].append(entry)
        got[src["key"]] = items
    meetings = list(got.get("clermont-civicclerk", []))
    for m in got.get("clermont-calendar", []):  # the city's calendar adds what CivicClerk does not have yet
        match = next((c for c in meetings if c["source"] == "clermont-civicclerk" and _same_meeting(c, m)), None)
        if match:
            match["cancelled"] = match["cancelled"] or m["cancelled"]
            continue
        meetings.append(m)
    meetings += got.get("lake-civicclerk", [])
    meetings = [m for m in meetings if lo <= date.fromisoformat(m["date"]) <= hi]
    # a portal can list the same meeting twice; keep the copy with the most attached
    meetings.sort(key=lambda m: -(len(m.get("items") or []) + 2 * bool(m.get("agenda_url"))))
    unique, keys = [], set()
    for m in meetings:
        key = (m["jurisdiction"], m["date"], m["time"], title_key(m["title"]))
        if key not in keys:
            keys.add(key)
            unique.append(m)
    unique.sort(key=lambda m: (m["sort"], m["jurisdiction"], m["title"]))
    return unique


def active_featured():
    data = read_json(SITE_DATA / "featured.json", {"items": []})
    stamp = now()
    out = []
    for it in data.get("items", []):
        if not it.get("title") or not it.get("url"):
            continue
        if it.get("start") and datetime.fromisoformat(it["start"]) > stamp:
            continue
        if it.get("end") and datetime.fromisoformat(it["end"]) <= stamp:
            continue
        out.append(it)
    return out[:3]


def build_home(events, meetings, generated):
    t = today()
    week_end = t + timedelta(days=6)

    def in_week(e):
        start = date.fromisoformat(e["date"])
        end = date.fromisoformat(e.get("end_date") or e["date"])
        return start <= week_end and end >= t

    week = [e for e in events if in_week(e)]
    highlights = [e for e in week if e["kind"] == "event"]
    upcoming = [m for m in meetings if date.fromisoformat(m["date"]) >= t and not m["cancelled"]]
    recent = [m for m in reversed(meetings) if date.fromisoformat(m["date"]) < t and m.get("items")]
    keep = ("id", "title", "category", "date", "end_date", "time", "venue", "url", "kind")
    mkeep = ("id", "jurisdiction", "body", "title", "date", "time", "agenda_url", "page_url")
    return {
        "generated": generated,
        "week": [{k: e.get(k) for k in keep} for e in highlights[:10]],
        "week_events": len(highlights),
        "week_programs": len(week) - len(highlights),
        "meetings": [{**{k: m.get(k) for k in mkeep}, "items": sum(len(s["items"]) for s in m.get("items", []))}
                     for m in upcoming[:6]],
        "latest_agenda": ({**{k: recent[0].get(k) for k in mkeep}, "sections": [s for s in recent[0]["items"] if s["items"]][:3]} if recent else None),
        "featured": active_featured(),
        "counts": {"events": sum(1 for e in events if e["kind"] == "event"),
                   "programs": sum(1 for e in events if e["kind"] == "program"),
                   "meetings": len(upcoming)},
    }


def main():
    generated = now().isoformat(timespec="seconds")
    report = {"generated": generated, "sources": []}
    geo = Geocoder()
    print("events…")
    events = build_events(geo, report)
    print("meetings…")
    meetings = build_meetings(report)
    for m in meetings:
        if m.get("address"):
            m["lat"], m["lng"] = geo.locate(m["address"])
    geo.save()

    public_sources = [{k: s.get(k) for k in ("key", "name", "url", "count", "fetched", "ok")} for s in report["sources"]]
    write_json(SITE_DATA / "events.json", {"generated": generated, "sources": public_sources, "events": events}, compact=True)
    write_json(SITE_DATA / "meetings.json", {"generated": generated, "sources": public_sources, "meetings": meetings}, compact=True)
    write_json(SITE_DATA / "home.json", {**build_home(events, meetings, generated), "sources": public_sources}, compact=True)

    report["counts"] = {"events": len(events), "meetings": len(meetings),
                        "pinned": sum(1 for e in events if e["lat"] is not None),
                        "geocode_lookups": geo.lookups}
    report["unplaced"] = sorted(geo.misses)
    write_json(STATE / "run.json", report)

    failed = [s["key"] for s in report["sources"] if not s.get("ok")]
    print(f"{len(events)} events ({report['counts']['pinned']} on the map), {len(meetings)} meetings")
    for s in report["sources"]:
        print(f"  {'ok ' if s.get('ok') else 'BAD'} {s['key']:<22} {s.get('count', 0):>4}  {s.get('error', '')}")
    if report["unplaced"]:
        print(f"  {len(report['unplaced'])} address(es) not found in the county layer: see pipeline/state/run.json")
    if failed:
        print(f"FAILED: {', '.join(failed)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
