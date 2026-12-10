#!/usr/bin/env python3
"""Read-only ESPN lookup (temporary branch only). Prints a short report; saves nothing.

Question 1: what does ESPN return today for three basketball games that stopped
the NCAA tracker on Nov 24-25 (identity conflicts)?
Question 2: what do ESPN's own per-game link objects look like (address, label,
type) for finished, live and upcoming games?
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "ncaa-stats-contest-link-poc/0.1 (read-only feasibility probe)"
API = "https://site.api.espn.com/apis/site/v2/sports/"


def get(sport, day, group):
    q = urllib.parse.urlencode({"dates": day, "groups": group, "limit": 500})
    req = urllib.request.Request(API + sport + "/scoreboard?" + q,
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read(6_000_000)
                time.sleep(0.3)
                return json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code < 500:
                print("  HTTP", e.code, sport, day, group)
                return {"events": []}
        except Exception as e:  # noqa: BLE001 - report and retry
            print("  error", type(e).__name__, sport, day)
        time.sleep(2)
    return {"events": []}


def teams(ev):
    comp = (ev.get("competitions") or [{}])[0]
    rows = []
    for c in comp.get("competitors") or []:
        t = c.get("team") or {}
        rows.append((c.get("homeAway"), t.get("id"), t.get("displayName"), c.get("score"), c.get("order")))
    return comp, rows


def show_event(ev):
    comp, rows = teams(ev)
    st = ((ev.get("status") or {}).get("type") or {})
    print(f"  id={ev.get('id')} date={ev.get('date')} neutral={comp.get('neutralSite')} "
          f"state={st.get('state')} name={st.get('name')}")
    for r in rows:
        print("     ", r)


print("=" * 70)
print("PART 1: the three games that stopped the tracker (men's basketball, Nov 24)")
print("=" * 70)
want = {"401921223", "401928859", "401924267"}
for day in ("20261124", "20261125"):
    data = get("basketball/mens-college-basketball", day, 50)
    evs = data.get("events") or []
    print(day, "events:", len(evs))
    for ev in evs:
        if str(ev.get("id")) in want:
            show_event(ev)

print()
print("=" * 70)
print("PART 2: ESPN's own link objects, by game state (address, labels, types)")
print("=" * 70)
shown = {}
plan = [
    ("basketball/mens-college-basketball", "20261209", 50),
    ("basketball/mens-college-basketball", "20261210", 50),
    ("basketball/womens-college-basketball", "20261209", 50),
    ("basketball/womens-college-basketball", "20261210", 50),
    ("football/college-football", "20261212", 80),
    ("football/college-football", "20261212", 81),
]
for sport, day, group in plan:
    data = get(sport, day, group)
    for ev in data.get("events") or []:
        st = ((ev.get("status") or {}).get("type") or {}).get("state")
        k = (sport.split("/")[1], st)
        if shown.get(k, 0) >= 1:
            continue
        shown[k] = shown.get(k, 0) + 1
        print(f"\n[{sport}] {day} group={group} state={st} id={ev.get('id')}")
        for ln in ev.get("links") or []:
            print("   ", json.dumps({kk: ln.get(kk) for kk in
                                     ("rel", "href", "text", "isExternal", "isPremium")}))
        print("    event keys:", sorted(ev.keys()))

print()
print("=" * 70)
print("PART 3: every link address on those days: scheme/host patterns and game-id check")
print("=" * 70)
pat = {}
bad = []
for sport, day, group in plan:
    data = get(sport, day, group)
    for ev in data.get("events") or []:
        eid = str(ev.get("id"))
        for ln in ev.get("links") or []:
            rels = ln.get("rel") or []
            if not any(r in ("summary", "live", "boxscore", "pbp") for r in rels):
                continue
            u = urllib.parse.urlsplit(ln.get("href") or "")
            has_id = ("/gameId/" + eid) in u.path
            key = (u.scheme, u.hostname, rels[0], has_id)
            pat[key] = pat.get(key, 0) + 1
            if not has_id and len(bad) < 5:
                bad.append((sport, eid, ln.get("href")))
for k, v in sorted(pat.items(), key=lambda kv: str(kv[0])):
    print("  ", v, "x", k)
print("  links without the game id in the path (up to 5):", bad)
