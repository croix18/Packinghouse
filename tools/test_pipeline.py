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


class Dates(unittest.TestCase):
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
