# The Packinghouse

Events, classes, public meetings and Lake County Schools in Clermont, Florida. The name, the newsletter (*Gem of the Hills*) and the funnies
(*the Minnehahas*) come from the Clermont Citrus Growers Association: its 1922 packinghouse shipped fruit under the
"Gem of the Hills" and "Minnehaha" labels.

Static pages read three JSON files that a Python script rebuilds twice a day from public feeds. There is no database and no
server code. Cloudflare deploys `main` on every push (Workers Builds, `wrangler.jsonc`), serving only `site/`.

## Layout

| Path | What it is |
| --- | --- |
| `site/` | Everything public. `index.html`, `events.html`, `meetings.html`, `schools.html`, `404.html`, `assets/` (styles, the shared `ph.js`, fonts, Leaflet 1.9.4 vendored) |
| `site/data/events.json` | Every event and program from yesterday through 180 days ahead, merged from the four event sources |
| `site/data/meetings.json` | City and county meetings from 60 days back to a year ahead, with agenda files and agenda items |
| `site/data/schools.json` | The district calendar's coming days, every school (grades, enrollment, address, site), six weeks of school and district announcements, the district's recent videos |
| `site/data/home.json` | What the home page shows, precomputed: this week's events, the next meetings, the latest agenda, featured items |
| `site/data/featured.json` | **Edited by hand.** Up to 3 featured items for the home page, with optional start/end times |
| `pipeline/build.py` | The build: runs every source, merges, places events on the map, writes `site/data/` |
| `pipeline/sources.py` | One function per source; the order of `EVENT_SOURCES` is the order of trust when two list the same event |
| `pipeline/geocode.py` | Coordinates from Lake County's public address points, cached in `pipeline/state/geocode.json` |
| `pipeline/schools.py` | Lake County Schools: school and district events, live feeds, BoardDocs agendas, YouTube |
| `pipeline/schools_ref.json` | The 50 schools: their ids on the district's school platform joined to the federal school directory. Rebuild yearly with `tools/refresh_schools.py` |
| `pipeline/school_calendar.json` | **Typed by hand** from the district's 2026–27 student calendar PDF. Replace when the 2027–28 calendar is approved |
| `pipeline/venues.json` | Venues the feeds name without a street address (Cooper Memorial Library, the Arts & Recreation Center…) |
| `pipeline/state/` | Not served. Each source's last good copy (`sources/`), the geocode cache and `run.json`, the last run's report |
| `tools/contrast.py` | Checks every text colour against its surfaces in both themes (≥ 4.5:1); run it after changing a token |
| `.github/workflows/nightly.yml` | Runs the build at 3:17 a.m. and 2:43 p.m. Eastern (an hour later in summer) and commits the data |

## Sources

| Source | Feed | Notes |
| --- | --- | --- |
| City of Clermont, Community Events | iCal, `catID=27` | Concerts, PAC shows, police and fire events |
| City of Clermont, Parks & Recreation Programs | iCal, `catID=28` | Classes and open play; listed as programs |
| Cooper Memorial Library (Lake County Library System, LibCal) | iCal, `cid=20114` | Programs; shows, films and book sales count as events. A standing club does not, whatever the library tags it (`library_kind` in `pipeline/sources.py`): a weekly Mahjong table was 25 "events" |
| Clermont Main Street (Squarespace) | `clermontdowntown.com/events?format=json` | Its map coordinates are Squarespace's default, so they are ignored |
| City of Clermont meetings (CivicClerk) | `clermontfl.api.civicclerk.com/v1/Events` | Agenda, packet and minutes PDFs and the agenda items |
| City of Clermont meeting calendar | iCal, `catID=26` | Meetings scheduled beyond what CivicClerk has posted |
| Lake County (CivicClerk) | `lakecountyfl.api.civicclerk.com/v1/Events` | County Commission, School Board, Water Authority, CRA |

**Lake County Schools** (Dec 13, 2026, Croix: *"I also want as much school and school board data that can possibly be found"*):

| Source | Feed | Notes |
| --- | --- | --- |
| The district's and South Lake schools' events | `thrillshare.com/api/v4/o/<org>/cms/events` | What each school site's Events page reads. Calendar repeats (winter break, grading periods) are dropped: `school_calendar.json` says them once. Athletics come through here where a school posts them (South Lake High does) |
| Every school's and the district's announcements | `thrillshare.com/api/v4/o/<org>/cms/live_feeds` | Six weeks, all 50 schools. The district sends each school its own copy of a post (366 copies of 27 posts in 45 days); kept once, credited to the district |
| School Board agendas | BoardDocs `go.boarddocs.com/fla/lake`, `BD-GetMeetingsList` and `BD-GetAgenda` | Every agenda item for meetings 60 days either side of today; the meeting's page links to BoardDocs |
| School Board meeting times and rooms, bargaining sessions, Education Foundation | The district's events (org 19157) and Lake County's CivicClerk | The county portal lists the board's regular meetings a year ahead; BoardDocs' copy wins when both have a date |
| Videos | YouTube feed of `@lakeschools` | Board meetings and workshops are matched to their meeting by the date in the title |
| The school list | `schools_ref.json` (see above) | Enrollment is 2023–24, the newest federal year |

**Teaching jobs** (Dec 15, 2026) are on the Schools page but not in this repository, on purpose. Lake County Schools posts its
openings on SchoolSpring (lakecsd.schoolspring.com), whose terms allow personal, noncommercial use and not redistribution. So
the page asks `live/jobs.json`, which is not a file here: the Android app and mrshaffer.org's teacher section each answer it
by asking SchoolSpring for the one person using them. Anywhere else, the request finds nothing and the section is a link to the board.
Don't add a pipeline source for it or serve `live/jobs.json` publicly without PowerSchool's written approval. (Beware
applitrack.com/lake: that is Lake County, *Illinois*.)

Not included: **school grades** (FLDOE's site turns away scripts; send its "School Grades (Excel)" file once a year and it
can be added to `schools_ref.json`) and **MaxPreps** schedules (its terms forbid copying). Every request carries the
PackinghouseBot User-Agent; a source that refuses it is left out, not worked around.

CivicClerk stores local wall-clock times with a "Z" on the end: the Dec 8, 2026 council meeting is `15:00:00Z` in the API
and 3:00 PM on its agenda. The build reads those times as Eastern.

**The city's three calendar feeds are paused** (Jan 1, 2027). The city's robots.txt asks every bot to stay out of
`/common/modules/icalendar/`, and since Dec 19 its site answers this one with a browser check. The build doesn't ask, and
doesn't get around it: the Dec 19 copies stay up until their dates pass, the footer says how old they are, and a city event
says to check before going. City agendas still come from CivicClerk. If the city allows the bot, delete the `"paused"` lines
in `pipeline/sources.py`. Thrillshare's robots.txt (the schools' events and announcements) also turns bots away, though it
still answers; whether to keep reading it is Croix's call.

**School events' places.** The feed gives a nickname whatever coordinates it finds ("ERMS" was in Italy) and lists an away
game with no place at the home school. `tidy_event` in `pipeline/schools.py` names the real school, drops coordinates outside
central Florida, and leaves an away game unpinned when it can't tell.

**Said once, and plainly.** The feeds write the same thing several ways, so the build settles it: a known venue always
has the address in `venues.json` (the city has listed its Performing Arts Center at 3500 and at 3700 S Hwy 27), a meeting's
room and street read as one line (`tidy_place`), an opponent in capitals is lowered (`calm`), and days off in a row are one
stretch with the day classes resume (`time_off`, what the home page shows). These run when the data is built, not when a
feed is read, so they hold for a saved copy too.

## When a source fails

Each source runs on its own. If one errors, or returns nothing when its last good run had three or more items, the build
keeps its last good copy, publishes everything else, and exits with code 2. The workflow commits the data and then fails,
so GitHub emails the repo owner. `pipeline/state/run.json` names the source and the error.

The build also stops, publishing nothing, if an event is pinned outside central Florida, a link isn't a web address, or two
listings share an id.

An address the county's layer can't match leaves its event unpinned (listed, not on the map) and appears under
`unplaced` in `run.json`. Add the venue to `pipeline/venues.json` and the next run pins it.

## Running it

```
python3 pipeline/build.py          # standard library only, Python 3.9+
python3 pipeline/build.py --offline  # from the last good copies, asking no one
python3 tools/test_pipeline.py     # the build's rules; the nightly job runs it before building
python3 -m http.server -d site     # then open http://localhost:8000/events.html
python3 tools/contrast.py          # after any colour change
```

Locally, use `events.html` and `meetings.html`; on Cloudflare the same pages answer at `/events` and `/meetings`.

## Design

DM Serif Display for the one heading on each page and the wordmark, DM Sans for everything else. Light: a cream ground
(`#FBF7EE`), white cards, grove-green ink (`#15332A`), green links (`#1D6646`), citrus orange (`#F07D26`) only for today.
Dark: true black, `#121418` cards, white ink, `#7FD1A5` links. The footer's System · Light · Dark switch is per device
(localStorage `packinghouse.theme`), applied before first paint by the one-line script at the top of each page's `<head>`.

**Events** has a search box and one **Filter** button; what to show, when and the category are in the sheet it opens (from
the bottom on a phone), and the line under the search box says what they are set to ("14 classes and programs · next
7 days"). Opening the sheet is a step in the history, so a phone's Back button closes it.

**Schools** opens on one school, `HOME` in `site/schools.html` (Windy Hill Middle), until the picker is used; the choice is
per device (localStorage `packinghouse.school`, `all` for every South Lake school). On a phone its sections run calendar,
the school's next events, the School Board, teaching jobs, announcements, videos; on a wide screen they sit in two columns.

On a phone the page's name is in the header (or the Android app's tab bar), so Events, Meetings and Schools don't repeat it
as a heading.
