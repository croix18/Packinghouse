"""A small iCalendar reader: enough for the CivicPlus and LibCal feeds, no dependencies."""

import re
from datetime import date, datetime, timedelta, timezone

from common import TZ


def _unfold(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n[ \t]", "", text)


def _value(raw, params):
    """Turn a DTSTART/DTEND value into (datetime-in-Eastern or date, all_day)."""
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", raw):
        return date(int(raw[:4]), int(raw[4:6]), int(raw[6:8])), True
    dt = datetime.strptime(raw.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    if raw.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc).astimezone(TZ)
    else:
        # TZID=America/New_York, or a floating time: both mean local time here
        dt = dt.replace(tzinfo=TZ)
    return dt, False


def parse(text):
    """Return a list of dicts: uid, summary, description, location, url, categories, start, end, all_day."""
    events = []
    for block in re.findall(r"BEGIN:VEVENT\n(.*?)\nEND:VEVENT", _unfold(text), re.S):
        props = {}
        for line in block.split("\n"):
            m = re.match(r"^([A-Z-]+)((?:;[^:]*)?):(.*)$", line)
            if m:
                props.setdefault(m.group(1), (m.group(2), m.group(3)))
        if "DTSTART" not in props or "SUMMARY" not in props:
            continue
        start, all_day = _value(props["DTSTART"][1].strip(), props["DTSTART"][0])
        end = None
        if "DTEND" in props:
            end, _ = _value(props["DTEND"][1].strip(), props["DTEND"][0])
            if all_day and isinstance(end, date):
                end = end - timedelta(days=1)  # DTEND is exclusive for all-day events
        events.append({
            "uid": props.get("UID", ("", ""))[1].strip(),
            "summary": props["SUMMARY"][1],
            "description": props.get("DESCRIPTION", ("", ""))[1],
            "location": props.get("LOCATION", ("", ""))[1],
            "url": props.get("URL", ("", ""))[1].strip(),
            "categories": [c.strip() for c in props.get("CATEGORIES", ("", ""))[1].split(",") if c.strip()],
            "start": start,
            "end": end,
            "all_day": all_day,
            "recurring": "RRULE" in props,
        })
    return events
