"""Checks on the build's rules, with no network: python3 tools/test_pipeline.py (the nightly job runs it first)."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import build    # noqa: E402
import schools  # noqa: E402
import sources  # noqa: E402


def event(title, school="South Lake High", venue=None, address=None, lat=None, lng=None, time="6:00 PM", end="7:00 PM"):
    home = schools.BY_NAME[school]
    return schools.tidy_event({
        "title": title, "schools": [school], "time": time, "end_time": end, "venue": venue or school,
        "address": address or f"{home['address']}, {home['city']}",
        "lat": lat if lat is not None else home["lat"], "lng": lng if lng is not None else home["lng"]})


class Places(unittest.TestCase):
    def test_a_nickname_is_the_school_not_a_town_in_italy(self):
        e = event("Basketball Game (Away)", "Minneola Charter", "ERMS", "ERMS", "46.8419708", "10.3898874")
        self.assertEqual(e["venue"], "East Ridge Middle")
        self.assertAlmostEqual(e["lat"], 28.5386, 3)

    def test_away_games_are_at_the_other_school(self):
        self.assertEqual(event("Soccer, Girls JV @ East Ridge (Clermont)")["venue"], "East Ridge High")
        self.assertEqual(event("Soccer, Boys JV @ Mount Dora")["venue"], "Mt. Dora High")

    def test_an_away_game_somewhere_unknown_has_no_pin(self):
        e = event("Soccer, Girls JV @ Olympia (Orlando)")
        self.assertEqual((e["venue"], e["address"], e["lat"]), ("Olympia, Orlando", None, None))

    def test_home_games_stay_home(self):
        self.assertEqual(event("Soccer, Girls JV vs Lake Minneola")["venue"], "South Lake High")
        e = event("Basketball, Boys JV vs Apopka", venue="The Nest, 15600 Silver Eagle Road, Groveland, Florida, 34736",
                  address="The Nest, 15600 Silver Eagle Road, Groveland, Florida, 34736", lat="28.57", lng="-81.81")
        self.assertEqual((e["venue"], e["address"]), ("The Nest", "15600 Silver Eagle Road, Groveland"))
        self.assertIsInstance(e["lat"], float)

    def test_a_long_venue_is_read_from_its_address(self):
        e = event("Caponi Show", "Minneola Charter", address="Clermont Arts & Recreation Center, 3700 S Hwy 27, Clermont, FL 34711, USA",
                  lat="28.51", lng="-81.72")
        self.assertEqual(e["venue"], "Clermont Arts & Recreation Center")


    def test_a_place_with_only_a_street_is_named_by_its_town(self):
        e = event("Competitive Cheerleading JV", venue="700 E. Main St., Avon Park, FL", address="700 E. Main St., Avon Park, FL",
                  lat="27.59", lng="-81.5")
        self.assertEqual((e["venue"], e["address"]), ("Avon Park", "700 E. Main St., Avon Park"))

    def test_a_known_venue_has_one_address(self):
        class Geo:
            def venue(self, text):
                return {"name": "Clermont Performing Arts Center", "match": ["performing arts center"], "address": "3700 S US Hwy 27"} \
                    if "performing arts" in (text or "").lower() else None

            def locate(self, address):
                return 28.51, -81.72
        e = build.place({"venue": "Clermont Performing Arts Center", "address": "3500 S HWY 27, Clermont"}, Geo())
        self.assertEqual(e["address"], "3700 S US Hwy 27, Clermont")

    def test_the_street_is_found_after_a_room(self):
        import geocode
        self.assertEqual(geocode.normalize("Commission Chambers, 315 W. Main St., Tavares"), "315 W MAIN ST")
        self.assertEqual(geocode.normalize("3700 S. U.S. Highway 27, Clermont FL"), "3700 S US HWY 27")
        self.assertIsNone(geocode.normalize("Round Lake Room, 2nd Floor"))

    def test_meeting_places_read_as_one_line(self):
        self.assertEqual(schools.tidy_place("Commission Chambers-315 W. Main St., Tavares"), "Commission Chambers, 315 W. Main St., Tavares")
        self.assertEqual(schools.tidy_place("LCEA Main Office -1713 South St, Leesburg, FL 34748, USA"), "LCEA Main Office, 1713 South St, Leesburg")
        self.assertEqual(schools.tidy_place("Lake County Schools District Office- Board Room 201 W. Burleigh Blvd. Tavares, Fl"),
                         "Lake County Schools District Office, Board Room, 201 W. Burleigh Blvd., Tavares")
        self.assertEqual(schools.tidy_place("Mt. Plymouth-Sorrento Community Center"), "Mt. Plymouth-Sorrento Community Center")
        self.assertIsNone(schools.tidy_place(None))


class Dates(unittest.TestCase):
    def test_days_off_in_a_row_are_one_stretch(self):
        days = [{"date": "2027-01-01", "kind": "off", "title": "New Year's Day"},
                {"date": "2027-01-04", "kind": "off", "title": "No school for students: teacher work day"},
                {"date": "2027-01-05", "kind": "off", "title": "No school for students: teacher professional learning day"},
                {"date": "2027-01-06", "kind": "resume", "title": "Classes resume"},
                {"date": "2027-01-18", "kind": "off", "title": "Martin Luther King Jr. Day"}]
        off = schools.time_off(days)
        self.assertEqual((off["date"], off["end"], off["resume"], off["parts"]), ("2027-01-01", "2027-01-05", "2027-01-06", 3))
        one = schools.time_off(days[4:])
        self.assertEqual((one["end"], one["resume"], one["title"]), (None, "2027-01-19", "Martin Luther King Jr. Day"))
        self.assertIsNone(schools.time_off(days[3:4]))

    def test_midnight_means_no_time_was_given(self):
        e = event("Competitive Cheerleading JV @ ", time="12:00 AM", end=None)
        self.assertEqual((e["title"], e["time"], e["tba"]), ("Competitive Cheerleading JV", None, True))

    def test_the_district_calendar_is_not_repeated(self):
        self.assertIsNone(event("Non-Student Day/MLK", "Windy Hill Middle", time="8:00 AM", end="9:00 AM"))


class Words(unittest.TestCase):
    def test_links_end_where_they_end(self):
        self.assertEqual(schools.post_link("", ["https://docs.google.com/d/1/edit?usp=sharingBrian"]),
                         "https://docs.google.com/d/1/edit?usp=sharing")
        self.assertIsNone(schools.post_link("", ["javascript:alert(1)"]))

    def test_a_standing_club_is_a_program_and_a_show_is_an_event(self):
        kind = sources.library_kind
        self.assertEqual(kind("Mahjong @ Cooper & Cooper Game Day", ["Arts & Entertainment"], 25), "program")
        self.assertEqual(kind("Clermont Ukuleles", ["Arts & Entertainment", "Community Engagement"], 6), "program")
        self.assertEqual(kind("Teen Club", ["Arts & Entertainment", "Youth Program"], 2), "program")
        self.assertEqual(kind("Cooper Presents: Mike Morley & Friends", ["Arts & Entertainment", "Family Event"], 2), "event")
        self.assertEqual(kind("Family Movie Day", ["Film"], 6), "event")
        self.assertEqual(kind("Library & Me Storytime", ["Storytime"], 34), "program")
        rows = [{"title": "Sketch & Color at the Library", "tags": ["Arts & Entertainment"], "kind": "event"}] * 4
        self.assertEqual({e["kind"] for e in sources.library_kinds(rows)}, {"program"})

    def test_an_opponent_is_not_shouted(self):
        self.assertEqual(schools.calm("Game - Girls Basketball VS EAST RIDGE"), "Game - Girls Basketball vs East Ridge")
        self.assertEqual(schools.calm("Game (8th Grade Night) - Soccer @ GRAY"), "Game (8th Grade Night) - Soccer @ Gray")
        self.assertEqual(schools.calm("Game VS ERMS"), "Game vs ERMS")
        self.assertEqual(schools.calm("FAST MATH (2nd Grade)"), "FAST MATH (2nd Grade)")
        self.assertEqual(event("Game - Girls Basketball @ GRAY", "Windy Hill Middle")["venue"], "Cecil E. Gray Middle")

    def test_categories(self):
        self.assertEqual(sources.categorize("Chef Warren - Cooking Sous Vide", ["Arts & Entertainment"], "Community"), "Classes")
        self.assertEqual(sources.categorize("Mind Magic", [], "Community", "Clermont Performing Arts Center"), "Arts & Culture")

    def test_county_boards_have_their_own_names(self):
        self.assertEqual(sources.body_for("County Commission", "BCC - Regular Board Meeting"), "County Commission")
        self.assertEqual(sources.body_for("County Commission", "Parks, Recreation and Trails Advisory Board"),
                         "Parks, Recreation and Trails Advisory Board")

    def test_the_latest_agenda_is_one_that_decides_something(self):
        def m(day, section, item):
            return {"date": day, "cancelled": False, "items": [{"section": section, "items": [item], "more": 0}]}
        routine = m("2027-01-04", "Minutes approval", "Approval of the November 3 minutes")
        real = m("2027-01-05", "New business", "Ordinance No. 2027-004 Johns Lake Auto Rezoning")
        self.assertIs(build.latest_agenda([routine, real], date(2027, 1, 1))[0], real)


class Gate(unittest.TestCase):
    def test_nothing_impossible_is_published(self):
        ok = {"id": "a", "title": "A", "date": "2027-01-01", "url": "https://x", "lat": 28.5, "lng": -81.7}
        build.check([ok], [])
        for bad in ({"lat": 46.8, "lng": 10.4}, {"lat": "28.5", "lng": "-81.7"}, {"url": "javascript:1"}):
            with self.assertRaises(SystemExit):
                build.check([{**ok, **bad}], [])


if __name__ == "__main__":
    unittest.main()
