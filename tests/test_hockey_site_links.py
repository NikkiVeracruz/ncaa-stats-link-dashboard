"""Box score links for finished hockey games from College Hockey, Inc. (DEC-011). Offline: no network.

The row markup below is copied from the site's real women's weekly schedule page (read-only trial, Dec 2026).
"""
import json
import unittest
from datetime import date, datetime, timedelta, timezone

import hockey_site_links as H
from test_hockey import hockey_event
from tracker import directory, from_event, make_feed

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=timezone.utc)
ROBOTS = "User-agent: *\nDisallow: /wp/wp-admin/\nAllow: /wp/wp-admin/admin-ajax.php\n"


def row(away, a, home, h, path, sep="at", extra=""):
    return ('<tr valign="top"> \t<td nowrap="nowrap">%s&nbsp;</td> \t<td class="center">%s</td> \t<td>%s</td> '
            '\t<td nowrap="nowrap" class="left">%s&nbsp;</td> \t<td class="center">%s</td> \t<td>&nbsp;&nbsp;%s</td> '
            '\t<td nowrap="nowrap" class="left tvlist"></td>  \t\t<td><a href="%s">Box</a></td> '
            '\t<td class="nochi"><a href="/women/gameday/20261209.php">Gameday</a></td></tr>') % (away, a, sep, home, h, extra, path)


def page(*rows, head=""):
    return "<html><body><table>" + head + "".join(rows) + "</table></body></html>"


WOMEN = page(
    '<tr><td colspan="9">Wednesday, December 9, 2026</td></tr>',
    row("Brown", 3, "Boston University", 2, "/box/final/20261209/brn/bu_/w"),
    row("Penn State", 5, "Princeton", 3, "/box/final/20261209/psu/prn/w"),
    '<tr valign="top"><td>Minnesota State</td><td>&nbsp;</td><td>at</td><td>Minnesota</td><td></td><td></td>'
    '<td><a href="/watch/index.php">Watch</a></td></tr>')


def finished(home, away, scores, start, eid="1", league="womens", home_loc=None, away_loc=None):
    """A finished hockey game as the tracker records it. scores = (home score, away score).
    ESPN's 'location' is the school's own name ('Minnesota State'); the test helper only guesses it unless given."""
    idx, rows = directory()
    sport = "WIH" if league == "womens" else "MIH"
    ev = hockey_event(eid, home=("11", home), away=("12", away), start=start, scores=scores)
    for side, loc in (("home", home_loc), ("away", away_loc)):
        if loc:
            next(c for c in ev["competitions"][0]["competitors"] if c["homeAway"] == side)["team"]["location"] = loc
    return from_event(ev, sport, idx, rows, [])


class FakeSite:
    """Stands in for the site: a dict of address -> (status, text). Records every request."""
    def __init__(self, answers):
        self.answers, self.asked, self.sleeps = answers, [], []
    def fetch(self, url):
        self.asked.append(url)
        return self.answers.get(url, (404, ""))
    def sleep(self, seconds):
        self.sleeps.append(seconds)


def site(robots=(200, ROBOTS), women=(200, WOMEN), men=(200, page())):
    return FakeSite({H.SITE + "/robots.txt": robots, H.SITE + "/women/compnat27.php": women, H.SITE + "/men/compnat27.php": men})


class ParseTests(unittest.TestCase):
    def test_the_real_row_shape_is_read(self):
        rows, skipped = H.parse_rows(WOMEN, "w")
        self.assertEqual(skipped, 0)
        self.assertEqual(rows[0], {"date": "2026-12-09", "path": "/box/final/20261209/brn/bu_/w", "away": "Brown", "home": "Boston University",
                                   "away_score": 3, "home_score": 2, "neutral": False})
        self.assertEqual([r["away"] for r in rows], ["Brown", "Penn State"])

    def test_rows_without_a_box_link_are_ignored(self):
        rows, skipped = H.parse_rows(page('<tr><td>Brown</td><td>3</td><td>at</td><td>Boston University</td><td>2</td><td><a href="/watch/index.php">Watch</a></td></tr>'), "w")
        self.assertEqual((rows, skipped), ([], 0))

    def test_a_neutral_site_row_and_overtime_marker(self):
        rows, _ = H.parse_rows(page(row("St. Thomas", 5, "Minnesota", 6, "/box/final/20261204/stt/min/m", sep="vs.", extra=" ot")), "m")
        self.assertEqual((rows[0]["neutral"], rows[0]["away_score"], rows[0]["home_score"]), (True, 5, 6))

    def test_a_row_that_does_not_look_like_a_finished_game_is_skipped_not_guessed(self):
        bad = [row("Brown", "x", "Boston University", 2, "/box/final/20261209/brn/bu_/w"),
               row("Brown", 3, "Boston University", "", "/box/final/20261209/brn/bu_/w"),
               row("Brown", 3, "Boston University", 2, "/box/final/20261209/brn/bu_/w", sep="beat")]
        rows, skipped = H.parse_rows(page(*bad), "w")
        self.assertEqual((rows, skipped), ([], 3))

    def test_unclosed_rows_and_cells_are_tolerated(self):
        html = ('<table><tr><td>Brown<td>3<td>at<td>Boston University<td>2<td><a href="/box/final/20261209/brn/bu_/w">Box</a>'
                '<tr><td>Penn State<td>5<td>at<td>Princeton<td>3<td><a href="/box/final/20261209/psu/prn/w">Box</a></table>')
        rows, skipped = H.parse_rows(html, "w")
        self.assertEqual([(r["away"], r["home"]) for r in rows], [("Brown", "Boston University"), ("Penn State", "Princeton")])

    def test_only_this_sites_own_box_addresses_of_the_right_side_are_accepted(self):
        good = "/box/final/20261209/brn/bu_/w"
        self.assertEqual(H.box_path(good, "w"), ("2026-12-09", good))
        self.assertEqual(H.box_path("https://www.collegehockeyinc.com" + good, "w"), ("2026-12-09", good))
        self.assertEqual(H.box_path("https://collegehockeyinc.com" + good, "w"), ("2026-12-09", good))
        for bad in ("/box/final/20261209/brn/bu_/m",                       # the other league
                    "/box/final/20261339/brn/bu_/w",                       # not a date
                    "/box/final/20261209/BRN/bu_/w",                       # not the site's shape
                    "/box/final/20261209/brn/bu_/w/extra",
                    "/box/final/20261209/brn/bu_/w?x=1", "/box/final/20261209/brn/bu_/w#f",
                    "/box/live/20261209/brn/bu_/w", "/../box/final/20261209/brn/bu_/w",
                    "http://www.collegehockeyinc.com" + good,               # not https
                    "https://evil.example" + good, "https://www.collegehockeyinc.com.evil.example" + good,
                    "https://user@www.collegehockeyinc.com" + good, "//evil.example" + good,
                    "javascript:alert(1)", None, 5):
            with self.subTest(bad=bad):
                self.assertIsNone(H.box_path(bad, "w"))


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.rows, _ = H.parse_rows(WOMEN, "w")

    def game(self, **kw):
        args = dict(home="Boston University Terriers", away="Brown Bears", scores=("2", "3"), start="2026-12-09T23:00Z")
        args.update(kw)
        return finished(**args)

    def test_date_scores_and_both_names_agree(self):
        self.assertEqual(H.link_for(self.game(), self.rows), ("linked", "https://www.collegehockeyinc.com/box/final/20261209/brn/bu_/w"))

    def test_any_disagreement_means_no_link(self):
        for label, g in (("score", self.game(scores=("2", "4"))), ("scores reversed", self.game(scores=("3", "2"))),
                         ("date", self.game(start="2026-12-10T23:00Z")), ("home team", self.game(home="Harvard Crimson")),
                         ("away team", self.game(away="Yale Bulldogs"))):
            with self.subTest(label):
                self.assertEqual(H.link_for(g, self.rows), ("none", None))

    def test_a_longer_school_name_is_not_the_same_school(self):
        rows, _ = H.parse_rows(page(row("Minnesota", 1, "Wisconsin", 2, "/box/final/20261209/min/wis/w")), "w")
        g = self.game(home="Wisconsin Badgers", home_loc="Wisconsin", away="Minnesota State Mavericks", away_loc="Minnesota State", scores=("2", "1"))
        self.assertEqual(H.link_for(g, rows), ("none", None))
        g = self.game(home="Wisconsin Badgers", home_loc="Wisconsin", away="Minnesota Golden Gophers", away_loc="Minnesota", scores=("2", "1"))
        self.assertEqual(H.link_for(g, rows)[0], "linked")

    def test_a_neutral_site_game_may_be_listed_with_the_sides_the_other_way_round(self):
        rows, _ = H.parse_rows(page(row("Boston University", 2, "Brown", 3, "/box/final/20261209/bu_/brn/w", sep="vs.")), "w")
        self.assertEqual(H.link_for(self.game(), rows)[0], "linked")
        plain, _ = H.parse_rows(page(row("Boston University", 2, "Brown", 3, "/box/final/20261209/bu_/brn/w", sep="at")), "w")
        self.assertEqual(H.link_for(self.game(), plain), ("none", None), "an 'at' row is not turned around")

    def test_two_different_boxes_that_fit_means_no_link(self):
        rows, _ = H.parse_rows(page(row("Brown", 3, "Boston University", 2, "/box/final/20261209/brn/bu_/w"),
                                    row("Brown", 3, "Boston University", 2, "/box/final/20261209/bro/bu_/w")), "w")
        self.assertEqual(H.link_for(self.game(), rows), ("ambiguous", None))

    def test_the_same_box_listed_twice_is_one_candidate(self):
        rows, _ = H.parse_rows(page(row("Brown", 3, "Boston University", 2, "/box/final/20261209/brn/bu_/w"),
                                    row("Brown", 3, "Boston University", 2, "/box/final/20261209/brn/bu_/w")), "w")
        self.assertEqual(H.link_for(self.game(), rows)[0], "linked")

    def test_a_reviewed_alias_lets_a_differently_written_name_match(self):
        rows, _ = H.parse_rows(page(row("Brown", 3, "Boston Univ.", 2, "/box/final/20261209/brn/bu_/w")), "w")
        self.assertEqual(H.link_for(self.game(), rows), ("none", None))
        old = dict(H.ALIASES)
        try:
            H.ALIASES["bostonuniv"] = ("bostonuniversity",)
            self.assertEqual(H.link_for(self.game(), rows)[0], "linked")
        finally:
            H.ALIASES.clear(); H.ALIASES.update(old)

    def test_the_reviewed_aliases_match_the_real_pairs_seen_in_the_trial(self):
        # (site name, ESPN displayName, ESPN location) taken from real games of Dec 1-5 2026
        for site_name, espn_name, espn_loc in (
                ("Union", "Union (NY) Garnet Chargers", "Union (NY)"), ("Saint Anselm", "St. Anselm Hawks", "St. Anselm"),
                ("Long Island", "Long Island University Long Island University", "Long Island University"),
                ("Augustana", "Augustana (SD) Vikings", "Augustana (SD)"), ("Lake Superior", "Lake Superior State Lakers", "Lake Superior State"),
                ("Miami", "Miami (OH) RedHawks", "Miami (OH)"), ("RPI", "Rensselaer Engineers", "Rensselaer"),
                ("St. Thomas", "St. Thomas-Minnesota Tommies", "St. Thomas-Minnesota"), ("Post", "Post University Eagles", "Post University"),
                ("Assumption", "Assumption College Greyhounds", "Assumption College")):
            with self.subTest(site_name):
                rows, _ = H.parse_rows(page(row("Brown", 3, site_name, 2, "/box/final/20261209/brn/xyz/w")), "w")
                g = self.game(home=espn_name, home_loc=espn_loc)
                self.assertEqual(H.link_for(g, rows)[0], "linked")

    def test_every_alias_is_written_in_the_normalised_form_and_never_aliases_a_name_to_itself(self):
        for key, targets in H.ALIASES.items():
            self.assertRegex(key, r"^[a-z0-9]+$")
            self.assertIsInstance(targets, tuple)
            for target in targets:
                self.assertRegex(target, r"^[a-z0-9]+$")
                self.assertNotEqual(key, target)

    def test_a_shootout_game_whose_scores_differ_between_the_sources_gets_no_link(self):
        # the site lists a tie (3-3); ESPN lists the shootout winner ahead (real case, Harvard at RPI, Dec 4 2026)
        rows, _ = H.parse_rows(page(row("Harvard", 3, "RPI", 3, "/box/final/20261204/har/ren/m")), "m")
        g = finished("Rensselaer Engineers", "Harvard Crimson", ("5", "6"), "2026-12-04T23:00Z", league="mens", home_loc="Rensselaer", away_loc="Harvard")
        self.assertEqual(H.link_for(g, rows), ("none", None))

    def test_a_rank_in_front_of_a_name_is_ignored(self):
        rows, _ = H.parse_rows(page(row("#7 Brown", 3, "(12) Boston University", 2, "/box/final/20261209/brn/bu_/w")), "w")
        self.assertEqual(H.link_for(self.game(), rows)[0], "linked")


class ReadTests(unittest.TestCase):
    def test_robots_first_then_only_the_pages_needed_with_pauses(self):
        s = site()
        out = H.read_site({"w"}, date(2026, 12, 10), fetch=s.fetch, sleep=s.sleep)
        self.assertEqual(s.asked, [H.SITE + "/robots.txt", H.SITE + "/women/compnat27.php"])
        self.assertEqual((out["requests"], out["problem"], len(out["rows"]["w"])), (2, None, 2))
        self.assertEqual(s.sleeps, [H.PAUSE_SECONDS])

    def test_both_sides_cost_three_requests_at_most(self):
        s = site()
        out = H.read_site({"m", "w"}, date(2026, 12, 10), fetch=s.fetch, sleep=s.sleep)
        self.assertEqual(out["requests"], 3)

    def test_the_season_in_the_page_name_follows_the_date(self):
        self.assertTrue(H.week_pages(date(2026, 12, 10))["m"].endswith("/men/compnat27.php"))
        self.assertTrue(H.week_pages(date(2027, 2, 1))["w"].endswith("/women/compnat27.php"))
        self.assertTrue(H.week_pages(date(2027, 10, 1))["m"].endswith("/men/compnat28.php"))

    def test_robots_rules_that_disallow_stop_everything(self):
        s = site(robots=(200, "User-agent: *\nDisallow: /women/\n"))
        out = H.read_site({"w"}, date(2026, 12, 10), fetch=s.fetch, sleep=s.sleep)
        self.assertEqual(s.asked, [H.SITE + "/robots.txt"])
        self.assertTrue(out["blocked"] and out["problem"])

    def test_no_robots_file_means_nothing_is_disallowed_but_a_server_error_means_do_not_read(self):
        s = site(robots=(404, ""))
        self.assertIsNone(H.read_site({"w"}, date(2026, 12, 10), fetch=s.fetch, sleep=s.sleep)["problem"])
        s = site(robots=(503, ""))
        out = H.read_site({"w"}, date(2026, 12, 10), fetch=s.fetch, sleep=s.sleep)
        self.assertEqual((s.asked, bool(out["problem"]), out["blocked"]), ([H.SITE + "/robots.txt"], True, False))

    def test_a_refusal_or_rate_limit_stops_reading_and_marks_the_site_blocked(self):
        for code in (403, 429):
            s = site(men=(code, ""))
            out = H.read_site({"m", "w"}, date(2026, 12, 10), fetch=s.fetch, sleep=s.sleep)
            self.assertTrue(out["blocked"], code)
            self.assertNotIn(H.SITE + "/women/compnat27.php", s.asked, "nothing more is asked after a refusal")

    def test_the_request_names_this_project_honestly(self):
        self.assertIn("NcaaStatsLinkDashboard", H.USER_AGENT)
        self.assertNotIn("Mozilla", H.USER_AGENT)
        with self.assertRaises(ValueError):
            H.fetch_page("https://www.espn.com/")
        with self.assertRaises(ValueError):
            H.fetch_page("http://www.collegehockeyinc.com/men/compnat27.php")


class AttachTests(unittest.TestCase):
    def games(self):
        g = finished("Boston University Terriers", "Brown Bears", ("2", "3"), "2026-12-09T23:00Z", eid="501")
        pre = from_event(hockey_event("502", state="pre", name="STATUS_SCHEDULED", completed=False, scores=("0", "0"), links=[]), "MIH", *directory(), [])
        return {g["key"]: g, pre["key"]: pre}

    def test_a_finished_game_gets_its_link_and_the_report_counts_it(self):
        s, notes, games = site(), [], self.games()
        report = H.attach(games, {}, NOW, notes, fetch=s.fetch, sleep=s.sleep)
        self.assertEqual(games["wih:501"]["site_box_score"], "https://www.collegehockeyinc.com/box/final/20261209/brn/bu_/w")
        self.assertNotIn("site_box_score", games["mih:502"], "an upcoming game gets nothing")
        self.assertEqual((report["wanted"], report["linked"], report["requests"], notes), (1, 1, 2, []))

    def test_nothing_is_requested_when_no_finished_hockey_game_needs_a_link(self):
        s, notes = site(), []
        games = {k: g for k, g in self.games().items() if k == "mih:502"}
        self.assertEqual(H.attach(games, {}, NOW, notes, fetch=s.fetch, sleep=s.sleep)["requests"], 0)
        self.assertEqual(s.asked, [])
        games = self.games()
        prior = {"current": [dict(games["wih:501"], site_box_score="x")]}
        self.assertEqual(H.attach(games, prior, NOW, notes, fetch=s.fetch, sleep=s.sleep)["requests"], 0)
        self.assertEqual(s.asked, [])

    def test_a_basketball_game_is_never_touched(self):
        idx, rows = directory()
        ev = hockey_event("503", home=("1", "Duke Blue Devils"), away=("2", "Kansas Jayhawks"), scores=("70", "60"))
        g = from_event(ev, "MBB", idx, rows, [])
        s = site()
        report = H.attach({g["key"]: g}, {}, NOW, [], fetch=s.fetch, sleep=s.sleep)
        self.assertEqual((report["wanted"], s.asked), (0, []))

    def test_a_problem_with_the_site_is_noted_and_never_raised(self):
        for label, s in (("robots", site(robots=(200, "User-agent: *\nDisallow: /\n"))), ("refused", site(women=(403, ""))),
                         ("page gone", site(women=(404, "")))):
            with self.subTest(label):
                notes, games = [], self.games()
                report = H.attach(games, {}, NOW, notes, fetch=s.fetch, sleep=s.sleep)
                self.assertNotIn("site_box_score", games["wih:501"])
                self.assertEqual([n["kind"] for n in notes], ["site_links_unavailable"])
                self.assertEqual(bool(report["paused_until"]), label != "page gone")

        def boom(url):
            raise OSError("network down")
        notes = []
        H.attach(self.games(), {}, NOW, notes, fetch=boom, sleep=lambda s: None)
        self.assertEqual([n["kind"] for n in notes], ["site_links_unavailable"])

    def test_a_paused_site_is_left_alone_until_the_pause_ends(self):
        s, games = site(), self.games()
        prior = {"hockey_site": {"paused_until": (NOW + timedelta(hours=5)).isoformat()}}
        report = H.attach(games, prior, NOW, [], fetch=s.fetch, sleep=s.sleep)
        self.assertEqual((s.asked, report["paused_until"]), ([], prior["hockey_site"]["paused_until"]))
        prior = {"hockey_site": {"paused_until": (NOW - timedelta(hours=1)).isoformat()}}
        self.assertEqual(H.attach(games, prior, NOW, [], fetch=s.fetch, sleep=s.sleep)["linked"], 1)

    def test_an_ambiguous_game_is_noted_and_left_unlinked(self):
        dup = page(row("Brown", 3, "Boston University", 2, "/box/final/20261209/brn/bu_/w"), row("Brown", 3, "Boston University", 2, "/box/final/20261209/bro/bu_/w"))
        notes, games = [], self.games()
        report = H.attach(games, {}, NOW, notes, fetch=site(women=(200, dup)).fetch, sleep=lambda s: None)
        self.assertEqual((report["ambiguous"], [n["kind"] for n in notes]), (1, ["site_link_ambiguous"]))
        self.assertNotIn("site_box_score", games["wih:501"])

    def test_the_link_stays_with_the_game_after_the_site_page_moves_on(self):
        games = self.games()
        H.attach(games, {}, NOW, [], fetch=site().fetch, sleep=lambda s: None)
        today = date(2026, 12, 10)
        first = make_feed(games, {}, today, today, NOW, [], [])
        self.assertTrue(any(g.get("site_box_score") for g in first["current"]))
        later = NOW + timedelta(hours=1)
        again = {k: dict(g) for k, g in self.games().items()}        # ESPN's next poll: no link on the fresh record
        for g in again.values():
            g.pop("site_box_score", None)
        second = make_feed(again, json.loads(json.dumps(first)), today, today, later, [], [])
        kept = [g for g in second["current"] if g["key"] == "wih:501"][0]
        self.assertEqual(kept["site_box_score"], "https://www.collegehockeyinc.com/box/final/20261209/brn/bu_/w")


if __name__ == "__main__":
    unittest.main()
