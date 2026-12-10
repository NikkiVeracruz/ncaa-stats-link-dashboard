"""ESPN game links and identity-conflict handling (offline; no network).

The identity cases below are real games that stopped the tracker on Nov 24-25
2026. The saved feed held one orientation; ESPN's own data on Dec 10 2026 holds
the other (see each test). Link shapes are copied from ESPN's real scoreboard
responses of Dec 9-12 2026.
"""
import json
import unittest
from copy import deepcopy
from datetime import date, datetime, timezone

from tracker import (IdentityConflict, collect, directory, espn_links, espn_url,
                     from_event, identity_relation, make_feed, merge_game)

NOV24 = date(2026, 11, 24)
NOW = datetime(2026, 11, 24, 16, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 11, 25, 16, 0, tzinfo=timezone.utc)


def team(tid, name):
    return {"id": tid, "displayName": name, "location": name.rsplit(" ", 1)[0]}


def event(eid, home, away, start, state="post", name="STATUS_FINAL", completed=True,
          scores=("0", "0"), neutral=True, links=None):
    ev = {
        "id": eid, "date": start,
        "status": {"type": {"state": state, "name": name, "completed": completed},
                   "displayClock": "0:00", "period": 2},
        "competitions": [{"neutralSite": neutral, "competitors": [
            {"homeAway": "home", "team": team(*home), "score": scores[0]},
            {"homeAway": "away", "team": team(*away), "score": scores[1]}]}],
    }
    if links is not None:
        ev["links"] = links
    return ev


def mbb_links(eid, finished=True):
    base = "https://www.espn.com/mens-college-basketball/"
    out = [{"rel": ["summary", "desktop", "event"], "text": "Gamecast",
            "href": base + "game/_/gameId/%s/some-team-other-team" % eid}]
    if finished:
        out += [
            {"rel": ["boxscore", "desktop", "event"], "text": "Box Score",
             "href": base + "boxscore/_/gameId/" + eid},
            {"rel": ["highlights", "desktop"], "text": "Highlights",
             "href": base + "video?gameId=" + eid},
            {"rel": ["pbp", "desktop", "event"], "text": "Play-by-Play",
             "href": base + "playbyplay/_/gameId/" + eid},
            {"rel": ["recap", "desktop", "event"], "text": "Recap",
             "href": base + "recap?gameId=" + eid},
        ]
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.idx, self.rows = directory()

    def game(self, ev, group="MBB"):
        return from_event(ev, group, self.idx, self.rows, [])

    def feed(self, games, prior=None, today=NOV24, now=NOW, notes=None):
        prior = prior or {}
        return make_feed({g["key"]: g for g in games}, prior, NOV24, today, now, None, notes)


class LinkCapture(Base):
    def test_finished_men_basketball_real_shape(self):
        g = self.game(event("401921886", ("130", "Michigan State Spartans"), ("120", "Maryland Terrapins"),
                            "2026-12-09T00:00Z", scores=("80", "70"), neutral=False,
                            links=mbb_links("401921886")))
        self.assertEqual(g["espn_links"], {
            "game_page": "https://www.espn.com/mens-college-basketball/game/_/gameId/401921886/some-team-other-team",
            "box_score": "https://www.espn.com/mens-college-basketball/boxscore/_/gameId/401921886",
            "play_by_play": "https://www.espn.com/mens-college-basketball/playbyplay/_/gameId/401921886"})

    def test_upcoming_has_game_page_only(self):
        g = self.game(event("401926205", ("2", "Home Team"), ("3", "Away Team"), "2026-12-10T23:00Z",
                            state="pre", name="STATUS_SCHEDULED", completed=False, neutral=False,
                            links=mbb_links("401926205", finished=False)))
        self.assertEqual(list(g["espn_links"]), ["game_page"])

    def test_live_game_uses_query_style_game_page(self):
        links = [
            {"rel": ["live", "desktop", "event"], "href": "https://www.espn.com/mens-college-basketball/game?gameId=401917565"},
            {"rel": ["boxscore", "desktop", "event"], "href": "https://www.espn.com/mens-college-basketball/boxscore/_/gameId/401917565"},
            {"rel": ["highlights", "desktop"], "href": "https://www.espn.com/mens-college-basketball/video?gameId=401917565"},
            {"rel": ["pbp", "desktop", "event"], "href": "https://www.espn.com/mens-college-basketball/playbyplay/_/gameId/401917565"}]
        g = self.game(event("401917565", ("2", "Home Team"), ("3", "Away Team"), "2026-12-10T23:00Z",
                            state="in", name="STATUS_IN_PROGRESS", completed=False, neutral=False, links=links))
        self.assertEqual(set(g["espn_links"]), {"game_page", "box_score", "play_by_play"})
        self.assertEqual(g["espn_links"]["game_page"], "https://www.espn.com/mens-college-basketball/game?gameId=401917565")

    def test_women_and_football_use_their_own_league_path(self):
        wl = [{"rel": ["summary", "desktop", "event"], "href": "https://www.espn.com/womens-college-basketball/game/_/gameId/401919497/army-penn-state"}]
        g = self.game(event("401919497", ("2", "Home Team"), ("3", "Away Team"), "2026-12-10T23:00Z",
                            state="pre", name="STATUS_SCHEDULED", completed=False, links=wl), "WBB")
        self.assertIn("game_page", g["espn_links"])
        fl = [{"rel": ["summary", "desktop", "event"], "href": "https://www.espn.com/college-football/game/_/gameId/401862844/navy-army"}]
        for group in ("FBS", "FCS"):
            f = self.game(event("401862844", ("2426", "Navy Midshipmen"), ("349", "Army Black Knights"), "2026-12-12T20:00Z",
                                state="pre", name="STATUS_SCHEDULED", completed=False, links=fl), group)
            self.assertIn("game_page", f["espn_links"])
        # A men's basketball address on a women's game, or a football address on basketball, is refused.
        self.assertEqual(self.game(event("401919497", ("2", "Home Team"), ("3", "Away Team"), "2026-12-10T23:00Z",
                                         state="pre", name="STATUS_SCHEDULED", completed=False,
                                         links=mbb_links("401919497", False)), "WBB")["espn_links"], {})

    def test_no_links_key_or_bad_links_are_fine(self):
        for links in (None, [], "x", {"a": 1}, [None, 5, "s"], [{"rel": "summary", "href": "x"}],
                      [{"rel": [["summary"]], "href": "https://www.espn.com/x"}], [{"rel": ["summary"]}]):
            g = self.game(event("1", ("2", "Home Team"), ("3", "Away Team"), "2026-11-24T18:30Z", links=links))
            self.assertEqual(g["espn_links"], {}, links)

    def test_only_espn_https_addresses_for_this_exact_game_are_kept(self):
        league, gid = "mens-college-basketball", "401921886"
        ok = "https://www.espn.com/%s/boxscore/_/gameId/%s" % (league, gid)
        self.assertEqual(espn_url(ok, league, "boxscore", gid), ok)
        self.assertEqual(espn_url("https://espn.com/%s/boxscore/_/gameId/%s" % (league, gid), league, "boxscore", gid),
                         "https://espn.com/%s/boxscore/_/gameId/%s" % (league, gid))
        bad = [
            "http://www.espn.com/%s/boxscore/_/gameId/%s" % (league, gid),           # not https
            "https://www.espn.com.evil.com/%s/boxscore/_/gameId/%s" % (league, gid),  # look-alike host
            "https://www.espn.com@evil.com/%s/boxscore/_/gameId/%s" % (league, gid),  # real host is evil.com
            "https://user:pw@www.espn.com/%s/boxscore/_/gameId/%s" % (league, gid),   # credentials
            "https://www.espn.com:8443/%s/boxscore/_/gameId/%s" % (league, gid),      # odd port
            "https://www.espn.com/%s/boxscore/_/gameId/401921887" % league,           # a different game
            "https://www.espn.com/%s/boxscore/_/gameId/%s0" % (league, gid),          # id only starts the same
            "https://www.espn.com/womens-college-basketball/boxscore/_/gameId/" + gid,  # wrong league
            "https://www.espn.com/%s/game/_/gameId/%s" % (league, gid),               # wrong page for a box score
            "https://www.espn.com/%s/boxscore/_/gameId/%s?x=1" % (league, gid),       # extra query
            "https://www.espn.com/%s/boxscore/_/gameId/%s#frag" % (league, gid),      # fragment
            "https://www.espn.com/%s/boxscore/_/gameId/%s/../../x" % (league, gid),   # path tricks
            "https://www.espn.com/%s/boxscore/_/gameId/%s/a b" % (league, gid),       # whitespace in the tail
            "https://www.espn.com/%s/boxscore/_/gameId/%s/a%%5Cb\\c" % (league, gid),  # backslash in the tail
            "https://www.espn.com/%s/boxscore?gameId=%s" % (league, gid),             # query form only allowed for the live page
            "https://www.espn.com/%s/boxscore/_/gameId/%s/a/b" % (league, gid),
            "javascript:alert(1)", "", None, 5, ["x"],
        ]
        for url in bad:
            self.assertIsNone(espn_url(url, league, "boxscore", gid), url)
        # Real case from Dec 9 2026: ESPN's own game-page address has a non-English letter in its name part.
        real = "https://www.espn.com/%s/game/_/gameId/401929006/hawai\u02bbi-hilo-hawaii" % league
        self.assertEqual(espn_url(real, league, "game", "401929006"), real)
        for odd in ("st-john-s-saint-mary-s", "a.b-c", "texas-a-m-corpus-christi"):
            addr = "https://www.espn.com/%s/game/_/gameId/%s/%s" % (league, gid, odd)
            self.assertEqual(espn_url(addr, league, "game", gid), addr, odd)
        live = "https://www.espn.com/%s/game?gameId=%s" % (league, gid)
        self.assertEqual(espn_url(live, league, "game", gid), live)
        self.assertIsNone(espn_url(live + "&x=1", league, "game", gid))
        self.assertIsNone(espn_url("https://www.espn.com/%s/game?gameId=1%s" % (league, gid), league, "game", gid))

    def test_other_link_types_are_ignored(self):
        g = self.game(event("401921886", ("130", "Michigan State Spartans"), ("120", "Maryland Terrapins"),
                            "2026-12-09T00:00Z", links=mbb_links("401921886")))
        self.assertEqual(set(g["espn_links"]), {"game_page", "box_score", "play_by_play"})
        self.assertNotIn("video", json.dumps(g["espn_links"]))
        self.assertNotIn("recap", json.dumps(g["espn_links"]))

    def test_links_survive_in_feed_and_are_kept_if_a_later_update_lacks_them(self):
        first = self.game(event("77", ("2", "Home Team"), ("3", "Away Team"), "2026-11-24T23:00Z", state="pre",
                                name="STATUS_SCHEDULED", completed=False, neutral=False, links=mbb_links("77", False)))
        out = self.feed([first])
        self.assertIn("game_page", out["current"][0]["espn_links"])
        later = self.game(event("77", ("2", "Home Team"), ("3", "Away Team"), "2026-11-24T23:00Z", state="in",
                                name="STATUS_IN_PROGRESS", completed=False, neutral=False, links=[]))
        out2 = self.feed([later], out, now=LATER)
        self.assertIn("game_page", out2["current"][0]["espn_links"])
        self.assertEqual(out2["identity_notes"], [])


class IdentityRelation(unittest.TestCase):
    def test_relations(self):
        a = {"home": "82", "away": "242"}
        self.assertEqual(identity_relation(a, {"home": "82", "away": "242"}), "same")
        self.assertEqual(identity_relation(a, {"home": "242", "away": "82"}), "swapped")
        self.assertEqual(identity_relation(a, {"home": "82", "away": "999"}), "different")
        self.assertEqual(identity_relation(a, {"home": "1", "away": "2"}), "different")
        # A placeholder (TBD) later replaced by the real team is not a conflict.
        self.assertEqual(identity_relation({"home": "82", "away": None}, {"home": "82", "away": "242"}), "same")
        self.assertEqual(identity_relation({"home": "82", "away": None}, {"home": "242", "away": "82"}), "swapped")
        self.assertEqual(identity_relation({"home": None, "away": None}, a), "same")


class RealFailuresNoLongerStopTheRun(Base):
    """The three games that stopped the tracker. Old orientation = saved feed of Nov 24 15:43 UTC;
    new = ESPN's data on Dec 10 2026."""

    def old_new(self, eid, old_home, old_away, new_home, new_away, old_start, new_start, scores):
        old = self.game(event(eid, old_home, old_away, old_start, state="pre", name="STATUS_SCHEDULED",
                              completed=False, scores=("", ""), neutral=True, links=mbb_links(eid, False)))
        new = self.game(event(eid, new_home, new_away, new_start, scores=scores, neutral=True,
                              links=mbb_links(eid)))
        return old, new

    def test_uic_rice_sides_reversed(self):
        old, new = self.old_new("401928859", ("82", "UIC Flames"), ("242", "Rice Owls"),
                                ("242", "Rice Owls"), ("82", "UIC Flames"),
                                "2026-11-24T18:30Z", "2026-11-24T18:30Z", ("68", "67"))
        first = self.feed([old])
        out = self.feed([new], first, now=LATER)          # previously: ValueError "Game identity conflict"
        g = out["current"][0] if out["current"] else out["archive"][0]
        self.assertEqual((g["home_team"], g["home_score"], g["away_team"], g["away_score"]),
                         ("Rice Owls", 68, "UIC Flames", 67))
        self.assertTrue(g["completed"])
        self.assertEqual([n["kind"] for n in out["identity_notes"]], ["sides_swapped"])
        self.assertEqual(out["identity_notes"][0]["key"], "mbb:401928859")
        self.assertEqual(len(out["archive"]), 1)
        self.assertIn("box_score", g["espn_links"])

    def test_arkansas_state_long_beach_reversed_and_start_time_moved(self):
        old, new = self.old_new("401924267", ("2032", "Arkansas State Red Wolves"), ("299", "Long Beach State Beach"),
                                ("299", "Long Beach State Beach"), ("2032", "Arkansas State Red Wolves"),
                                "2026-11-24T20:30Z", "2026-11-24T20:45Z", ("81", "106"))
        out = self.feed([new], self.feed([old]), now=LATER)
        g = (out["current"] or out["archive"])[0]
        self.assertEqual((g["home_team"], g["home_score"]), ("Long Beach State Beach", 81))
        self.assertEqual([n["kind"] for n in out["identity_notes"]], ["sides_swapped"])

    def test_navy_penn_state_berks_team_id_changed(self):
        old, new = self.old_new("401921223", ("2426", "Navy Midshipmen"), ("131640", "Penn State Berks Nittany Lions"),
                                ("2426", "Navy Midshipmen"), ("124686", "Penn State Berks Nittany Lions"),
                                "2026-11-24T21:30Z", "2026-11-24T21:30Z", ("97", "46"))
        old["neutral_site"] = new["neutral_site"] = False
        old["reports"] = [{"kind": "game_center", "url": "https://example.edu/x", "school": "Navy", "side": "home"}]
        out = self.feed([new], self.feed([old]), now=LATER)   # previously: ValueError "Game identity conflict"
        g = (out["current"] or out["archive"])[0]
        self.assertEqual(g["team_ids"], {"home": "2426", "away": "124686"})
        self.assertEqual(g["reports"], [])                    # nothing attached to the old identity is carried over
        self.assertEqual([n["kind"] for n in out["identity_notes"]], ["teams_changed"])
        self.assertIn("new ID but the same name", out["identity_notes"][0]["detail"])
        self.assertIn("Penn State Berks", out["identity_notes"][0]["detail"])

    def test_finished_archived_result_is_never_rewritten(self):
        final = self.game(event("401928859", ("242", "Rice Owls"), ("82", "UIC Flames"), "2026-11-24T18:30Z",
                                scores=("68", "67"), links=mbb_links("401928859")))
        first = self.feed([final])
        self.assertEqual(len(first["archive"]), 1)
        flipped = self.game(event("401928859", ("82", "UIC Flames"), ("242", "Rice Owls"), "2026-11-24T18:30Z",
                                  scores=("67", "68"), links=mbb_links("401928859")))
        out = self.feed([flipped], first, now=LATER)
        kept = out["archive"][0]
        self.assertEqual((kept["home_team"], kept["home_score"], kept["away_score"]), ("Rice Owls", 68, 67))
        self.assertEqual([n["kind"] for n in out["identity_notes"]], ["kept_final_result"])
        different = self.game(event("401928859", ("1", "Somebody Else"), ("2", "Another Team"), "2026-11-24T18:30Z",
                                    scores=("1", "2")))
        out2 = self.feed([different], first, now=LATER)
        self.assertEqual(out2["archive"][0]["home_team"], "Rice Owls")
        self.assertEqual(out2["identity_notes"][0]["kind"], "kept_final_result")

    def test_archived_game_that_moves_to_another_day_is_kept_not_fatal(self):
        final = self.game(event("5", ("242", "Rice Owls"), ("82", "UIC Flames"), "2026-11-24T18:30Z", scores=("68", "67")))
        first = self.feed([final])
        moved = self.game(event("5", ("242", "Rice Owls"), ("82", "UIC Flames"), "2026-11-26T18:30Z", scores=("68", "67")))
        out = self.feed([moved], first, now=LATER)            # previously: ValueError "Archived game date conflict"
        self.assertEqual(out["archive"][0]["date_et"], "2026-11-24")
        self.assertEqual(out["identity_notes"][0]["kind"], "kept_final_result")

    def test_normal_update_has_no_notes(self):
        pre = self.game(event("9", ("2", "Home Team"), ("3", "Away Team"), "2026-11-24T23:00Z", state="pre",
                              name="STATUS_SCHEDULED", completed=False, neutral=False))
        fin = self.game(event("9", ("2", "Home Team"), ("3", "Away Team"), "2026-11-24T23:00Z", scores=("70", "60"), neutral=False))
        out = self.feed([fin], self.feed([pre]), now=LATER)
        self.assertEqual(out["identity_notes"], [])
        self.assertTrue(out["archive"][0]["completed"])

    def test_notes_list_is_bounded(self):
        notes = [{"key": str(i), "kind": "x", "detail": "y"} for i in range(500)]
        self.assertEqual(len(self.feed([], notes=notes)["identity_notes"]), 100)


class SamePollConflicts(Base):
    def fetcher(self, fbs, fcs):
        def fetch(url):
            if "groups=80" in url:
                return json.dumps({"events": fbs}).encode()
            if "groups=81" in url:
                return json.dumps({"events": fcs}).encode()
            return b'{"events":[]}'
        return fetch

    def football(self, home, away, scores=("21", "14"), start="2026-11-24T18:00Z"):
        return event("401874421", home, away, start, scores=scores, neutral=True)

    def run_collect(self, fbs, fcs, notes):
        return collect([NOV24], self.idx, self.rows, [], self.fetcher(fbs, fcs), None, notes)

    def test_same_game_in_two_lists_with_sides_reversed_is_merged(self):
        pv, sc = ("2504", "Prairie View A&M Panthers"), ("2569", "South Carolina State Bulldogs")
        notes = []
        games = self.run_collect([self.football(pv, sc)], [self.football(sc, pv, ("14", "21"))], notes)
        self.assertEqual(list(games), ["football:401874421"])
        self.assertEqual(sorted(games["football:401874421"]["sports"]), ["FBS", "FCS"])
        self.assertEqual(notes, [])

    def test_same_game_id_with_different_teams_is_set_aside_not_fatal(self):
        notes = []
        games = self.run_collect([self.football(("1", "Team One"), ("2", "Team Two"))],
                                 [self.football(("3", "Team Three"), ("4", "Team Four"))], notes)
        self.assertEqual(games, {})
        self.assertEqual([n["kind"] for n in notes], ["set_aside"])
        self.assertEqual(notes[0]["key"], "football:401874421")

    def test_two_final_scores_that_disagree_are_set_aside_not_fatal(self):
        a, b = ("1", "Team One"), ("2", "Team Two")
        notes = []
        games = self.run_collect([self.football(a, b, ("21", "14"))], [self.football(a, b, ("21", "17"))], notes)
        self.assertEqual(games, {})
        self.assertEqual([n["kind"] for n in notes], ["set_aside"])

    def test_merge_game_still_refuses_conflicts(self):
        a = self.game_from(("1", "Team One"), ("2", "Team Two"), ("21", "14"))
        for other in (self.game_from(("1", "Team One"), ("2", "Team Two"), ("21", "15")),
                      self.game_from(("3", "Team Three"), ("4", "Team Four"), ("21", "14"))):
            with self.assertRaises(IdentityConflict):
                merge_game(a, other)
        with self.assertRaises(ValueError):   # IdentityConflict is a ValueError, as before
            merge_game(a, self.game_from(("1", "Team One"), ("2", "Team Two"), ("21", "15")))

    def game_from(self, home, away, scores):
        return from_event(self.football(home, away, scores), "FBS", self.idx, self.rows, [])


if __name__ == "__main__":
    unittest.main()
