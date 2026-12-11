"""READ-ONLY trial 3 (soccer on ESPN). Temporary branch only, never merge.

Trial 2 showed: asking for a date range fails (HTTP 400), asking for one day works, and the all-leagues scoreboard
answers about 50 games a day. Question left: is the all-leagues answer the whole picture, or only part of it?
This run asks for the busiest day of the week (the coming Saturday, US Eastern) two ways and compares them:
  1. the all-leagues scoreboard for today, Saturday and Sunday (3 requests),
  2. every listed league, one day (Saturday), about 220 requests.
Prints counts and league names only. Stores nothing and changes nothing. 0.4 s between requests, honest tool name.
"""
import collections
import json
import re
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import ncaa_poc

CORE = "https://sports.core.api.espn.com/v2/sports"
SITE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
PAUSE = 0.4
ET = ZoneInfo("America/New_York")


def get(url):
    time.sleep(PAUSE)
    try:
        return json.loads(ncaa_poc.fetch_bytes(url, attempts=2)), None
    except urllib.error.HTTPError as exc:
        return None, "HTTP %s %s" % (exc.code, exc.reason)
    except Exception as exc:
        return None, type(exc).__name__ + ": " + str(exc)[:100]


today = datetime.now(timezone.utc).astimezone(ET).date()
saturday = today + timedelta(days=(5 - today.weekday()) % 7)
sunday = saturday + timedelta(days=1)
fmt = lambda d: d.strftime("%Y%m%d")
print("today (Eastern):", today, "| Saturday:", saturday, "| Sunday:", sunday)


def league_id(ev):
    m = re.search(r"~l:(\d+)", ev.get("uid") or "")
    return m.group(1) if m else "?"


def state_of(ev):
    st = (ev.get("status") or {}).get("type") or {}
    return st.get("state", "?")


# 1. all-leagues scoreboard
print("\n== 1. all-leagues scoreboard")
all_by_day = {}
for d in (today, saturday, sunday):
    data, err = get("%s/all/scoreboard?dates=%s&limit=1000" % (SITE, fmt(d)))
    if err:
        print("  ", d, "ERROR", err)
        continue
    evs = {ev["id"]: ev for ev in data.get("events", [])}
    all_by_day[d] = evs
    print("  ", d, "->", len(evs), "games from", len({league_id(e) for e in evs.values()}), "leagues; states:", dict(collections.Counter(state_of(e) for e in evs.values())))

# 2. every listed league, Saturday only
print("\n== 2. every listed league, one day (%s)" % saturday)
leagues, err = get(CORE + "/soccer/leagues?limit=1000")
slugs = []
if err:
    print("  league list failed:", err)
else:
    for item in leagues.get("items", []):
        m = re.search(r"/leagues/([^/?]+)", item.get("$ref", ""))
        if m:
            slugs.append(m.group(1))
print("  leagues listed:", len(slugs))
per_league = {}
names = {}
errors = collections.Counter()
for slug in slugs:
    data, err = get("%s/%s/scoreboard?dates=%s" % (SITE, slug, fmt(saturday)))
    if err:
        errors[err] += 1
        continue
    lg = (data.get("leagues") or [{}])[0]
    names[slug] = (lg.get("id"), lg.get("name") or slug)
    evs = data.get("events", [])
    if evs:
        per_league[slug] = evs
print("  requests that failed:", dict(errors) or "none")
games = {}
for slug, evs in per_league.items():
    for ev in evs:
        games[ev["id"]] = (slug, ev)
print("  leagues with at least one game on Saturday:", len(per_league), "| distinct games:", len(games))
sat_all = all_by_day.get(saturday, {})
both = set(games) & set(sat_all)
print("  Saturday: found by league-by-league %d | by all-leagues %d | by both %d | only league-by-league %d | only all-leagues %d"
      % (len(games), len(sat_all), len(both), len(set(games) - set(sat_all)), len(set(sat_all) - set(games))))

by_state = collections.Counter(state_of(ev) for _, ev in games.values())
print("  states on Saturday:", dict(by_state))
rel_sets = collections.Counter()
for _, ev in games.values():
    kinds = tuple(sorted({r for l in (ev.get("links") or []) for r in (l.get("rel") or [])} - {"desktop", "mobile", "app", "sportscenter"}))
    rel_sets[kinds] += 1
print("  link sets on Saturday:", [(list(k), n) for k, n in rel_sets.most_common(5)])

print("\n  leagues with games on Saturday, most games first (slug, games, how many of them the all-leagues answer had, name):")
for slug, evs in sorted(per_league.items(), key=lambda kv: -len(kv[1])):
    in_all = sum(1 for ev in evs if ev["id"] in sat_all)
    print("    %-18s %3d  %3d  %s" % (slug, len(evs), in_all, names.get(slug, ("", slug))[1]))

print("\n  leagues ESPN lists but with no game that Saturday (slug=name):")
quiet = [s for s in slugs if s in names and s not in per_league]
print("   ", "; ".join("%s=%s" % (s, names[s][1]) for s in quiet))
print("\nDONE")
