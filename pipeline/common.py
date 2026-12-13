"""Shared helpers for the nightly pipeline: HTTP, time, text cleanup."""

import html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SITE_DATA = ROOT / "site" / "data"
STATE = ROOT / "pipeline" / "state"
TZ = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; PackinghouseBot/1.0; +https://github.com/croix18/packinghouse)"


class SourceError(Exception):
    """A source could not be fetched or parsed."""


def get(url, *, as_json=False, timeout=40, tries=3):
    """GET a URL with a couple of retries. Returns text or parsed JSON."""
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if as_json else body
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise SourceError(f"{url}: {last}")


def now():
    return datetime.now(TZ)


def today():
    return now().date()


def window(days_back, days_ahead):
    t = today()
    return t - timedelta(days=days_back), t + timedelta(days=days_ahead)


def clean(text):
    """HTML and iCal escapes to plain, single-spaced text."""
    if not text:
        return ""
    # iCal escapes first: CivicPlus writes "&amp\;", which only unescapes once the backslash is gone
    text = text.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").replace("\\", "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(html.unescape(text))
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip(" -")


def shorten(text, limit=240):
    text = clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def slug(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


STOP = {"the", "a", "an", "of", "and", "at", "in", "on", "for", "with", "to", "meeting"}


def title_key(title):
    """A loose key for spotting the same event listed by two sources."""
    words = [w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP]
    return " ".join(words)


def clock(dt):
    """7:30 PM style, no leading zero."""
    return dt.strftime("%I:%M %p").lstrip("0")


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path, data, *, compact=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=1)
    path.write_text(text + "\n")
