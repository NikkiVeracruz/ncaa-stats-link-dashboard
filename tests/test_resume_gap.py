"""After a pause, games left unfinished from before it are dropped, not chased (no catch-up, no backfill)."""
import unittest
from datetime import date, datetime, timedelta, timezone

from tracker import RECONCILE_DAYS, directory, from_event, make_feed, requested_days

CUTOFF = date(2026, 11, 23)


def event(eid, start, state="pre", name="STATUS_SCHEDULED", completed=False, scores=("0", "0")):
    return {"id": eid, "date": start,
            "status": {"type": {"state": state, "name": name, "completed": completed}},
            "competitions": [{"neutralSite": False, "competitors": [
                {"homeAway": "home", "team": {"id": "1", "displayName": "Home Team", "location": "Home"}, "score": scores[0]},
                {"homeAway": "away", "team": {"id": "2", "displayName": "Away Team", "location": "Away"}, "score": scores[1]}]}]}


class ResumeAfterPause(unittest.TestCase):
    def setUp(self):
        self.idx, self.rows = directory()

    def game(self, eid, start, **kw):
        return from_event(event(eid, start, **kw), "MBB", self.idx, self.rows, [])

    def prior(self, games, today, now):
        return make_feed({g["key"]: g for g in games}, {}, CUTOFF, today, now)

    def test_unfinished_games_from_before_the_pause_are_not_requested_or_shown(self):
        old_day = date(2026, 11, 24)
        before = datetime(2026, 11, 24, 16, tzinfo=timezone.utc)
        unfinished = self.game("1", "2026-11-24T23:00Z")
        final = self.game("2", "2026-11-24T18:00Z", state="post", name="STATUS_FINAL", completed=True, scores=("70", "60"))
        prior = self.prior([unfinished, final], old_day, before)
        self.assertEqual({g["key"] for g in prior["current"]}, {"mbb:1", "mbb:2"})

        resume = datetime(2026, 12, 10, 17, tzinfo=timezone.utc)
        asked = requested_days(resume, prior)
        self.assertNotIn(old_day, asked)                       # nothing from the pause period is fetched
        self.assertTrue(all(d >= date(2026, 12, 9) for d in asked))

        out = make_feed({}, prior, CUTOFF, date(2026, 12, 10), resume)
        self.assertEqual(out["current"], [])                   # the stale unfinished game is gone
        self.assertEqual([g["key"] for g in out["archive"]], ["mbb:2"])   # the finished game is kept
        self.assertEqual(out["archive"][0]["home_score"], 70)
        self.assertEqual(out["archive_start"], "2026-11-23")
        self.assertEqual([(n["kind"], n["key"]) for n in out["identity_notes"]], [("aged_out", "*")])
        self.assertIn("no catch-up", out["identity_notes"][0]["detail"])

    def test_recent_unfinished_games_are_still_reconciled(self):
        # Normal operation is unchanged: a game from two days ago that never finished is still chased.
        two_days_ago = date(2026, 12, 8)
        prior = self.prior([self.game("1", "2026-12-08T23:00Z")], two_days_ago, datetime(2026, 12, 8, 16, tzinfo=timezone.utc))
        now = datetime(2026, 12, 10, 17, tzinfo=timezone.utc)
        self.assertIn(two_days_ago, requested_days(now, prior))
        out = make_feed({}, prior, CUTOFF, date(2026, 12, 10), now)
        self.assertEqual([g["key"] for g in out["current"]], ["mbb:1"])
        self.assertEqual(out["identity_notes"], [])

    def test_the_cutoff_is_exactly_the_stated_number_of_days(self):
        today = date(2026, 12, 10)
        now = datetime(2026, 12, 10, 17, tzinfo=timezone.utc)
        keep = today - timedelta(days=RECONCILE_DAYS)
        drop = today - timedelta(days=RECONCILE_DAYS + 1)
        games = [self.game("1", keep.isoformat() + "T23:00Z"), self.game("2", drop.isoformat() + "T23:00Z")]
        prior = self.prior(games, keep, datetime.combine(keep, datetime.min.time(), timezone.utc))
        asked = requested_days(now, prior)
        self.assertIn(keep, asked)
        self.assertNotIn(drop, asked)
        out = make_feed({}, prior, CUTOFF, today, now)
        self.assertEqual([g["key"] for g in out["current"]], ["mbb:1"])
        self.assertEqual(len(out["identity_notes"]), 1)


if __name__ == "__main__":
    unittest.main()
