"""Lake County Schools: the district's and every school's events and announcements, the School Board's meetings with
their agendas, the district's videos and the student calendar.

Sources (each one the public data behind the district's own pages, read with this bot's honest User-Agent):
  - The school platform (Apptegy's Thrillshare), what www.lake.k12.fl.us and each school's site call for their Events and
    Live Feed pages: https://thrillshare.com/api/v4/o/<org>/cms/events and .../live_feeds. Org ids: schools_ref.json.
  - BoardDocs (go.boarddocs.com/fla/lake), the School Board's agendas: BD-GetMeetingsList and BD-GetAgenda, what its public
    page calls.
  - The district's YouTube channel feed (board meetings, workshops, bargaining sessions, Super Sunday).
  - school_calendar.json: the 2026-27 student calendar, typed from the district's PDF.
"""

import html
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from common import ROOT, TZ, UA, SourceError, clean, clock, get, read_json, shorten, slug, today, title_key, window

REF = read_json(ROOT / "pipeline" / "schools_ref.json", {"schools": [], "district": {}})
SCHOOLS = REF["schools"]
DISTRICT = REF["district"]
BY_ORG = {s["org"]: s for s in SCHOOLS}
SOUTH = [s for s in SCHOOLS if s["area"] == "South Lake"]

THRILL = "https://thrillshare.com/api/v4/o/{org}/cms/{what}?page_no={page}"
BOARDDOCS = "https://go.boarddocs.com/fla/lake/Board.nsf"
COMMITTEE = "AA6H3M468C5D"   # "Main Governing Board", the School Board
YOUTUBE = "https://www.youtube.com/feeds/videos.xml?channel_id=UCCqV9b2G61qin4Wq_xfubww"

# what each school's calendar repeats from the district's (school_calendar.json says these once)
CALENDAR_ECHO = re.compile(r"winter break|spring break|thanksgiving|grading period|classes resume|first day|last day|"
                           r"no school|holiday|teacher (work|planning|professional)|labor day|veterans day|memorial day|non-student|nine weeks|"
                           r"presidents'? day|\bking\b|\bmlk\b|new year", re.I)
# these are the district's calendar even when a school gives them a clock time ("Non-Student Day/MLK", 8:00 AM)
CALENDAR_ALWAYS = re.compile(r"non-student|nine weeks|no school", re.I)


def _thrill(org, what, pages=1):
    out = []
    for page in range(1, pages + 1):
        data = get(THRILL.format(org=org, what=what, page=page), as_json=True)
        items = data.get(what)
        if items is None:
            raise SourceError(f"thrillshare {org} {what}: unexpected answer")
        out += items
        time.sleep(0.25)   # one school at a time, gently
        if not data.get("meta", {}).get("links", {}).get("next"):
            break
    return out


def _site(org):
    s = BY_ORG.get(org)
    return s["url"] if s else DISTRICT.get("url", "https://www.lake.k12.fl.us")


def _name(org):
    s = BY_ORG.get(org)
    return s["name"] if s else "Lake County Schools"


# ---------------------------------------------------------------- events

def events():
    """Upcoming events at the South Lake schools and the district's own, as Packinghouse events (kind "school")."""
    lo, hi = window(1, 180)
    found = {}
    district_meetings = []
    failures = 0
    for org in [DISTRICT["org"]] + [s["org"] for s in SOUTH]:
        try:
            rows = _thrill(org, "events", pages=4)
        except SourceError:
            failures += 1
            continue
        for e in rows:
            start = datetime.fromisoformat(e["start_at"]).astimezone(TZ)
            end = datetime.fromisoformat(e["end_at"]).astimezone(TZ) if e.get("end_at") else None
            if not (lo <= start.date() <= hi):
                continue
            title = clean(e.get("title") or "")
            if not title:
                continue
            if org == DISTRICT["org"] and re.search(r"board|session|bargaining|foundation|committee|hearing", title, re.I):
                district_meetings.append({"_meeting": True, "id": e["id"], "title": title, "start": start.isoformat(),
                                          "venue": clean(e.get("venue") or ""), "all_day": bool(e.get("all_day"))})
                continue
            if e.get("all_day") and CALENDAR_ECHO.search(title):
                continue
            # an all-day date two schools list is one event; two schools' games or SAC meetings are two
            key = (start.date().isoformat(), title_key(title)) + (() if e.get("all_day") else (start.isoformat(), org))
            school = _name(org)
            if key in found:
                if school not in found[key]["schools"]:
                    found[key]["schools"].append(school)
                continue
            s = BY_ORG.get(org)
            venue = clean(e.get("venue") or "") or school
            all_day = bool(e.get("all_day"))
            found[key] = {
                "id": slug(f"lcs-{e['id']}-{start.date()}")[:90],
                "title": title,
                "kind": "school",
                "category": "Schools",
                "tags": [],
                "date": start.date().isoformat(),
                "end_date": end.date().isoformat() if end and end.date() > start.date() else None,
                "time": None if all_day else clock(start),
                "end_time": None if all_day or not end or end.date() != start.date() or end == start else clock(end),
                "sort": start.isoformat(),
                "venue": venue if len(venue) <= 70 else school,
                "address": clean(e.get("address") or "") or (f"{s['address']}, {s['city']}" if s and s.get("address") else None),
                "lat": e.get("latitude") or (s or {}).get("lat"),
                "lng": e.get("longitude") or (s or {}).get("lng"),
                "summary": shorten(e.get("description") or "", 240),
                "url": f"{_site(org)}/events",
                "source": "lcs-events",
                "schools": [school],
            }
    if failures > 3:
        raise SourceError(f"{failures} school calendars could not be read")
    return sorted(found.values(), key=lambda e: e["sort"]) + district_meetings


# Places as the schools write them. A nickname the platform can't find on a map gets coordinates anyway: "ERMS" was pinned
# in Italy and "GRAY" in France (Jan 2027), and an away game with no place was listed at the home school.
NICKNAMES = {
    "mcs": "Minneola Charter", "erms": "East Ridge Middle", "erhs": "East Ridge High", "gray": "Cecil E. Gray Middle",
    "gms": "Cecil E. Gray Middle", "lpa": "Lake Pointe Academy", "aca": "Aurelia M. Cole Academy",
    "whms": "Windy Hill Middle", "slhs": "South Lake High", "lmhs": "Lake Minneola High", "mha": "Minneola Horizon Academy",
}
BY_NAME = {s["name"]: s for s in SCHOOLS}
FLORIDA = (27.3, 29.7, -82.7, -80.4)   # as far as a school here travels; anything outside is a bad match


def _plain(name):
    words = re.findall(r"[a-z]+", re.sub(r"\(.*?\)", " ", name.lower()).replace("mount ", "mt "))
    return " ".join(w for w in words if len(w) > 1 and w not in {"elementary", "middle", "high", "academy", "school", "charter"})


def school_called(text, level=None):
    """The school a feed means by "ERMS", "EAST RIDGE" or "Mount Dora", at the same level as the one it plays; or None."""
    low = text.strip().lower()
    if low in NICKNAMES:
        return BY_NAME.get(NICKNAMES[low])
    plain = _plain(text)
    hits = [s for s in SCHOOLS if plain and _plain(s["name"]) == plain]
    if len(hits) > 1 and level:
        want = {"Middle", "K–8"} if level in ("Middle", "K–8") else {level}
        hits = [s for s in hits if s["level"] in want]
    return hits[0] if len(hits) == 1 else None


def calm(title):
    """"Game - Girls Basketball VS EAST RIDGE" -> "… vs East Ridge": the opponent in capitals, unless it is initials."""
    def opponent(m):
        words = [w if w.lower() in NICKNAMES and w.lower() != "gray" else w.capitalize() for w in m.group(2).split()]
        return f" {'@' if m.group(1) == '@' else 'vs'} {' '.join(words)}"
    return re.sub(r"\s+(@|VS\.?|vs\.?)\s+([A-Z][A-Z .'&-]*[A-Z])\s*$", opponent, title)


# Opponents that are not Lake County Schools' own, as the middle schools write them
ELSEWHERE = {"imagine": "Imagine South Lake"}


def tidy_place(text):
    """A meeting's room and address as one readable line: "Commission Chambers-315 W. Main St., Tavares" and
    "LCEA Main Office -1713 South St, Leesburg, FL 34748, USA" are the same kind of thing written two ways."""
    text = re.sub(r",\s*FL,\s*USA\b", "", (text or "").strip())
    text = re.sub(r",?\s*(USA|United States)\.?$", "", text)
    text = re.sub(r",?\s+(Florida|FL|Fl)\b\.?,?\s*(\d{5})?$", "", text).strip(" ,")
    text = re.sub(r"\s*-\s*(?=\d)|(?<=[A-Za-z.])-\s+|\s+-\s+", ", ", text)
    # "Board Room 201 W. Burleigh Blvd." is a room, then a street number
    text = re.sub(r"(?<=[a-z])\s+(?=\d{2,5}\s+(?:[NSEW]\.?\s+)?[A-Z][a-z]+\s+(?:St|Street|Ave|Avenue|Blvd|Rd|Road|Dr)\b)", ", ", text)
    text = re.sub(r"(?<=\.)\s+(?=(?:Tavares|Clermont|Leesburg|Minneola|Groveland|Eustis|Mount Dora)$)", ", ", text)
    return text or None


def tidy_address(text):
    text = re.sub(r",?\s*(USA|United States)\.?$", "", (text or "").strip())
    return re.sub(r",?\s+(Florida|FL)\b,?\s*(\d{5})?$", "", text).strip(" ,")


def _coord(lat, lng):
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return None, None
    return (lat, lng) if FLORIDA[0] < lat < FLORIDA[1] and FLORIDA[2] < lng < FLORIDA[3] else (None, None)


def _street(address):
    m = re.match(r"(\d+)\s+(?:[NSEW]\.?\s+)?([A-Za-z]+)", address or "")
    return (m.group(1), m.group(2).lower()) if m else None


def tidy_event(e):
    """One school event with its real place and time, or None for a date the district's calendar already has."""
    e = dict(e)
    if CALENDAR_ALWAYS.search(e["title"]):
        return None
    host = BY_NAME.get(e["schools"][0])
    level = host["level"] if host else None
    away = re.search(r"@\s*(.*)$", e["title"])
    opponent = away.group(1).strip() if away else ""
    is_away = bool(away) or "(away)" in e["title"].lower()
    e["title"] = calm(re.sub(r"\s*(@|\bvs\.?)\s*$", "", e["title"], flags=re.I))
    if e["time"] == "12:00 AM" and not e["end_time"]:   # the platform's answer when a school leaves the time blank
        e["time"], e["tba"] = None, True
    lat, lng = _coord(e["lat"], e["lng"])
    address, venue = tidy_address(e["address"]), e["venue"] or ""
    home = f"{host['address']}, {host['city']}" if host and host.get("address") else ""
    blank = venue == e["schools"][0] and e["address"] in (None, "", home)   # the feed named no place

    def at(school, room=""):
        e.update(venue=school["name"], lat=school["lat"], lng=school["lng"],
                 address=f"{school['address']}, {school['city']}" if school.get("address") else None)
        if room:
            e["room"] = room
        return e

    if blank:
        if not is_away:
            return at(host) if host else e
        there = school_called(opponent, level)
        if there:
            return at(there)
        e.update(venue=re.sub(r"\s*\((.+)\)$", r", \1", opponent) or "Away", address=None, lat=None, lng=None)
        return e
    if venue == e["schools"][0] and address:    # the feed's venue was too long to keep: its address still says where
        venue = ""
    first, _, rest = venue.partition(" ")
    there = school_called(venue, level) or (school_called(first) if first.lower() in NICKNAMES else None)
    if there:
        return at(there, rest if first.lower() in NICKNAMES else "")
    name, _, after = address.partition(",")
    if address and not name[:1].isdigit():      # "The Nest, 15600 Silver Eagle Road, Groveland"
        venue, address = name.strip(), after.strip() or address
    elif address:
        street = _street(address)
        on_it = [s for s in SCHOOLS if street and _street(s["address"]) == street]
        there = on_it[0] if on_it else school_called(opponent, level)
        # with no name for the place, its town says more in a list than "700 E. Main St." does
        venue = (there["name"] if there else ELSEWHERE.get(opponent.lower()) or
                 (opponent.title() if opponent.isupper() else opponent) or after.split(",")[0].strip() or name.strip())
    e.update(venue=venue, address=address or None, lat=lat, lng=lng)
    return e


# ---------------------------------------------------------------- announcements

def post_link(status, detected=None):
    """The post's first link. The platform's own list can run a link into the next word (…usp=sharingBrian)."""
    m = re.search(r'href="(https?://[^"]+)"', status)
    link = html.unescape(m.group(1)) if m else (detected or [None])[0]
    link = re.sub(r"(usp=sharing)[A-Za-z].*$", r"\1", link or "")
    return link if re.match(r"https?://", link) else None


def posts(days=45):
    """Every school's and the district's Live Feed posts from the last `days`, each once, with where it appeared."""
    cutoff = datetime.now(TZ) - timedelta(days=days)
    seen = {}
    failures = 0
    for org in [DISTRICT["org"]] + [s["org"] for s in SCHOOLS]:
        try:
            rows = _thrill(org, "live_feeds", pages=1)
        except SourceError:
            failures += 1
            continue
        for p in rows:
            stamp = p.get("publishing_at") or p.get("time")
            if not stamp:
                continue
            when = datetime.fromisoformat(stamp).astimezone(TZ)
            if when < cutoff:
                continue
            pid = str(p["id"])
            alias = BY_ORG[org]["alias"] if org in BY_ORG else "district"
            if pid in seen:
                if alias not in seen[pid]["seen_at"]:
                    seen[pid]["seen_at"].append(alias)
                continue
            text = clean(re.sub(r"</p>\s*<p>|<br\s*/?>", "\n", p.get("status") or ""))
            images = [i.get("url") for i in (p.get("live_feed_images") or []) if i.get("url")]
            author = clean(p.get("author_name") or "")
            seen[pid] = {
                "id": pid,
                "date": when.date().isoformat(),
                "sort": when.isoformat(),
                "author": author,
                "district": author == "LCS Communications" or org == DISTRICT["org"],
                "text": shorten(text, 600),
                "link": post_link(p.get("status") or "", p.get("detected_urls")),
                "image": images[0] if images else None,
                "page": f"{_site(org)}/live-feed",
                "seen_at": [alias],
            }
    if failures > 5:
        raise SourceError(f"{failures} live feeds could not be read")
    # the district sends one post to each school's feed as its own copy (366 copies of 27 posts over 45 days, Dec 2026):
    # keep one per text, credited to the district, and the schools it reached
    by_text = {}
    for p in sorted(seen.values(), key=lambda p: p["sort"]):
        key = (p["author"], re.sub(r"\W+", "", p["text"].lower())[:240])
        if key in by_text:
            first = by_text[key]
            first["seen_at"] = sorted(set(first["seen_at"]) | set(p["seen_at"]))
            continue
        by_text[key] = p
    out = list(by_text.values())
    for p in out:
        if p["district"]:
            p["page"] = f"{DISTRICT['url']}/live-feed"
    return sorted(out, key=lambda p: p["sort"], reverse=True)


# ---------------------------------------------------------------- the School Board (BoardDocs)

def _post(url, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as exc:  # urllib raises several kinds; all mean "try again"
            last = exc
            time.sleep(2 * (attempt + 1))
    raise SourceError(f"{url}: {last}")


SKIP_SECTION = re.compile(r"^(opening items|changes, amendments|approval of minutes|public input|adjourn)", re.I)


def _agenda(unique):
    page = _post(f"{BOARDDOCS}/BD-GetAgenda?open", {"id": unique, "current_committee_id": COMMITTEE})
    sections, cur = [], None
    for m in re.finditer(r'<span class="category-name">(.*?)</span>|<span class="title">(.*?)</span>', page, re.S):
        if m.group(1) is not None:
            name = clean(m.group(1))
            name = name.split(":")[0] if len(name) > 80 else name
            cur = {"section": name.capitalize() if name.isupper() else name, "items": [], "skip": bool(SKIP_SECTION.match(name))}
            sections.append(cur)
        elif cur is not None:
            item = clean(m.group(2))
            if item:
                cur["items"].append(shorten(item, 170))
    out = []
    for s in sections:
        if s["skip"] or not s["items"]:
            continue
        out.append({"section": s["section"], "items": s["items"][:25], "more": max(0, len(s["items"]) - 25)})
    return out


def _body(name):
    n = name.lower()
    if "workshop" in n:
        return "School Board Workshop"
    if "special" in n:
        return "School Board (special meeting)"
    if "hearing" in n:
        return "School Board Public Hearing"
    if "executive" in n:
        return "School Board Executive Session"
    return "School Board"


def board(district_meetings, videos_list):
    """The School Board's meetings from BoardDocs, 120 days back to a year ahead, agendas for the nearest ones, each
    with its time and place from the district's calendar and its video when the district has posted one."""
    rows = read_json_text(_post(f"{BOARDDOCS}/BD-GetMeetingsList?open", {"current_committee_id": COMMITTEE}))
    if not isinstance(rows, list) or not rows:
        raise SourceError("BoardDocs: no meetings list")
    lo, hi = window(120, 365)
    dlo, dhi = window(60, 60)
    district_meetings = [(m, datetime.fromisoformat(m["start"])) for m in district_meetings if m.get("_meeting")]
    cal = {}
    for e, start in district_meetings:
        cal.setdefault(start.date().isoformat(), []).append((e, start))
    out = []
    for r in rows:
        nd = r.get("numberdate") or ""
        if not re.fullmatch(r"\d{8}", nd):
            continue
        day = datetime.strptime(nd, "%Y%m%d").date()
        if not (lo <= day <= hi):
            continue
        name = clean(r.get("name") or "").replace("Lake County Schools - ", "")
        body = _body(name)
        when = next(((e, s) for e, s in cal.get(day.isoformat(), []) if "board" in e["title"].lower()), None)
        items = []
        if dlo <= day <= dhi:
            try:
                items = _agenda(r["unique"])
            except SourceError:
                items = []
        out.append({
            "id": slug(f"lcs-board-{r['unique']}"),
            "jurisdiction": "Lake County Schools",
            "body": body,
            "title": name,
            "date": day.isoformat(),
            "time": clock(when[1]) if when else None,
            "sort": when[1].isoformat() if when else f"{day.isoformat()}T18:00",
            "address": clean(when[0].get("venue") or "") if when else None,
            "cancelled": bool(re.search(r"cancel", name, re.I)),
            "page_url": f"{BOARDDOCS}/goto?open&id={r['unique']}",
            "video_url": _video_for(day, body, videos_list),
            "items": items,
            "source": "lcs-boarddocs",
        })
    # the district's other public meetings: bargaining with the teachers' union, executive sessions, the Education Foundation
    for e, start in district_meetings:
        title = clean(e["title"])
        if re.search(r"school board", title, re.I) and not re.search(r"executive", title, re.I):
            continue
        body = ("Collective Bargaining (LCS and LCEA)" if re.search(r"bargaining", title, re.I) else
                "Education Foundation" if re.search(r"foundation", title, re.I) else
                "School Board Executive Session" if re.search(r"executive", title, re.I) else title)
        out.append({
            "id": slug(f"lcs-district-{e['id']}-{start.date()}"),
            "jurisdiction": "Lake County Schools",
            "body": body,
            "title": title,
            "date": start.date().isoformat(),
            "time": None if e.get("all_day") else clock(start),
            "sort": start.isoformat(),
            "address": clean(e.get("venue") or "") or None,
            "cancelled": bool(re.search(r"cancel", title, re.I)),
            "page_url": f"{DISTRICT['url']}/events",
            "video_url": _video_for(start.date(), body, videos_list),
            "items": [],
            "source": "lcs-events",
        })
    return out


def read_json_text(text):
    import json
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------- videos

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                      "october", "november", "december"], 1)}


def _video_date(title):
    t = title.lower()
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", t)
    if m:
        return f"{m.group(3)}-{MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}"
    return None


def videos():
    text = get(YOUTUBE)
    if "<feed" not in text:
        raise SourceError("YouTube: not a feed")
    out = []
    for entry in re.findall(r"<entry>(.*?)</entry>", text, re.S):
        title = html.unescape(re.search(r"<title>(.*?)</title>", entry, re.S).group(1)).strip()
        vid = re.search(r"<yt:videoId>(.*?)</yt:videoId>", entry).group(1)
        published = re.search(r"<published>(.*?)</published>", entry).group(1)
        low = title.lower()
        kind = ("board" if "board" in low else "bargaining" if "bargaining" in low else
                "story" if "super sunday" in low else "other")
        out.append({
            "title": title,
            "published": published[:10],
            "date": _video_date(title) or published[:10],
            "kind": kind,
            "url": f"https://www.youtube.com/watch?v={vid}",
        })
    return out


def _video_for(day, body, videos_list):
    want = day.isoformat()
    for v in videos_list or []:
        if v["date"] != want:
            continue
        low = v["title"].lower()
        if "workshop" in body.lower() and "workshop" not in low:
            continue
        if "bargaining" in body.lower() and "bargaining" not in low:
            continue
        if body.startswith("School Board") and "board" not in low:
            continue
        return v["url"]
    return None


# ---------------------------------------------------------------- the calendar

def calendar():
    cal = read_json(ROOT / "pipeline" / "school_calendar.json", {"days": []})
    t = today().isoformat()
    days = [d for d in cal["days"] if (d.get("end") or d["date"]) >= t]
    return {"year": cal.get("year"), "source": cal.get("source"), "days": days}


def _next_school_day(day):
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def time_off(days):
    """The next stretch with no school, whole: New Year's Day, a weekend and two teacher days are one stretch to a family,
    and what it wants to know is the day classes start again. `days` is the calendar's coming days, in order."""
    off = [d for d in days if d["kind"] == "off"]
    if not off:
        return None
    first, last, parts = off[0], date.fromisoformat(off[0].get("end") or off[0]["date"]), 1
    for d in off[1:]:
        if date.fromisoformat(d["date"]) > _next_school_day(last):
            break
        last, parts = date.fromisoformat(d.get("end") or d["date"]), parts + 1
    return {"date": first["date"], "end": last.isoformat() if last.isoformat() > first["date"] else None, "kind": "off",
            "title": first["title"], "parts": parts, "resume": _next_school_day(last).isoformat()}
