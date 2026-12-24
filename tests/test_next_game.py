"""DEC-016: the tracker looks for a sport's next game when it has nothing live or scheduled. Offline: no network, ever."""
import json
import unittest
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit
from tracker import directory, find_next_games, window_days, NEXT_LOOKAHEAD, NEXT_ACTIVE_DAYS

TODAY = date(2026, 12, 24)


def event(day, state="pre", status="STATUS_SCHEDULED", completed=False, eid="401900001"):
    comp = {"neutralSite": False, "competitors": [
        {"homeAway": "home", "team": {"id": "252", "displayName": "BYU Cougars", "location": "BYU"}, "score": "0"},
        {"homeAway": "away", "team": {"id": "84", "displayName": "Indiana Hoosiers", "location": "Indiana"}, "score": "0"}]}
    return {"id": eid, "date": day.isoformat() + "T17:00:00Z",
            "status": {"type": {"state": state, "name": status, "completed": completed}}, "competitions": [comp]}


class FakeEspn:
    """Answers scoreboard requests from a table {sport path fragment: {day: [events]}}; counts every request."""
    def __init__(self, table=None, fail=None):
        self.table, self.fail, self.calls = table or {}, fail, []

    def __call__(self, url):
        q = parse_qs(urlsplit(url).query)
        day = date(int(q["dates"][0][:4]), int(q["dates"][0][4:6]), int(q["dates"][0][6:]))
        self.calls.append((urlsplit(url).path, day))
        if self.fail:
            raise OSError("ESPN did not answer")
        for fragment, days in self.table.items():
            if fragment in url:
                return json.dumps({"events": days.get(day, [])}).encode()
        return json.dumps({"events": []}).encode()


def tracked(group, day, completed=True, status="STATUS_FINAL"):
    return {"sports": [group], "date_et": day.isoformat(), "completed": completed, "status": status}


class NextGameTests(unittest.TestCase):
    def setUp(self):
        self.idx, self.rows = directory()

    def run_find(self, fetcher, current=(), archive=(), prior=None, today=TODAY):
        return find_next_games(today, list(current), list(archive), prior, self.idx, self.rows, [], fetcher=fetcher)

    def test_finds_first_day_with_an_unfinished_game_and_stops_there(self):
        spoken = date(2026, 12, 28)
        fetch = FakeEspn({"womens-college-hockey": {spoken: [event(spoken)], spoken + timedelta(days=3): [event(spoken + timedelta(days=3), eid="401900002")]}})
        out = self.run_find(fetch, archive=[tracked("WIH", date(2026, 12, 20))])
        self.assertEqual(out["WIH"]["date"], "2026-12-28")
        self.assertEqual(out["WIH"]["checked_on"], "2026-12-24")
        # Window is Dec 23-25, so the first day looked at is Dec 26, and it stops at Dec 28 (3 requests).
        self.assertEqual([d for _, d in fetch.calls], [date(2026, 12, 26), date(2026, 12, 27), date(2026, 12, 28)])

    def test_sport_with_a_live_or_scheduled_game_is_left_alone(self):
        fetch = FakeEspn()
        out = self.run_find(fetch, current=[tracked("MBB", date(2026, 12, 25), completed=False, status="STATUS_SCHEDULED")],
                            archive=[tracked("MBB", date(2026, 12, 20))])
        self.assertNotIn("MBB", out)
        self.assertFalse(any("mens-college-basketball" in p for p, _ in fetch.calls))

    def test_finished_only_sport_is_looked_up(self):
        fetch = FakeEspn({"mens-college-basketball": {date(2026, 12, 27): [event(date(2026, 12, 27))]}})
        out = self.run_find(fetch, current=[tracked("MBB", date(2026, 12, 23))])
        self.assertEqual(out["MBB"]["date"], "2026-12-27")

    def test_idle_sport_costs_no_requests(self):
        fetch = FakeEspn()
        idle = TODAY - timedelta(days=NEXT_ACTIVE_DAYS + 1)
        out = self.run_find(fetch, archive=[tracked("MIH", idle)])
        self.assertEqual(out, {})
        self.assertEqual(fetch.calls, [])
        out = self.run_find(fetch)
        self.assertEqual((out, fetch.calls), ({}, []))

    def test_one_look_per_day(self):
        prior = {"WIH": {"date": "2026-12-30", "checked_on": "2026-12-24", "looked_through": "2027-01-08"}}
        fetch = FakeEspn()
        out = self.run_find(fetch, archive=[tracked("WIH", date(2026, 12, 20))], prior=prior)
        self.assertEqual(out["WIH"], prior["WIH"])
        self.assertEqual(fetch.calls, [])
        old = {"WIH": dict(prior["WIH"], checked_on="2026-12-23")}
        self.run_find(fetch, archive=[tracked("WIH", date(2026, 12, 20))], prior=old)
        self.assertTrue(fetch.calls)

    def test_nothing_within_the_look_ahead_is_recorded_as_no_date(self):
        fetch = FakeEspn()
        out = self.run_find(fetch, archive=[tracked("WBB", date(2026, 12, 20))])
        self.assertIsNone(out["WBB"]["date"])
        self.assertEqual(len(fetch.calls), NEXT_LOOKAHEAD)
        self.assertEqual(out["WBB"]["looked_through"], (date(2026, 12, 26) + timedelta(days=NEXT_LOOKAHEAD - 1)).isoformat())

    def test_cancelled_postponed_and_finished_games_do_not_count(self):
        d = date(2026, 12, 26)
        fetch = FakeEspn({"womens-college-basketball": {
            d: [event(d, state="post", status="STATUS_POSTPONED", eid="1")],
            d + timedelta(days=1): [event(d + timedelta(days=1), state="post", status="STATUS_CANCELED", eid="2")],
            d + timedelta(days=2): [event(d + timedelta(days=2), state="post", status="STATUS_FINAL", completed=True, eid="3")],
            d + timedelta(days=3): [event(d + timedelta(days=3), eid="4")]}})
        out = self.run_find(fetch, archive=[tracked("WBB", date(2026, 12, 20))])
        self.assertEqual(out["WBB"]["date"], "2026-12-29")

    def test_failures_never_raise_and_keep_the_last_known_answer(self):
        fetch = FakeEspn(fail=True)
        out = self.run_find(fetch, archive=[tracked("MBB", date(2026, 12, 20)), tracked("WIH", date(2026, 12, 20))])
        self.assertEqual(out, {})
        old = {"MBB": {"date": "2026-12-27", "checked_on": "2026-12-23", "looked_through": "2027-01-07"}}
        out = self.run_find(fetch, archive=[tracked("MBB", date(2026, 12, 20))], prior=old)
        self.assertEqual(out, old)

    def test_a_scoreboard_that_looks_incomplete_is_not_trusted(self):
        class Huge(FakeEspn):
            def __call__(self, url):
                super().__call__(url)
                return json.dumps({"events": [event(date(2026, 12, 26), eid=str(i)) for i in range(500)]}).encode()
        out = self.run_find(Huge(), archive=[tracked("MBB", date(2026, 12, 20))])
        self.assertNotIn("MBB", out)

    def test_football_looks_past_its_thursday_to_wednesday_window(self):
        thursday = date(2026, 12, 24)
        self.assertEqual(max(window_days("FBS", thursday)), date(2026, 12, 30))
        fetch = FakeEspn({"college-football": {date(2027, 1, 2): [event(date(2027, 1, 2))]}})
        out = self.run_find(fetch, archive=[tracked("FBS", date(2026, 12, 20))])
        self.assertEqual(out["FBS"]["date"], "2027-01-02")
        self.assertEqual(fetch.calls[0][1], date(2026, 12, 31))

    def test_feed_stays_valid_json(self):
        out = self.run_find(FakeEspn(), archive=[tracked("WBB", date(2026, 12, 20))])
        self.assertEqual(json.loads(json.dumps(out)), out)


if __name__ == "__main__":
    unittest.main()
