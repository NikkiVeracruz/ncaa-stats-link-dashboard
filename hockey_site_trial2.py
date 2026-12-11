"""READ-ONLY trial 2 (DEC-011). Reads the two season composite pages and ESPN's normal lists once, runs the real
matching code, and prints how many finished hockey games would get a box score link and which team names
need a reviewed alias. Stores nothing, changes nothing. At most 3 requests to the hockey site.
"""
import collections, json, sys, time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import hockey_site_links as H
from tracker import TRACKED, collect, directory
from ncaa_poc import fetch_bytes
from university_probe import norm

FULL = {"m": H.SITE + "/men/compnatfull27.php", "w": H.SITE + "/women/compnatfull27.php"}
now = datetime.now(timezone.utc)
today = now.astimezone(ZoneInfo("America/New_York")).date()
print("today ET", today)

# ---- robots first
status, text = H.fetch_page(H.SITE + "/robots.txt")
print("robots ->", status, repr(text[:200]))
import urllib.robotparser
rp = urllib.robotparser.RobotFileParser(); rp.parse(text.splitlines() if status == 200 else [])
if status not in (200, 404, 410):
    print("STOPPED: robots could not be read"); sys.exit(0)
rows = {}
for side, url in FULL.items():
    if not rp.can_fetch(H.USER_AGENT, url):
        print("STOPPED: robots disallow", url); sys.exit(0)
    time.sleep(H.PAUSE_SECONDS)
    status, html = H.fetch_page(url)
    print("GET", url, "->", status, len(html), "chars")
    if status != 200:
        print("STOPPED: answer", status); sys.exit(0)
    parsed, skipped = H.parse_rows(html, side)
    rows[side] = parsed
    print("  rows with a Box link parsed:", len(parsed), "| skipped (looked odd):", skipped)
    print("  neutral-site ('vs.') rows:", sum(r["neutral"] for r in parsed), "| date range:", min(r["date"] for r in parsed), "to", max(r["date"] for r in parsed))
    # how rows with extra cells look (overtime / shootout markers etc.) and odd skipped rows
    p = H.RowParser(); p.feed(html); p.close()
    odd = [r for r in p.rows if any(t.lower() == "box" for _, t in r["links"]) and not (len(r["cells"]) >= 5 and r["cells"][1].isdigit() and r["cells"][4].isdigit() and r["cells"][2].lower() in ("at", "vs", "vs."))]
    for r in odd[:6]:
        print("  SKIPPED ROW:", r["cells"][:9], r["links"][:3])
    extras = collections.Counter(tuple(c for c in r["cells"][5:7]) for r in p.rows if len(r["cells"]) >= 7 and any(t.lower() == "box" for _, t in r["links"]))
    print("  cells after the home score (most common):", extras.most_common(8))
    print("  sample rows:", [(r["date"], r["away"], r["away_score"], r["home"], r["home_score"], r["neutral"]) for r in parsed[:3]], "...", [(r["date"], r["away"], r["away_score"], r["home"], r["home_score"]) for r in parsed[-3:]])

# ---- ESPN games for the last 10 days, through the tracker's own code
idx, school_rows = directory()
days = [today - timedelta(days=i) for i in range(0, 11)]
games = collect(days, idx, school_rows, [], groups={d: {"MIH", "WIH"} for d in days}, notes=[])
done = [g for g in games.values() if g["completed"]]
print("\nESPN hockey games found:", len(games), "| finished:", len(done))
tally = collections.Counter(); unmatched = []
for g in sorted(done, key=lambda g: (g["date_et"], g["key"])):
    side = H.SIDE[g["sports"][0]]
    outcome, url = H.link_for(g, rows.get(side, []))
    tally[(g["sports"][0], outcome)] += 1
    if outcome != "linked":
        unmatched.append(g)
print("RESULT", dict(sorted(tally.items())))
print("\n-- finished ESPN games that would NOT get a link (date, away score, home score, ESPN names) --")
for g in unmatched[:80]:
    side = H.SIDE[g["sports"][0]]
    same_day = [r for r in rows.get(side, []) if r["date"] == g["date_et"]]
    # the site rows on that date that share at least one score pair or one team name, to show why
    near = [r for r in same_day if {r["away_score"], r["home_score"]} == {g["away_score"], g["home_score"]}]
    print(g["date_et"], g["sports"][0], "|", g["away_team"], g["away_score"], "@", g["home_team"], g["home_score"], "| aliases away", g["team_names"]["away"], "home", g["team_names"]["home"])
    for r in near[:2]:
        print("     site row with the same scores:", r["away"], r["away_score"], r["neutral"] and "vs." or "at", r["home"], r["home_score"], r["path"])
# site rows (last 10 days) with no ESPN game
print("\n-- site rows in the same dates with no matching ESPN game --")
wanted = {d.isoformat() for d in days}
for side in rows:
    espn_side = [g for g in done if H.SIDE[g["sports"][0]] == side]
    for r in rows[side]:
        if r["date"] in wanted and not any(H.link_for(g, [r])[0] == "linked" for g in espn_side):
            print(side, r["date"], r["away"], r["away_score"], "at" if not r["neutral"] else "vs.", r["home"], r["home_score"], r["path"])
# every site name that no ESPN name for the same side matches (for the alias table)
print("\n-- site team names with no exact ESPN name match (ESPN names from the last 10 days of lists) --")
espn_names = {side: set() for side in rows}
for g in games.values():
    for s in ("home", "away"):
        espn_names[H.SIDE[g["sports"][0]]].update(g["team_names"][s])
for side in rows:
    names = sorted({n for r in rows[side] for n in (r["away"], r["home"])})
    miss = [n for n in names if norm(H.RANK.sub("", n)) not in espn_names[side]]
    print(side, "site names:", len(names), "| not among ESPN names seen in the last 10 days:", len(miss))
    print("   ", miss[:120])
print("site requests:", 3)
