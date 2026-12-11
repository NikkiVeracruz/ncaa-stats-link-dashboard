"""READ-ONLY trial 2 (soccer on ESPN). Temporary branch only, never merge.

Trial 1 found 220 soccer leagues but every per-league request failed, and printed only the error's class name.
This one: (A) tries four ways of asking for one league's games and prints the exact reply, (B) asks the
all-leagues scoreboard for yesterday, today and tomorrow (US Eastern) and describes what comes back, and
(C) if a way of asking works, goes through every listed league once and counts games.
Stores nothing and changes nothing. Roughly 250 requests at most, 0.4 seconds apart, honest tool name.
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
        body = ""
        try:
            body = exc.read(200).decode("utf-8", "replace")
        except Exception:
            pass
        return None, "HTTP %s %s | %s" % (exc.code, exc.reason, body.replace("\n", " ")[:160])
    except Exception as exc:
        return None, type(exc).__name__ + ": " + str(exc)[:120]


today = datetime.now(timezone.utc).astimezone(ET).date()
days = [today - timedelta(days=1), today, today + timedelta(days=1)]
ymd = [d.strftime("%Y%m%d") for d in days]
span = ymd[0] + "-" + ymd[-1]
print("today (Eastern):", today, "| window:", span)


def eastern_day(ev):
    try:
        return str(datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET).date())
    except Exception:
        return "?"


def describe(events, label):
    by_day = collections.Counter()
    by_state = collections.Counter()
    rels = collections.Counter()
    rel_sets = collections.Counter()
    has = collections.Counter()
    for ev in events:
        by_day[eastern_day(ev)] += 1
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
        if comp.get("competitors"):
            has["two teams"] += 1
    print("\n== %s: %d games" % (label, len(events)))
    print("   by Eastern day:", dict(sorted(by_day.items())))
    print("   by state:", dict(by_state.most_common()))
    print("   link kinds (games with each):", dict(rels.most_common()))
    print("   most common link sets:", [(list(k), n) for k, n in rel_sets.most_common(5)])
    print("   other fields (games):", dict(has))


# A. four ways of asking for one league
print("\n== A. ways of asking for one league (reply or error)")
working = None
for slug in ("eng.1", "usa.1"):
    variants = [
        ("no parameters", "%s/%s/scoreboard" % (SITE, slug)),
        ("one day", "%s/%s/scoreboard?dates=%s" % (SITE, slug, ymd[1])),
        ("three-day range", "%s/%s/scoreboard?dates=%s" % (SITE, slug, span)),
        ("three-day range, limit 300", "%s/%s/scoreboard?dates=%s&limit=300" % (SITE, slug, span)),
    ]
    for name, url in variants:
        data, err = get(url)
        if err:
            print("   %-6s %-28s -> ERROR %s" % (slug, name, err))
        else:
            n = len(data.get("events", []))
            print("   %-6s %-28s -> ok, %d games" % (slug, name, n))
            if name.startswith("three-day range") and working is None:
                working = "range" if "limit" not in name else "range+limit"

# B. the all-leagues scoreboard, one request per day
print("\n== B. all-leagues scoreboard, one request per day")
all_events = {}
sample_keys_done = False
for d in ymd:
    data, err = get("%s/all/scoreboard?dates=%s&limit=1000" % (SITE, d))
    if err:
        print("   %s -> ERROR %s" % (d, err))
        continue
    evs = data.get("events", [])
    print("   %s -> %d games; leagues field has %d entries; top-level keys: %s" % (d, len(evs), len(data.get("leagues", [])), sorted(data.keys())))
    for ev in evs:
        all_events[ev.get("id")] = ev
    if evs and not sample_keys_done:
        sample_keys_done = True
        ev = evs[0]
        print("   one game's keys:", sorted(ev.keys()))
        print("   uid:", ev.get("uid"), "| season:", json.dumps(ev.get("season"))[:200])
        comp = (ev.get("competitions") or [{}])[0]
        print("   competition keys:", sorted(comp.keys()))
        print("   leagues[0] keys:", sorted((data.get("leagues") or [{}])[0].keys()))
describe(list(all_events.values()), "all-leagues scoreboard, three days together")

league_ids = collections.Counter()
for ev in all_events.values():
    m = re.search(r"~l:(\d+)", ev.get("uid") or "")
    league_ids[m.group(1) if m else "?"] += 1
print("   distinct league ids in the all-leagues answer:", len(league_ids))

shown = 0
for ev in all_events.values():
    st = (ev.get("status") or {}).get("type") or {}
    if st.get("state") in ("in", "post") and shown < 3:
        comp = (ev.get("competitions") or [{}])[0]
        teams = [((c.get("team") or {}).get("displayName") or "?") + " " + str(c.get("score")) for c in comp.get("competitors", [])]
        print("\n   SAMPLE | %s | %s | %s" % (ev.get("shortName"), st.get("description"), teams))
        for l in ev.get("links", []):
            print("      link", l.get("rel"), l.get("href"))
        shown += 1

# C. every listed league once, if asking for a range works
print("\n== C. every listed league")
if working is None:
    print("   skipped: no range request worked in part A")
else:
    leagues, err = get(CORE + "/soccer/leagues?limit=1000")
    slugs = []
    if err:
        print("   league list failed:", err)
    else:
        for item in leagues.get("items", []):
            m = re.search(r"/leagues/([^/?]+)", item.get("$ref", ""))
            if m:
                slugs.append(m.group(1))
    print("   leagues listed:", len(slugs), "| asking with:", working)
    per_league = {}
    seen = {}
    errors = collections.Counter()
    first_error = None
    for slug in slugs:
        url = "%s/%s/scoreboard?dates=%s%s" % (SITE, slug, span, "&limit=300" if working == "range+limit" else "")
        data, err = get(url)
        if err:
            errors[err.split("|")[0].strip()] += 1
            first_error = first_error or (slug, err)
            continue
        evs = data.get("events", [])
        if not evs:
            continue
        lname = (data.get("leagues") or [{}])[0].get("name") or slug
        per_league[slug] = {"name": lname, "events": evs}
        for ev in evs:
            seen[ev.get("id")] = ev
    print("   leagues with at least one game in the window:", len(per_league))
    print("   requests that failed:", dict(errors) or "none", "| first failure:", first_error)
    describe(list(seen.values()), "league-by-league total")
    overlap = len(set(seen) & set(all_events))
    print("   games found by both ways of asking:", overlap, "| only league-by-league:", len(set(seen) - set(all_events)), "| only all-leagues:", len(set(all_events) - set(seen)))
    print("\n   leagues by number of games (top 70):")
    for slug, info in sorted(per_league.items(), key=lambda kv: -len(kv[1]["events"]))[:70]:
        print("     %-16s %3d  %s" % (slug, len(info["events"]), info["name"]))
    print("   ... and %d more leagues with fewer games" % max(0, len(per_league) - 70))

print("\nDONE")
