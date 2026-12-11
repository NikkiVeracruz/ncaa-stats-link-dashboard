"""READ-ONLY trial (soccer and table tennis coverage on ESPN). Temporary branch only, never merge.

Asks ESPN's public data (the same kind the tracker already reads) three things and prints counts only:
  1. which sports ESPN lists at all (is there a table tennis?),
  2. which soccer leagues ESPN lists,
  3. how many soccer games each league has from yesterday to tomorrow (US Eastern), what state they are in,
     and which kinds of links ESPN supplies with each game.
Stores nothing and changes nothing. About 270 requests in total, spaced 0.3 seconds apart, honest tool name.
"""
import collections
import json
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import ncaa_poc

CORE = "https://sports.core.api.espn.com/v2/sports"
SITE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
PAUSE = 0.3
ET = ZoneInfo("America/New_York")


def get(url):
    time.sleep(PAUSE)
    try:
        return json.loads(ncaa_poc.fetch_bytes(url, attempts=2))
    except Exception as exc:  # report and carry on; this is a survey
        return {"_error": type(exc).__name__ + ": " + str(exc)[:120]}


today = datetime.now(timezone.utc).astimezone(ET).date()
days = [today - timedelta(days=1), today, today + timedelta(days=1)]
span = days[0].strftime("%Y%m%d") + "-" + days[-1].strftime("%Y%m%d")
print("today (Eastern):", today, "| window:", span)

# 1. every sport ESPN lists
sports = get(CORE + "?limit=300")
if "_error" in sports:
    print("sports list failed:", sports["_error"])
else:
    names = sorted(re.search(r"/sports/([^/?]+)", i.get("$ref", "")).group(1) for i in sports.get("items", []) if re.search(r"/sports/([^/?]+)", i.get("$ref", "")))
    print("ESPN sports listed (%d):" % len(names), ", ".join(names))
    print("any table tennis / ping pong entry:", [n for n in names if "table" in n or "ping" in n] or "none")

# 2. every soccer league ESPN lists
leagues = get(CORE + "/soccer/leagues?limit=1000")
slugs = []
if "_error" in leagues:
    print("soccer leagues list failed:", leagues["_error"])
else:
    for item in leagues.get("items", []):
        m = re.search(r"/leagues/([^/?]+)", item.get("$ref", ""))
        if m:
            slugs.append(m.group(1))
print("soccer leagues listed:", len(slugs), "(count field:", leagues.get("count"), ")")

# 3. one request that asks for all leagues at once, if ESPN allows it
allsb = get(SITE + "/all/scoreboard?dates=%s&limit=1000" % days[1].strftime("%Y%m%d"))
if "_error" in allsb:
    print("'all' scoreboard:", allsb["_error"])
else:
    print("'all' scoreboard for today answered with", len(allsb.get("events", [])), "games and", len(allsb.get("leagues", [])), "league entries")

# 4. each league, yesterday to tomorrow
per_league = {}
events_seen = {}
errors = collections.Counter()
for slug in slugs:
    data = get("%s/%s/scoreboard?dates=%s&limit=300" % (SITE, slug, span))
    if "_error" in data:
        errors[data["_error"].split(":")[0] + (" 404" if "404" in data["_error"] else "")] += 1
        continue
    evs = data.get("events", [])
    if not evs:
        continue
    lname = (data.get("leagues") or [{}])[0].get("name") or slug
    per_league[slug] = {"name": lname, "events": evs}
    for ev in evs:
        events_seen[ev.get("id")] = (slug, ev)

print("\nleagues with at least one game in the window:", len(per_league), "| request problems:", dict(errors) or "none")
print("distinct games:", len(events_seen))

by_day = collections.Counter()
by_state = collections.Counter()
rels = collections.Counter()
rel_sets = collections.Counter()
has = collections.Counter()
for slug, ev in events_seen.values():
    try:
        d = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET).date()
    except Exception:
        d = None
    by_day[str(d)] += 1
    st = (ev.get("status") or {}).get("type") or {}
    by_state[st.get("state", "?") + "/" + st.get("name", "?")] += 1
    links = ev.get("links") or []
    kinds = tuple(sorted({r for l in links for r in (l.get("rel") or [])} - {"desktop", "mobile", "app", "sportscenter"}))
    rel_sets[kinds] += 1
    for k in kinds:
        rels[k] += 1
    comp = (ev.get("competitions") or [{}])[0]
    if comp.get("details"):
        has["goal/card details"] += 1
    if comp.get("venue"):
        has["venue"] += 1
    if comp.get("broadcasts") or comp.get("geoBroadcasts"):
        has["broadcast"] += 1
    if comp.get("neutralSite"):
        has["neutral site"] += 1
print("games by Eastern day:", dict(sorted(by_day.items())))
print("games by state:", dict(by_state.most_common()))
print("link kinds ESPN supplies (games with each kind):", dict(rels.most_common()))
print("most common link sets:", [(list(k), n) for k, n in rel_sets.most_common(6)])
print("other fields present (games):", dict(has))

print("\nleagues by number of games (top 60):")
for slug, info in sorted(per_league.items(), key=lambda kv: -len(kv[1]["events"]))[:60]:
    print("  %-14s %3d  %s" % (slug, len(info["events"]), info["name"]))
print("... and %d more leagues with fewer games" % max(0, len(per_league) - 60))

# a few sample games, showing what the card could hold
shown = 0
for slug, ev in events_seen.values():
    st = (ev.get("status") or {}).get("type") or {}
    if st.get("state") in ("in", "post") and shown < 3:
        comp = (ev.get("competitions") or [{}])[0]
        teams = [(c.get("team") or {}).get("displayName") + " " + str(c.get("score")) for c in comp.get("competitors", [])]
        print("\nSAMPLE %s | %s | %s | %s" % (slug, ev.get("shortName"), st.get("description"), teams))
        for l in ev.get("links", []):
            print("   link", l.get("rel"), l.get("href"))
        shown += 1
print("\nDONE")
