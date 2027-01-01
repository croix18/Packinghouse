"""Every outside source the site reads, one function each.

Event sources return a list of event dicts; meeting sources return a list of meeting dicts. A source that cannot be read
raises SourceError, and build.py falls back to its last good copy.
"""

import re
from datetime import date, datetime, timezone

import ical
from common import TZ, SourceError, clean, clock, get, shorten, slug, window

CITY_ICAL = "https://www.clermontfl.gov/common/modules/iCalendar/iCalendar.aspx?catID={cat}&feed=calendar"
LIBRARY_ICAL = "https://mylakelibrary.libcal.com/ical_subscribe.php?src=p&cid=20114"
MAIN_STREET = "https://clermontdowntown.com/events?format=json"

CATEGORIES = [
    ("Classes", r"master gardener|\bchef\b|cooking"),
    ("Community", r"mahjong|game day|commander league"),
    ("Family", r"story ?time|\bbaby\b|\bkids?\b|children|family|youth|\bteens?\b|\btots?\b|lego|scavenger|toddler"),
    ("Sports & Fitness", r"basketball|pickleball|yoga|fitness|zumba|jazzercise|martial|\brun\b|\b5k\b|triathlon|swim|"
                         r"volleyball|soccer|tennis|\bgolf\b|cycling|\bbike\b|karate|taekwondo|workout|exercise|tai chi"),
    ("Arts & Culture", r"concert|music|choir|orchestra|philharmon|\bband\b|\bjazz\b|theat(er|re)|\bshow\b|\bfilm\b|movie|cinema|"
                       r"\bart\b|\barts\b|sketch|crafter|comedy|paint|poetry|ukulele|quilt"),
    ("Community", r"market|farmers|stroll|festival|parade|holiday|tree lighting|christmas|\bfair\b|cruise|celebration|"
                  r"veterans|smoke alarm|police|\bfire\b|cleanup|volunteer"),
    ("Classes", r"\bclass\b|classes|workshop|technology|computer|\besl\b|lesson|academy|seminar|tutor|\btax\b"),
    ("Books & Library", r"book|author|reading|library|writers?"),
]


def categorize(title, tags, default, venue=""):
    """The title decides; the source's own tags only when it says nothing (the library tags cooking "Arts & Entertainment")."""
    for text in (title.lower(), " ".join(tags).lower()):
        for name, pattern in CATEGORIES:
            if re.search(pattern, text):
                return name
    return "Arts & Culture" if "performing arts" in (venue or "").lower() else default


def _event(source, kind, *, title, start, end, all_day, venue, address, url, summary="", tags=(), default_cat="Community",
           uid=""):
    title = clean(title)
    day = start if isinstance(start, date) and not isinstance(start, datetime) else start.date()
    end_day = None
    if end is not None:
        end_day = end if isinstance(end, date) and not isinstance(end, datetime) else end.date()
    ident = slug(f"{source}-{uid or title}-{day.isoformat()}")[:90]
    return {
        "id": ident,
        "title": title,
        "kind": kind,
        "category": categorize(title, tags, default_cat, venue),
        "tags": list(tags),
        "date": day.isoformat(),
        "end_date": end_day.isoformat() if end_day and end_day > day else None,
        "time": None if all_day else clock(start),
        "end_time": None if all_day or not isinstance(end, datetime) or end.date() != day or end.strftime("%H%M") == "2359"
                    else clock(end),
        "sort": start.isoformat() if isinstance(start, datetime) else f"{day.isoformat()}T00:00",
        "venue": venue or None,
        "address": address or None,
        "lat": None,
        "lng": None,
        "summary": shorten(summary) if summary else "",
        "url": url,
        "source": source,
    }


def _split_location(text):
    """'Clermont Performing Arts Center - 3700 S HWY 27 Clermont FL 34711' -> (venue, address)."""
    text = clean(text)
    if not text:
        return None, None
    if " - " in text:
        venue, address = text.split(" - ", 1)
    elif re.match(r"^\d", text):
        venue, address = "", text
    else:
        venue, address = text, ""
    venue = venue.strip()
    if len(venue) > 70:  # a description pasted into the location field
        venue = ""
    address = re.sub(r",?\s+(Clermont|Minneola|Groveland|Tavares)\s+FL\s*\d{0,5}$", r", \1", address.strip())
    return venue or None, address or None


def city_calendar(cat, source, kind, default_cat):
    def fetch():
        text = get(CITY_ICAL.format(cat=cat))
        if "BEGIN:VCALENDAR" not in text:
            raise SourceError(f"city calendar {cat}: not an iCal feed")
        out = []
        for e in ical.parse(text):
            venue, address = _split_location(e["location"])
            link = re.search(r"https?://\S+", clean(e["description"]))
            out.append(_event(source, kind, title=e["summary"], start=e["start"], end=e["end"], all_day=e["all_day"],
                              venue=venue, address=address, url=link.group(0) if link else "https://www.clermontfl.gov/calendar.aspx",
                              default_cat=default_cat, uid=e["uid"]))
        return out
    return fetch


# The library files its clubs under "Arts & Entertainment" beside its concerts: a weekly Mahjong table was an "event" 25
# times over and led the home page (Jan 2027). A standing meetup is a program; a show, a film or a book sale is an event.
LIBRARY_EVENT_TAGS = {"Film", "Book Sale", "Special Event", "Friends Event"}
STANDING = re.compile(r"\b(clubs?|groups?|league|game day|mahjong|ukuleles)\b", re.I)


def library_kind(title, tags, times_listed):
    """"event" for what happens once or is a show; "program" for what meets again and again."""
    if LIBRARY_EVENT_TAGS & set(tags) or title.lower().startswith("cooper presents"):
        return "event"
    if "Arts & Entertainment" not in tags or STANDING.search(title) or times_listed >= 4:
        return "program"
    return "event"


def library_kinds(items):
    """Every library listing with its kind decided. The build runs this over a saved copy too, so a changed rule holds for
    listings gathered before it."""
    listed = {}
    for e in items:
        listed[e["title"]] = listed.get(e["title"], 0) + 1
    return [{**e, "kind": library_kind(e["title"], e["tags"], listed[e["title"]])} for e in items]


def library():
    text = get(LIBRARY_ICAL)
    if "BEGIN:VCALENDAR" not in text:
        raise SourceError("library: not an iCal feed")
    out = []
    for e in ical.parse(text):
        loc = clean(e["location"])
        room = loc.split(",")[0].strip() if "," in loc else None
        ev = _event("library", "program", title=e["summary"], start=e["start"], end=e["end"], all_day=e["all_day"],
                    venue="Cooper Memorial Library", address=None, url=e["url"], summary=e["description"], tags=e["categories"],
                    default_cat="Books & Library", uid=e["uid"])
        ev["room"] = room if room and room != "Cooper Memorial Library" else None
        out.append(ev)
    return library_kinds(out)


def main_street():
    data = get(MAIN_STREET, as_json=True)
    if "upcoming" not in data:
        raise SourceError("main street: no 'upcoming' list")
    out = []
    for e in data["upcoming"]:
        start = datetime.fromtimestamp(e["startDate"] / 1000, timezone.utc).astimezone(TZ)
        end = datetime.fromtimestamp(e["endDate"] / 1000, timezone.utc).astimezone(TZ) if e.get("endDate") else None
        loc = e.get("location") or {}
        address = ", ".join(x for x in [loc.get("addressLine1"), loc.get("addressLine2")] if x)
        out.append(_event("main-street", "event", title=e["title"], start=start, end=end, all_day=False,
                          venue=loc.get("addressTitle") or "Downtown Clermont", address=address,
                          url="https://clermontdowntown.com" + e.get("fullUrl", "/events"),
                          summary=e.get("excerpt") or "", tags=[t for t in e.get("tags") or []], uid=e.get("id", "")))
    return out


# Since Dec 19, 2026 the city's site answers this bot with a browser check, and its robots.txt (changed Oct 20, 2026) asks
# every bot to stay out of /common/modules/icalendar/. So these feeds are not asked any more: the last copies stay up,
# dated in the footer, until their events pass. If the city allows the bot, delete the "paused" lines.
CITY_PAUSED = "The city's robots.txt asks bots to leave its calendar feeds alone"

EVENT_SOURCES = [
    {"key": "city-events", "name": "City of Clermont", "url": "https://www.clermontfl.gov/calendar.aspx",
     "fetch": city_calendar(27, "city-events", "event", "Community"), "default_cat": "Community", "paused": CITY_PAUSED},
    {"key": "main-street", "name": "Clermont Main Street", "url": "https://clermontdowntown.com/events",
     "fetch": main_street, "default_cat": "Community"},
    {"key": "library", "name": "Cooper Memorial Library", "url": "https://mylakelibrary.libcal.com/calendar/cml",
     "fetch": library, "default_cat": "Books & Library"},
    {"key": "city-rec", "name": "Clermont Parks & Recreation", "url": "https://www.clermontfl.gov/calendar.aspx",
     "fetch": city_calendar(28, "city-rec", "program", "Classes"), "default_cat": "Classes", "paused": CITY_PAUSED},
]


# ---------------------------------------------------------------- meetings

CIVICCLERK = {
    "clermont": {"tenant": "clermontfl", "jurisdiction": "Clermont"},
    "lake": {"tenant": "lakecountyfl", "jurisdiction": "Lake County"},
}
BODY_NAMES = {
    "City Council Meeting": "City Council",
    "City Council Workshop": "City Council Workshop",
    "Planning and Zoning Commission": "Planning & Zoning Commission",
    "Community Redevelopment Agency": "Community Redevelopment Agency",
    "Code Enforcement Hearing(s)": "Code Enforcement Board",
    "Board of County Commissioners": "County Commission",
    "Lake County Schools": "School Board",
    "CRA": "County Redevelopment Agency",
}
BOILERPLATE = re.compile(r"^(call to order|invocation|pledge|roll call|adjourn|moment of silence|"
                         r"public comment|reports?$|announcements?$|to view|intermission|welcome)", re.I)


def body_for(body, title):
    """The county files its advisory boards and workshops under "Board of County Commissioners"; the title says which it is."""
    if body != "County Commission" or re.search(r"\bBCC\b|county commission", title, re.I):
        return body
    if re.search(r"workshop", title, re.I):
        return "County Commission Workshop"
    if re.search(r"\bCRA\b", title):
        return "County Redevelopment Agency"
    return title if re.search(r"board|committee|council|authority|agency", title, re.I) else body


def _sentence_case(text):
    text = clean(text)
    if text.isupper():
        text = text.capitalize()
        text = re.sub(r"\b(cra|p&z|rfq|rfp|bcc|fdot|lake county|clermont)\b",
                      lambda m: m.group(0).upper() if len(m.group(0)) <= 4 else m.group(0).title(), text)
    return text


def _items(tenant, agenda_id):
    data = get(f"https://{tenant}.api.civicclerk.com/v1/Meetings/{agenda_id}", as_json=True)
    sections = []
    for sec in data.get("items") or []:
        name = clean(sec.get("agendaObjectItemName") or "")
        if not name or BOILERPLATE.match(name):
            continue
        kids = [shorten(_sentence_case(k.get("agendaObjectItemName") or ""), 170)
                for k in sec.get("childItems") or []]
        kids = [k for k in kids if k]
        sections.append({"section": _sentence_case(name), "items": kids[:15], "more": max(0, len(kids) - 15)})
    return sections


def civicclerk(which, days_back=60, days_ahead=200, detail_days=45):
    conf = CIVICCLERK[which]
    tenant = conf["tenant"]

    def fetch():
        lo, hi = window(days_back, days_ahead)
        url = (f"https://{tenant}.api.civicclerk.com/v1/Events?$filter=startDateTime%20ge%20{lo}T00:00:00Z%20and%20"
               f"startDateTime%20le%20{hi}T23:59:59Z&$orderby=startDateTime&$top=500")
        rows = []
        while url:
            data = get(url, as_json=True)
            if "value" not in data:
                raise SourceError(f"{tenant}: unexpected answer")
            rows += data["value"]
            url = data.get("@odata.nextLink")
        dlo, dhi = window(detail_days, detail_days)
        out = []
        for r in rows:
            if r.get("isDeleted") or r.get("isPublished") != "Published":
                continue
            # CivicClerk stores local wall-clock time with a "Z" on the end (Dec 8, 2026 council: "15:00:00Z" = 3:00 PM)
            start = datetime.strptime(r["startDateTime"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=TZ)
            category = r.get("categoryName") or r.get("eventCategoryName") or ""
            body = BODY_NAMES.get(category, category)
            title = clean(r.get("eventName") or body)
            files = {}
            for f in r.get("publishedFiles") or []:
                kind = (f.get("type") or "").lower()
                link = f"https://{tenant}.api.civicclerk.com/v1/Meetings/GetMeetingFileStream(fileId={f['fileId']},plainText=false)"
                if kind == "agenda":
                    files["agenda_url"] = link
                elif "packet" in kind:
                    files["packet_url"] = link
                elif "minutes" in kind:
                    files["minutes_url"] = link
            loc = r.get("eventLocation") or {}
            address = ", ".join(x for x in [loc.get("address1"), loc.get("city")] if x)
            items = []
            if r.get("agendaId") and dlo <= start.date() <= dhi and files.get("agenda_url"):
                try:
                    items = _items(tenant, r["agendaId"])
                except SourceError:
                    items = []
            cancelled = bool(re.search(r"cancel", title, re.I))
            out.append({
                "id": slug(f"{which}-{r['id']}"),
                # the School Board streams its regular meetings through the county's portal; they are the schools' meetings
                "jurisdiction": "Lake County Schools" if category == "Lake County Schools" else conf["jurisdiction"],
                "body": body,
                "title": re.sub(r"\s*[-–]?\s*cancel+ed\s*$", "", title, flags=re.I),
                "date": start.date().isoformat(),
                "time": None if start.strftime("%H%M") == "0000" else clock(start),
                "sort": start.isoformat(),
                "address": address or None,
                "cancelled": cancelled,
                "page_url": f"https://{tenant}.portal.civicclerk.com/event/{r['id']}/overview",
                **files,
                "items": items,
                "source": f"{which}-civicclerk",
            })
        return out
    return fetch


def city_meeting_schedule():
    """Clermont's own calendar of public meetings: further ahead than CivicClerk, with no agendas."""
    text = get(CITY_ICAL.format(cat=26))
    if "BEGIN:VCALENDAR" not in text:
        raise SourceError("city hall calendar: not an iCal feed")
    out = []
    for e in ical.parse(text):
        title = clean(e["summary"])
        cancelled = bool(re.search(r"cancel", title, re.I))
        title = re.sub(r"\s*[-–]\s*cancel+ed\s*$", "", title, flags=re.I).strip()
        _, address = _split_location(e["location"])
        start = e["start"]
        link = re.search(r"https?://\S+", clean(e["description"]))
        body = re.sub(r"\s*\(.*?\)", "", title)
        body = re.sub(r"\s*meeting$", "", body, flags=re.I).strip()
        out.append({
            "id": slug(f"clermont-cal-{e['uid']}"),
            "jurisdiction": "Clermont",
            "body": body,
            "title": title,
            "date": (start if e["all_day"] else start.date()).isoformat(),
            "time": None if e["all_day"] else clock(start),
            "sort": start.isoformat() if not e["all_day"] else f"{start.isoformat()}T00:00",
            "address": address,
            "cancelled": cancelled,
            "page_url": link.group(0) if link else "https://www.clermontfl.gov/calendar.aspx",
            "items": [],
            "source": "clermont-calendar",
        })
    return out


MEETING_SOURCES = [
    {"key": "clermont-civicclerk", "name": "City of Clermont (CivicClerk)", "url": "https://clermontfl.portal.civicclerk.com/",
     "fetch": civicclerk("clermont")},
    {"key": "clermont-calendar", "name": "City of Clermont meeting calendar", "url": "https://www.clermontfl.gov/calendar.aspx",
     "fetch": city_meeting_schedule, "paused": CITY_PAUSED},
    {"key": "lake-civicclerk", "name": "Lake County (CivicClerk)", "url": "https://lakecountyfl.portal.civicclerk.com/",
     "fetch": civicclerk("lake", days_back=130, days_ahead=200)},
]
