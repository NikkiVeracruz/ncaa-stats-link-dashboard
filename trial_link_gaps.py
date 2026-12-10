#!/usr/bin/env python3
"""Read-only (temporary branch only): for today's real window, which ESPN events do NOT get a game page,
box score or play-by-play from the new link code, and what did ESPN actually give them? Prints only."""
import json
from datetime import datetime, timezone
import tracker
from ncaa_poc import SPORTS, scoreboard_url, fetch_bytes

now = datetime.now(timezone.utc)
groups = tracker.requested_days(now, {})
total = {}
missing = []
for day in sorted(groups):
    for group in sorted(groups[day]):
        sport, gid, _ = SPORTS[group]
        payload = json.loads(fetch_bytes(scoreboard_url(sport, gid, day)))
        for ev in payload.get("events") or []:
            eid = str(ev.get("id"))
            got = tracker.espn_links(ev, group, eid)
            state = ((ev.get("status") or {}).get("type") or {}).get("state")
            k = (group, state)
            t = total.setdefault(k, {"events": 0, "game_page": 0, "box_score": 0, "play_by_play": 0})
            t["events"] += 1
            for name in ("game_page", "box_score", "play_by_play"):
                t[name] += name in got
            want_box = state in ("in", "post")
            if "game_page" not in got or (want_box and ("box_score" not in got or "play_by_play" not in got)):
                missing.append((group, day, eid, state, sorted(got),
                                [(l.get("rel"), l.get("href")) for l in ev.get("links") or []]))
print("COUNTS (group, state):")
for k, v in sorted(total.items(), key=str):
    print("  ", k, v)
print("EVENTS WITH A GAP:", len(missing))
for m in missing[:25]:
    print("  ", json.dumps(m, default=str)[:900])
