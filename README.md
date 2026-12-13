# The Packinghouse

Events, classes and public meetings in Clermont, Florida. The name, the newsletter (*Gem of the Hills*) and the funnies
(*the Minnehahas*) come from the Clermont Citrus Growers Association: its 1922 packinghouse shipped fruit under the
"Gem of the Hills" and "Minnehaha" labels.

Static pages read three JSON files that a Python script rebuilds twice a day from public feeds. There is no database and no
server code. Cloudflare deploys `main` on every push (Workers Builds, `wrangler.jsonc`), serving only `site/`.

## Layout

| Path | What it is |
| --- | --- |
| `site/` | Everything public. `index.html`, `events.html`, `meetings.html`, `404.html`, `assets/` (styles, the shared `ph.js`, fonts, Leaflet 1.9.4 vendored) |
| `site/data/events.json` | Every event and program from yesterday through 180 days ahead, merged from the four event sources |
| `site/data/meetings.json` | City and county meetings from 60 days back to a year ahead, with agenda files and agenda items |
| `site/data/home.json` | What the home page shows, precomputed: this week's events, the next meetings, the latest agenda, featured items |
| `site/data/featured.json` | **Edited by hand.** Up to 3 featured items for the home page, with optional start/end times |
| `pipeline/build.py` | The build: runs every source, merges, places events on the map, writes `site/data/` |
| `pipeline/sources.py` | One function per source; the order of `EVENT_SOURCES` is the order of trust when two list the same event |
| `pipeline/geocode.py` | Coordinates from Lake County's public address points, cached in `pipeline/state/geocode.json` |
| `pipeline/venues.json` | Venues the feeds name without a street address (Cooper Memorial Library, the Arts & Recreation Center…) |
| `pipeline/state/` | Not served. Each source's last good copy (`sources/`), the geocode cache and `run.json`, the last run's report |
| `tools/contrast.py` | Checks every text colour against its surfaces in both themes (≥ 4.5:1); run it after changing a token |
| `.github/workflows/nightly.yml` | Runs the build at 3:17 a.m. and 2:43 p.m. Eastern (an hour later in summer) and commits the data |

## Sources

| Source | Feed | Notes |
| --- | --- | --- |
| City of Clermont, Community Events | iCal, `catID=27` | Concerts, PAC shows, police and fire events |
| City of Clermont, Parks & Recreation Programs | iCal, `catID=28` | Classes and open play; listed as programs |
| Cooper Memorial Library (Lake County Library System, LibCal) | iCal, `cid=20114` | Programs; concerts, films and book sales count as events |
| Clermont Main Street (Squarespace) | `clermontdowntown.com/events?format=json` | Its map coordinates are Squarespace's default, so they are ignored |
| City of Clermont meetings (CivicClerk) | `clermontfl.api.civicclerk.com/v1/Events` | Agenda, packet and minutes PDFs and the agenda items |
| City of Clermont meeting calendar | iCal, `catID=26` | Meetings scheduled beyond what CivicClerk has posted |
| Lake County (CivicClerk) | `lakecountyfl.api.civicclerk.com/v1/Events` | County Commission, School Board, Water Authority, CRA |

CivicClerk stores local wall-clock times with a "Z" on the end: the Dec 8, 2026 council meeting is `15:00:00Z` in the API
and 3:00 PM on its agenda. The build reads those times as Eastern.

## When a source fails

Each source runs on its own. If one errors, or returns nothing when its last good run had three or more items, the build
keeps its last good copy, publishes everything else, and exits with code 2. The workflow commits the data and then fails,
so GitHub emails the repo owner. `pipeline/state/run.json` names the source and the error.

An address the county's layer can't match leaves its event unpinned (listed, not on the map) and appears under
`unplaced` in `run.json`. Add the venue to `pipeline/venues.json` and the next run pins it.

## Running it

```
python3 pipeline/build.py          # standard library only, Python 3.9+
python3 -m http.server -d site     # then open http://localhost:8000/events.html
python3 tools/contrast.py          # after any colour change
```

Locally, use `events.html` and `meetings.html`; on Cloudflare the same pages answer at `/events` and `/meetings`.

## Design

DM Serif Display for the one heading on each page and the wordmark, DM Sans for everything else. Light: a cream ground
(`#FBF7EE`), white cards, grove-green ink (`#15332A`), green links (`#1D6646`), citrus orange (`#F07D26`) only for today.
Dark: true black, `#121418` cards, white ink, `#7FD1A5` links. The footer's System · Light · Dark switch is per device
(localStorage `packinghouse.theme`), applied before first paint by the one-line script at the top of each page's `<head>`.
