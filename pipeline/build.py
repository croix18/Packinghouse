"""The nightly build: read every source, merge, place on the map, write the site's JSON.

    python pipeline/build.py
    python pipeline/build.py --offline    (every source from its last good copy: for trying a change without asking anyone)

Writes site/data/events.json, meetings.json and home.json, and pipeline/state/ (the geocode cache, each source's last good
copy, run.json). Exit code 0 when every source was read; 2 when one or more failed and its last good copy was used instead,
so the GitHub Action can publish what it has and still fail loudly.
"""

import re
import sys
from datetime import date, datetime, timedelta

from common import SITE_DATA, STATE, SourceError, now, read_json, title_key, today, write_json
from geocode import Geocoder
import schools
from sources import EVENT_SOURCES, MEETING_SOURCES, body_for, categorize, library_kinds

OFFLINE = "--offline" in sys.argv

EVENT_DAYS_AHEAD = 180
MEETING_DAYS_BACK = 60
MEETING_DAYS_AHEAD = 365


def run_source(src, report):
    """Fetch one source; on failure, or a suspicious drop to nothing, use its last good copy."""
    path = STATE / "sources" / f"{src['key']}.json"
    last = read_json(path, None)
    entry = {"key": src["key"], "name": src["name"], "url": src["url"]}
    if last and (OFFLINE or src.get("paused")):
        entry.update(ok=not src.get("paused"), count=len(last["items"]), fetched=last["fetched"])
        if src.get("paused"):
            entry.update(paused=src["paused"])
        return last["items"], entry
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
        # the venue's own address, not the feed's: the city has listed its Performing Arts Center at 3500 and at 3700 S Hwy 27
        item["address"] = f"{venue['address']}, {venue.get('city', 'Clermont')}"
        item["lat"], item["lng"] = geo.locate(venue["address"])
    elif item.get("address"):
        item["lat"], item["lng"] = geo.locate(item["address"])
    return item


def build_events(geo, report, extra=()):
    t = today()
    last_day = t + timedelta(days=EVENT_DAYS_AHEAD)
    seen, events = {}, []   # a title and date -> the source that has it
    for src in EVENT_SOURCES:  # listed in order of trust: the first source to list an event keeps it
        items, entry = run_source(src, report)
        report["sources"].append(entry)
        if src["key"] == "library":
            items = library_kinds(items)
        for ev in items:
            ends = date.fromisoformat(ev.get("end_date") or ev["date"])
            if ends < t or date.fromisoformat(ev["date"]) > last_day:
                continue
            key = (ev["date"], title_key(ev["title"]))
            if seen.setdefault(key, src["key"]) != src["key"]:   # two sessions in one day from one source are two events
                continue
            ev = place(dict(ev), geo)
            ev["address"] = schools.tidy_address(ev.get("address")) or None
            ev["category"] = categorize(ev["title"], ev["tags"], src["default_cat"], ev["venue"])
            if "Library Closed" in ev["tags"]:
                ev["closed"] = True
            events.append(ev)
    for ev in extra:  # the schools' events, already placed at their school
        ends = date.fromisoformat(ev.get("end_date") or ev["date"])
        key = (ev["date"], title_key(ev["title"]))
        if ends < t or date.fromisoformat(ev["date"]) > last_day or key in seen:
            continue
        events.append(dict(ev) if ev.get("lat") is not None else place(dict(ev), geo))
    events.sort(key=lambda e: (e["sort"], e["title"]))
    return events


def _same_meeting(a, b):
    if a["date"] != b["date"]:
        return False
    x, y = set(title_key(a["title"]).split()), set(title_key(b["title"]).split())
    if not x or not y:
        return False
    return len(x & y) / min(len(x), len(y)) >= 0.6


def build_meetings(report, extra=()):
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
    # the School Board: BoardDocs (with its agendas) stands in for the county portal's bare listing of the same day
    board = {m["date"]: m for m in extra if m["body"].startswith("School Board")}
    for m in got.get("lake-civicclerk", []):
        m = {**m, "body": body_for(m["body"], m["title"])}
        twin = board.get(m["date"]) if m["body"] == "School Board" else None
        if twin:  # keep the county portal's time and room on BoardDocs' copy when BoardDocs has none
            twin["time"] = twin["time"] or m["time"]
            twin["sort"] = m["sort"] if twin["time"] == m["time"] else twin["sort"]
            twin["address"] = twin["address"] or m["address"]
            continue
        meetings.append(m)
    meetings += list(extra)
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


ROUTINE = re.compile(r"minutes|consent|agenda update|awards|proclamation|reports?$|addendum|non-agenda|comment|representation", re.I)


def on_the_agenda(meeting):
    """What a meeting decides: its sections without the routine ones and the bare headings ("Minutes", "Commissioners")."""
    out = []
    for s in meeting.get("items") or []:
        items = [i for i in s["items"] if len(i.split()) > 3]
        if items and not ROUTINE.search(s["section"]):
            out.append({**s, "items": items})
    return out


def latest_agenda(meetings, t):
    """The next meeting with a posted agenda, else the last one held, with something on it worth reading."""
    live = [m for m in meetings if not m["cancelled"]]
    ahead = [m for m in live if t <= date.fromisoformat(m["date"]) <= t + timedelta(days=14)]
    past = [m for m in reversed(live) if date.fromisoformat(m["date"]) < t]
    return next(((m, on_the_agenda(m)) for m in ahead + past if on_the_agenda(m)), (None, []))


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
    agenda, sections = latest_agenda(meetings, t)
    keep = ("id", "title", "category", "date", "end_date", "time", "venue", "url", "kind")
    mkeep = ("id", "jurisdiction", "body", "title", "date", "time", "agenda_url", "page_url")
    return {
        "generated": generated,
        "week": [{k: e.get(k) for k in keep} for e in highlights[:10]],
        "week_events": len(highlights),
        "week_programs": sum(1 for e in week if e["kind"] == "program" and not e.get("closed")),
        "meetings": [{**{k: m.get(k) for k in mkeep}, "items": sum(len(s["items"]) for s in m.get("items", []))}
                     for m in upcoming[:6]],
        "latest_agenda": ({**{k: agenda.get(k) for k in mkeep}, "sections": sections[:3]} if agenda else None),
        "featured": active_featured(),
        "counts": {"events": sum(1 for e in events if e["kind"] == "event"),
                   "programs": sum(1 for e in events if e["kind"] == "program"),
                   "meetings": len(upcoming)},
    }


def build_schools(events, meetings, posts, videos, generated):
    t = today().isoformat()
    upcoming = {}
    for e in events:
        for name in e.get("schools") or []:
            upcoming[name] = upcoming.get(name, 0) + 1
    rows = []
    for s in schools.SCHOOLS:
        posts_here = sum(1 for p in posts if s["alias"] in p["seen_at"])
        rows.append({**s, "events": upcoming.get(s["name"], 0), "posts": posts_here})
    board = [m for m in meetings if m["jurisdiction"] == "Lake County Schools"]
    return {
        "generated": generated,
        "district": schools.DISTRICT,
        "calendar": schools.calendar(),
        "schools": rows,
        "posts": posts,
        "videos": [v for v in videos if v["published"] >= (today() - timedelta(days=180)).isoformat()],
        "board_next": [m["id"] for m in board if m["date"] >= t and not m["cancelled"]][:4],
    }


def school_summary(data, meetings):
    days = data["calendar"]["days"]
    off = schools.time_off(days)
    nxt = next((d for d in days if d["kind"] != "off"), None)
    board = next((m for m in meetings if m["id"] in data["board_next"] and m["body"].startswith("School Board")), None)
    post = next((p for p in data["posts"] if p["district"] and p["date"] >= (today() - timedelta(days=7)).isoformat()), None)
    return {
        "next_off": off,
        "next_date": nxt,
        "board": {k: board.get(k) for k in ("id", "body", "title", "date", "time")} | {
            "items": sum(len(s["items"]) for s in board.get("items", []))} if board else None,
        "post": {k: post[k] for k in ("id", "date", "author", "text")} if post else None,
    }


def check(events, meetings):
    """Stop, and publish nothing, rather than put something impossible on the site."""
    bad = []
    for e in events:
        lat, lng = e.get("lat"), e.get("lng")
        if lat is not None and not (isinstance(lat, float) and isinstance(lng, float) and 27.3 < lat < 29.7 and -82.7 < lng < -80.4):
            bad.append(f"{e['title']} ({e['date']}) is pinned at {lat!r}, {lng!r}")
    for x in events + meetings:
        link = x.get("url") or x.get("page_url") or ""
        if not link.startswith(("https://", "http://")):
            bad.append(f"{x['title']} ({x['date']}) links to {link!r}")
    for name, rows in (("event", events), ("meeting", meetings)):
        ids = [x["id"] for x in rows]
        bad += [f"two {name}s share the id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if bad:
        raise SystemExit("Nothing published:\n  " + "\n  ".join(bad[:20]))


def main():
    generated = now().isoformat(timespec="seconds")
    report = {"generated": generated, "sources": []}
    geo = Geocoder()
    print("schools…")
    videos, entry = run_source({"key": "lcs-videos", "name": "Lake County Schools (YouTube)",
                                "url": "https://www.youtube.com/@lakeschools", "fetch": schools.videos}, report)
    report["sources"].append(entry)
    lcs, entry = run_source({"key": "lcs-events", "name": "Lake County Schools", "url": "https://www.lake.k12.fl.us/events",
                             "fetch": schools.events}, report)
    report["sources"].append(entry)
    board, entry = run_source({"key": "lcs-board", "name": "Lake County School Board (BoardDocs)",
                               "url": "https://go.boarddocs.com/fla/lake/Board.nsf/Public",
                               "fetch": lambda: schools.board(lcs, videos)}, report)
    report["sources"].append(entry)
    posts, entry = run_source({"key": "lcs-posts", "name": "Lake County Schools live feeds",
                               "url": "https://www.lake.k12.fl.us/live-feed", "fetch": schools.posts}, report)
    report["sources"].append(entry)
    posts = [{**p, "link": schools.post_link("", [p["link"]])} for p in posts]
    school_events = [e for e in map(schools.tidy_event, (e for e in lcs if not e.get("_meeting"))) if e]
    print("events…")
    events = build_events(geo, report, school_events)
    print("meetings…")
    meetings = build_meetings(report, board)
    for m in meetings:
        m["address"] = schools.tidy_place(m.get("address"))
        if m.get("address"):
            m["lat"], m["lng"] = geo.locate(m["address"])
    geo.save()

    if OFFLINE:   # nothing was gathered just now, so don't say it was
        generated = max(s["fetched"] for s in report["sources"] if s.get("fetched"))
        report["generated"] = generated
    public_sources = [{k: s.get(k) for k in ("key", "name", "url", "count", "fetched", "ok", "paused")} for s in report["sources"]]
    write_json(SITE_DATA / "events.json", {"generated": generated, "sources": public_sources, "events": events}, compact=True)
    write_json(SITE_DATA / "meetings.json", {"generated": generated, "sources": public_sources, "meetings": meetings}, compact=True)
    school_data = build_schools(events, meetings, posts, videos, generated)
    write_json(SITE_DATA / "schools.json", {**school_data, "sources": public_sources}, compact=True)
    home = build_home(events, meetings, generated)
    home["schools"] = school_summary(school_data, meetings)
    write_json(SITE_DATA / "home.json", {**home, "sources": public_sources}, compact=True)

    report["counts"] = {"events": len(events), "meetings": len(meetings),
                        "pinned": sum(1 for e in events if e["lat"] is not None),
                        "geocode_lookups": geo.lookups}
    check(events, meetings)
    report["unplaced"] = sorted(geo.misses)
    write_json(STATE / "run.json", report)

    failed = [s["key"] for s in report["sources"] if not s.get("ok") and not s.get("paused")]
    print(f"{len(events)} events ({report['counts']['pinned']} on the map), {len(meetings)} meetings")
    for s in report["sources"]:
        print(f"  {'ok ' if s.get('ok') else 'off' if s.get('paused') else 'BAD'} {s['key']:<22} {s.get('count', 0):>4}  {s.get('error', '')}")
    if report["unplaced"]:
        print(f"  {len(report['unplaced'])} address(es) not found in the county layer: see pipeline/state/run.json")
    if failed:
        print(f"FAILED: {', '.join(failed)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
