"""DEC-015: playoff games get a short label from ESPN's own game note. Real wording seen on ESPN's scoreboard on 2026-12-19."""
import unittest
from datetime import date, datetime, timezone
from tracker import directory, from_event, make_feed, playoff_label


def note(headline):
    return [{"type": "event", "headline": headline}]


def event(notes=None, state="pre", status="STATUS_SCHEDULED"):
    comp = {"neutralSite": False, "competitors": [
        {"homeAway": "home", "team": {"id": "252", "displayName": "BYU Cougars", "location": "BYU"}, "score": "0"},
        {"homeAway": "away", "team": {"id": "84", "displayName": "Indiana Hoosiers", "location": "Indiana"}, "score": "0"}]}
    if notes is not None:
        comp["notes"] = notes
    return {"id": "401874295", "date": "2026-12-19T01:00:00Z",
            "status": {"type": {"state": state, "name": status, "completed": False}}, "competitions": [comp]}


class PlayoffLabelTests(unittest.TestCase):
    def test_every_round_ESPN_has_published(self):
        cases = {
            "College Football Playoff First Round Game": "College Football Playoff \u00b7 First Round",
            "College Football Playoff Quarterfinal at the Vrbo Fiesta Bowl": "College Football Playoff \u00b7 Quarterfinal \u00b7 Vrbo Fiesta Bowl",
            "College Football Playoff Quarterfinal at the Goodyear Cotton Bowl Classic": "College Football Playoff \u00b7 Quarterfinal \u00b7 Goodyear Cotton Bowl Classic",
            "College Football Playoff Quarterfinal at the Chick-fil-A Peach Bowl": "College Football Playoff \u00b7 Quarterfinal \u00b7 Chick-fil-A Peach Bowl",
            "College Football Playoff Quarterfinal at the Rose Bowl Presented by Prudential": "College Football Playoff \u00b7 Quarterfinal \u00b7 Rose Bowl",
            "College Football Playoff Semifinal at the Capital One Orange Bowl": "College Football Playoff \u00b7 Semifinal \u00b7 Capital One Orange Bowl",
            "College Football Playoff Semifinal at the Allstate Sugar Bowl": "College Football Playoff \u00b7 Semifinal \u00b7 Allstate Sugar Bowl",
            "College Football Playoff National Championship Presented by AT&T": "College Football Playoff \u00b7 National Championship",
            "FCS Championship - Quarterfinals": "FCS Playoff \u00b7 Quarterfinals",
            "FCS Championship - Semifinals": "FCS Playoff \u00b7 Semifinals",
            "FCS Championship": "FCS Playoff \u00b7 Championship",
        }
        for headline, label in cases.items():
            self.assertEqual(playoff_label(note(headline)), label, headline)

    def test_ordinary_bowls_and_odd_wording_get_no_label(self):
        for headline in ["Union Home Mortgage Gasparilla Bowl", "CURE Auto Insurance Boca Raton Bowl", "Cricket Celebration Bowl",
                         "Kinder's Texas Bowl", "College Football Playoff Rematch", "College Football Playoff First Round Game <b>x</b>",
                         "College Football Playoff First Round Game at the " + "x" * 80, "FCS Championship - Final Four",
                         "NCAA Tournament First Round", "", "   "]:
            self.assertIsNone(playoff_label(note(headline)), headline)

    def test_bad_input_never_raises(self):
        for bad in [None, "text", 5, {}, [None], [5], ["College Football Playoff First Round Game"], [{"headline": None}],
                    [{"headline": 7}], [{"type": "event"}], [{"headline": "x" * 5000}]]:
            self.assertIsNone(playoff_label(bad), repr(bad))

    def test_first_matching_note_wins_and_others_are_skipped(self):
        notes = [{"headline": "Some other note"}, {"headline": "College Football Playoff First Round Game"}]
        self.assertEqual(playoff_label(notes), "College Football Playoff \u00b7 First Round")


class GameRecordTests(unittest.TestCase):
    def setUp(self):
        self.idx, self.rows = directory()

    def game(self, e, group="FBS"):
        return from_event(e, group, self.idx, self.rows, [])

    def test_playoff_game_carries_the_label(self):
        g = self.game(event(note("College Football Playoff First Round Game")))
        self.assertEqual(g["playoff"], "College Football Playoff \u00b7 First Round")
        self.assertEqual(g["state"], "pre")

    def test_fcs_playoff_game_carries_the_label(self):
        g = self.game(event(note("FCS Championship - Semifinals")), group="FCS")
        self.assertEqual(g["playoff"], "FCS Playoff \u00b7 Semifinals")

    def test_game_with_tbd_team_still_labelled(self):
        e = event(note("College Football Playoff Semifinal at the Allstate Sugar Bowl"))
        for side in e["competitions"][0]["competitors"]:
            side["team"] = {"displayName": "TBD"}
        g = self.game(e)
        self.assertEqual(g["playoff"], "College Football Playoff \u00b7 Semifinal \u00b7 Allstate Sugar Bowl")

    def test_ordinary_games_have_no_playoff_field(self):
        self.assertNotIn("playoff", self.game(event()))
        self.assertNotIn("playoff", self.game(event(note("Union Home Mortgage Gasparilla Bowl"))))

    def test_other_sports_never_get_the_label(self):
        # A basketball game whose note happened to contain the same words is left alone: football only.
        e = event(note("College Football Playoff First Round Game"))
        e["competitions"][0]["competitors"][0]["team"]["id"] = "2"
        self.assertNotIn("playoff", from_event(e, "MBB", self.idx, self.rows, []))


class FeedTests(unittest.TestCase):
    """The label reaches the saved list for games already being tracked, and stays on a finished game."""

    def setUp(self):
        self.idx, self.rows = directory()
        self.day = date(2026, 12, 18)
        self.now = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)

    def game(self, notes, state="pre", status="STATUS_SCHEDULED", completed=False):
        e = event(notes, state=state, status=status)
        e["date"] = "2026-12-19T01:00:00Z"
        e["status"]["type"]["completed"] = completed
        if completed:
            for side, score in zip(e["competitions"][0]["competitors"], ("21", "35")):
                side["score"] = score
        return from_event(e, "FBS", self.idx, self.rows, [])

    def test_label_added_to_a_game_the_list_already_holds(self):
        before = self.game(None)                               # recorded earlier, before this feature
        prior = make_feed({before["key"]: before}, {}, date(2026, 11, 23), self.day, self.now)
        after = self.game(note("College Football Playoff First Round Game"))
        feed = make_feed({after["key"]: after}, prior, date(2026, 11, 23), self.day, self.now)
        self.assertEqual([g.get("playoff") for g in feed["current"]], ["College Football Playoff \u00b7 First Round"])

    def test_finished_playoff_game_keeps_the_label_in_the_archive(self):
        final = self.game(note("College Football Playoff First Round Game"), state="post", status="STATUS_FINAL", completed=True)
        feed = make_feed({final["key"]: final}, {}, date(2026, 11, 23), self.day, self.now)
        self.assertEqual([g.get("playoff") for g in feed["archive"]], ["College Football Playoff \u00b7 First Round"])

    def test_label_dropped_if_ESPN_stops_sending_it_for_an_unfinished_game(self):
        # The list follows ESPN for unfinished games, as it does for teams and times. No stale label is kept.
        first = self.game(note("College Football Playoff First Round Game"))
        prior = make_feed({first["key"]: first}, {}, date(2026, 11, 23), self.day, self.now)
        later = self.game(None)
        feed = make_feed({later["key"]: later}, prior, date(2026, 11, 23), self.day, self.now)
        self.assertNotIn("playoff", feed["current"][0])


if __name__ == "__main__":
    unittest.main()
