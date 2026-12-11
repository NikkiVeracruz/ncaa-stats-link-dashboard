"""NCAA hockey in the live tracker (DEC-010). Offline: no network.

Event shapes follow ESPN's real hockey scoreboard answers of Dec 10 2026 (read-only trial NCAA-RESEARCH-012):
no group filter, a finished game with only a highlights video link, scheduled and live games with no links.
"""
import json
import unittest
from datetime import date, datetime, timedelta, timezone

import ncaa_poc
from ncaa_poc import HOCKEY, SPORTS, scoreboard_url
from tracker import (OPTIONAL, TRACKED, collect, directory, espn_links, from_event, make_feed,
                     requested_days, school_link, window_days)

DAY = date(2026, 12, 10)
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=timezone.utc)
HIGHLIGHTS = [{"language": "en-US", "rel": ["highlights", "desktop"],
               "href": "https://www.espn.com/mens-college-hockey/video?gameId=401923168", "text": "Highlights"}]


def team(tid, name):
    return {"id": tid, "displayName": name, "location": name.rsplit(" ", 1)[0]}


def hockey_event(eid="401923168", home=("194", "Ohio State Buckeyes"), away=("127", "Michigan State Spartans"),
                 start="2026-12-10T23:00Z", state="post", name="STATUS_FINAL", completed=True, scores=("4", "5"),
                 links=None, league="mens"):
    return {"id": eid, "date": start,
            "status": {"type": {"state": state, "name": name, "completed": completed, "shortDetail": "Final/OT"},
                       "displayClock": "4:43", "period": 4},
            "competitions": [{"neutralSite": False, "competitors": [
                {"homeAway": "home", "team": team(*home), "score": scores[0]},
                {"homeAway": "away", "team": team(*away), "score": scores[1]}]}],
            "links": HIGHLIGHTS if links is None else links}


def basketball_event(eid="401923326"):
    return {"id": eid, "date": "2026-12-10T23:30Z",
            "status": {"type": {"state": "pre", "name": "STATUS_SCHEDULED", "completed": False}, "displayClock": "0:00", "period": 0},
            "competitions": [{"neutralSite": False, "competitors": [
                {"homeAway": "home", "team": team("2529", "Sacred Heart Pioneers"), "score": "0"},
                {"homeAway": "away", "team": team("2349", "UMass Lowell River Hawks"), "score": "0"}]}]}


def fetcher(by_league, fail=()):
    """Answer a scoreboard request from a dict keyed by a piece of the address. Anything in `fail` raises."""
    def fetch(url):
        for bad in fail:
            if bad in url:
                raise OSError("ESPN did not answer")
        for part, payload in by_league.items():
            if part in url:
                return payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return b'{"events":[]}'
    return fetch


class HockeyTests(unittest.TestCase):
    def setUp(self):
        self.idx, self.rows = directory()

    # ---- what is tracked ----
    def test_hockey_is_separate_from_the_research_sports(self):
        self.assertEqual(sorted(HOCKEY), ["MIH", "WIH"])
        self.assertEqual(sorted(SPORTS), ["FBS", "FCS", "MBB", "WBB"], "the probes keep their old scope")
        self.assertEqual(sorted(TRACKED), ["FBS", "FCS", "MBB", "MIH", "WBB", "WIH"])
        self.assertEqual(OPTIONAL, frozenset({"MIH", "WIH"}))

    def test_the_hockey_address_has_no_group_and_the_old_ones_are_unchanged(self):
        url = scoreboard_url("hockey/mens-college-hockey", None, DAY)
        self.assertEqual(url, "https://site.api.espn.com/apis/site/v2/sports/hockey/mens-college-hockey/scoreboard?dates=20261210&limit=500")
        self.assertEqual(scoreboard_url("basketball/mens-college-basketball", 50, DAY),
                         "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates=20261210&groups=50&limit=500")
        self.assertEqual(scoreboard_url("football/college-football", 80, DAY),
                         "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates=20261210&groups=80&limit=500")

    def test_hockey_uses_the_three_day_window_and_is_requested(self):
        self.assertEqual(window_days("MIH", DAY), {DAY - timedelta(days=1), DAY, DAY + timedelta(days=1)})
        self.assertEqual(window_days("WIH", DAY), window_days("MIH", DAY))
        wanted = requested_days(NOW, {})
        for group in ("MIH", "WIH"):
            self.assertEqual(sum(group in groups for groups in wanted.values()), 3)

    # ---- one game ----
    def test_a_finished_game_follows_the_same_record_shape(self):
        g = from_event(hockey_event(), "MIH", self.idx, self.rows, [])
        self.assertEqual((g["key"], g["sports"], g["state"], g["completed"]), ("mih:401923168", ["MIH"], "post", True))
        self.assertEqual((g["home_team"], g["away_team"], g["home_score"], g["away_score"]), ("Ohio State Buckeyes", "Michigan State Spartans", 4, 5))
        self.assertEqual(g["date_et"], "2026-12-10")
        self.assertEqual(g["scoreboards"], {}, "no unverified NCAA scoreboard address for hockey")

    def test_womens_games_get_their_own_key_family(self):
        g = from_event(hockey_event("401903792"), "WIH", self.idx, self.rows, [])
        self.assertEqual((g["key"], g["sports"]), ("wih:401903792", ["WIH"]))

    def test_scheduled_and_live_games(self):
        pre = from_event(hockey_event(state="pre", name="STATUS_SCHEDULED", completed=False, scores=("0", "0"), links=[]), "MIH", self.idx, self.rows, [])
        self.assertEqual((pre["state"], pre["home_score"], pre["completed"]), ("pre", None, False))
        live = from_event(hockey_event(state="in", name="STATUS_IN_PROGRESS", completed=False, scores=("5", "1"), links=[]), "MIH", self.idx, self.rows, [])
        self.assertEqual((live["state"], live["clock"], live["period"], live["completed"]), ("in", "4:43", 4, False))

    def test_a_highlights_video_is_not_a_game_link(self):
        self.assertEqual(espn_links(hockey_event(), "MIH", "401923168"), {})
        g = from_event(hockey_event(), "MIH", self.idx, self.rows, [])
        self.assertEqual(g["espn_links"], {})

    def test_a_game_page_is_kept_only_for_the_right_hockey_league_and_game(self):
        good = {"rel": ["summary", "desktop", "event"], "href": "https://www.espn.com/mens-college-hockey/game/_/gameId/401923168/x"}
        self.assertEqual(espn_links({"links": [good]}, "MIH", "401923168"), {"game_page": good["href"]})
        for bad in ("https://www.espn.com/womens-college-hockey/game/_/gameId/401923168/x",     # the other league
                    "https://www.espn.com/mens-college-basketball/game/_/gameId/401923168/x",   # another sport
                    "https://www.espn.com/mens-college-hockey/game/_/gameId/999/x",             # another game
                    "http://www.espn.com/mens-college-hockey/game/_/gameId/401923168/x",        # not https
                    "https://evil.example/mens-college-hockey/game/_/gameId/401923168/x"):
            with self.subTest(bad=bad):
                self.assertEqual(espn_links({"links": [dict(good, href=bad)]}, "MIH", "401923168"), {})

    def test_no_schedule_shortcut_is_invented_for_hockey(self):
        key = next(k for k, r in self.rows.items() if r["platform"] in ("sidearm", "sidearm_legacy", "wmt"))
        self.assertIsNotNone(school_link(key, self.rows, "MBB")["schedule_shortcut"])
        for group in ("MIH", "WIH"):
            self.assertIsNone(school_link(key, self.rows, group)["schedule_shortcut"])

    # ---- a hockey problem never stops the other sports ----
    def collect(self, fetch, notes):
        return collect([DAY], self.idx, self.rows, [], fetch, None, notes)

    def test_hockey_games_are_collected_next_to_basketball(self):
        notes = []
        games = self.collect(fetcher({"/mens-college-hockey/": {"events": [hockey_event()]},
                                      "/mens-college-basketball/": {"events": [basketball_event()]}}), notes)
        self.assertEqual(sorted(games), ["mbb:401923326", "mih:401923168"])
        self.assertEqual(notes, [])

    def test_hockey_requests_failing_does_not_stop_basketball(self):
        notes = []
        games = self.collect(fetcher({"/mens-college-basketball/": {"events": [basketball_event()]}}, fail=("/hockey/",)), notes)
        self.assertEqual(list(games), ["mbb:401923326"])
        self.assertEqual(sorted(n["key"] for n in notes), ["MIH", "WIH"])
        self.assertTrue(all(n["kind"] == "sport_unavailable" and "Other sports were not affected" in n["detail"] for n in notes))

    def test_one_hockey_league_failing_leaves_the_other_alone(self):
        notes = []
        games = self.collect(fetcher({"/womens-college-hockey/": {"events": [hockey_event("401903792")]}}, fail=("/mens-college-hockey/",)), notes)
        self.assertEqual(list(games), ["wih:401903792"])
        self.assertEqual([n["key"] for n in notes], ["MIH"])

    def test_odd_hockey_answers_are_set_aside_not_fatal(self):
        for label, payload in (("not a dictionary", b"[1,2]"), ("not json", b"<html>"), ("no events", {"x": 1}),
                               ("events not a list", {"events": "none"}), ("too many events", {"events": [{}] * 500})):
            with self.subTest(label=label):
                notes = []
                games = self.collect(fetcher({"/mens-college-hockey/": payload, "/womens-college-hockey/": payload}), notes)
                self.assertEqual(games, {})
                self.assertEqual(sorted(n["key"] for n in notes), ["MIH", "WIH"])

    def test_a_broken_hockey_record_is_skipped_and_counted_and_good_ones_kept(self):
        broken = {"id": "401900001", "date": "2026-12-10T23:00Z", "competitions": [{"competitors": []}]}
        live_unknown_team = hockey_event("401900002", home=("", ""), away=("", ""), state="in", name="STATUS_IN_PROGRESS", completed=False)
        notes = []
        games = self.collect(fetcher({"/mens-college-hockey/": {"events": [broken, hockey_event(), live_unknown_team]}}), notes)
        self.assertEqual(list(games), ["mih:401923168"])
        self.assertEqual([(n["kind"], n["key"]) for n in notes], [("games_skipped", "MIH")])
        self.assertIn("2 MIH games", notes[0]["detail"])

    def test_the_original_four_sports_still_stop_the_run_on_any_problem(self):
        with self.assertRaises(RuntimeError):
            self.collect(fetcher({}, fail=("/mens-college-basketball/",)), [])
        with self.assertRaises(ValueError):
            self.collect(fetcher({"/mens-college-basketball/": {"events": [{"id": "401900001", "date": "2026-12-10T23:00Z", "competitions": [{"competitors": []}]}]}}), [])
        with self.assertRaises(ValueError):
            self.collect(fetcher({"groups=80": {"events": "none"}}), [])

    # ---- the feed says which sports failed ----
    def feed(self, games, notes):
        return make_feed(games, {}, DAY, DAY, NOW, [], notes)

    def test_the_feed_lists_sports_that_could_not_be_updated(self):
        notes = []
        games = self.collect(fetcher({"/mens-college-basketball/": {"events": [basketball_event()]}}, fail=("/mens-college-hockey/",)), notes)
        out = self.feed(games, notes)
        self.assertEqual(out["unavailable_sports"], ["MIH"])
        self.assertEqual([g["key"] for g in out["current"]], ["mbb:401923326"])

    def test_the_feed_has_an_empty_list_when_nothing_failed(self):
        notes = []
        games = self.collect(fetcher({"/mens-college-hockey/": {"events": [hockey_event()]}}), notes)
        out = self.feed(games, notes)
        self.assertEqual(out["unavailable_sports"], [])
        self.assertEqual([g["key"] for g in out["current"]], ["mih:401923168"])

    def test_a_skipped_game_alone_does_not_mark_the_sport_unavailable(self):
        out = self.feed({}, [{"key": "MIH", "kind": "games_skipped", "detail": "x"}])
        self.assertEqual(out["unavailable_sports"], [])

    def test_hockey_games_already_known_survive_a_failed_update(self):
        notes = []
        games = self.collect(fetcher({"/mens-college-hockey/": {"events": [hockey_event(state="pre", name="STATUS_SCHEDULED", completed=False, scores=("0", "0"), links=[])]}}), notes)
        first = self.feed(games, notes)
        notes2 = []
        games2 = self.collect(fetcher({}, fail=("/hockey/",)), notes2)
        second = make_feed(games2, first, DAY, DAY, NOW + timedelta(minutes=70), [], notes2)
        self.assertEqual([g["key"] for g in second["current"]], ["mih:401923168"], "the last good hockey list is kept")
        self.assertEqual(second["unavailable_sports"], ["MIH", "WIH"])


if __name__ == "__main__":
    unittest.main()
