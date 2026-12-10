#!/usr/bin/env python3
"""Read-only ESPN coverage trial, pass 2 (temporary branch only). Prints only; saves nothing."""
import collections
import datetime as dt
import json
import time
import urllib.error
import urllib.request

UA = "ncaa-stats-contest-link-poc/0.1 (read-only feasibility probe)"
API = "https://site.api.espn.com/apis/site/v2/sports/"
LEAGUES = [
    "football/college-football",
    "basketball/mens-college-basketball",
    "basketball/womens-college-basketball",
    "hockey/mens-college-hockey",
    "hockey/womens-college-hockey",
    "volleyball/womens-college-volleyball",
    "volleyball/mens-college-volleyball",
    "baseball/college-baseball",
]
START = time.time()


def out_of_time():
    return time.time() - START > 11 * 60


def fetch(url, attempts=2, cap=400_000):
    last = None
    for _ in range(attempts):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read(cap)
                time.sleep(0.25)
                return r.status, body, None
        except urllib.error.HTTPError as e:
            time.sleep(0.25)
            if e.code < 500:
                return e.code, b"", f"HTTP {e.code}"
            last = f"HTTP {e.code}"
        except Exception as e:
            last = type(e).__name__ + ": " + str(e)[:100]
        time.sleep(1.5)
    return None, b"", last


def jget(url):
    status, body, err = fetch(url)
    if status != 200:
        return status, None, err
    try:
        return status, json.loads(body), None
    except Exception as e:
        return status, None, "bad json: " + str(e)[:80]


def header(t):
    print("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78, flush=True)


def gid(g):
    return g.get("groupId") or g.get("id")


def scoreboard_events(path, d, groups=None):
    q = f"?dates={d:%Y%m%d}&limit=500" + (f"&groups={groups}" if groups else "")
    status, obj, err = jget(f"{API}{path}/scoreboard{q}")
    if not obj:
        return None, f"status={status} {err}"
    return obj.get("events") or [], None


# ------------------------------------------------------------------ A
header("A: Filter (groups) lists with the real ID field")
tree = {}
for path in LEAGUES:
    status, obj, err = jget(f"{API}{path}/groups")
    if not obj:
        print(f"[{path}] FAILED {status} {err}")
        continue
    roots = obj.get("groups") or []
    tree[path] = roots
    if roots:
        print(f"[{path}] fields on a group: {sorted(roots[0].keys())}")
    for g in roots:
        kids = g.get("children") or []
        print(f"   groupId={gid(g)} name={g.get('name')!r} parent={g.get('parent')} children={len(kids)}")
        for k in kids[:3]:
            print(f"        child groupId={gid(k)} name={k.get('name')!r}")
        if len(kids) > 3:
            print(f"        ... {len(kids) - 3} more children")
    if not roots:
        print(f"[{path}] no groups returned (keys={list(obj.keys())})")

# ------------------------------------------------------------------ B
header("B: Is the filtered list the full list? Compare unfiltered, top-level filter, and the union of every conference")
for path in LEAGUES:
    roots = tree.get(path) or []
    for d in (dt.date(2026, 12, 9), dt.date(2026, 12, 11)):
        if out_of_time():
            break
        base, err = scoreboard_events(path, d)
        base_ids = {e["id"] for e in base} if base is not None else set()
        line = [f"[{path}] {d} unfiltered={len(base_ids) if base is not None else err}"]
        top_sets = {}
        union = set()
        for g in roots:
            evs, err = scoreboard_events(path, d, gid(g))
            ids = {e["id"] for e in evs} if evs is not None else set()
            top_sets[gid(g)] = ids
            line.append(f"groups={gid(g)}({g.get('name')[:22]})={len(ids)}")
            kids = g.get("children") or []
            for k in kids[:30]:
                kev, kerr = scoreboard_events(path, d, gid(k))
                if kev:
                    union |= {e["id"] for e in kev}
            if not kids:
                union |= ids
        line.append(f"union-of-all-conferences={len(union)}")
        everything = set().union(*top_sets.values()) if top_sets else set()
        line.append(f"in union but not in top-level filter={len(union - everything)}")
        line.append(f"in unfiltered but not in top-level filters={len(base_ids - everything)}")
        print("  ".join(line), flush=True)

# ------------------------------------------------------------------ C
header("C: Football on Dec 12 with the tracker's own filters (80 = FBS, 81 = FCS)")
for grp in (80, 81):
    evs, err = scoreboard_events("football/college-football", dt.date(2026, 12, 12), grp)
    if evs is None:
        print(f"groups={grp} FAILED {err}")
        continue
    print(f"groups={grp} events={len(evs)}")
    for e in evs[:5]:
        comp = (e.get("competitions") or [{}])[0]
        links = [l.get("text") for l in e.get("links", []) or []]
        print(f"    id={e.get('id')} {e.get('shortName')} state={(e.get('status') or {}).get('type', {}).get('state')} "
              f"neutral={comp.get('neutralSite')} notes={[n.get('headline') for n in comp.get('notes', [])][:1]} links={links}")

# ------------------------------------------------------------------ D
header("D: Hockey and volleyball, finished games over the last two weeks: how much does ESPN really hold?")
for path in ("hockey/mens-college-hockey", "hockey/womens-college-hockey", "volleyball/womens-college-volleyball"):
    finished = []
    for i in range(14):
        if out_of_time():
            break
        d = dt.date(2026, 12, 10) - dt.timedelta(days=i)
        evs, err = scoreboard_events(path, d)
        for e in evs or []:
            if (e.get("status") or {}).get("type", {}).get("state") == "post":
                finished.append((str(d), e))
    print(f"\n[{path}] finished games found Nov 27 - Dec 10 (unfiltered list): {len(finished)}")
    tally = collections.Counter()
    for d, e in finished[:6]:
        status, obj, err = jget(f"{API}{path}/summary?event={e['id']}")
        if not obj:
            tally["summary_failed_" + str(status)] += 1
            print(f"   {d} id={e['id']} {e.get('shortName')} summary FAILED status={status}")
            continue
        bx = obj.get("boxscore") or {}
        players = bx.get("players") or []
        athletes = sum(len(s.get("athletes") or []) for p in players for s in (p.get("statistics") or []))
        team_stat_rows = sum(len(t.get("statistics") or []) for t in bx.get("teams") or [])
        plays = len(obj.get("plays") or [])
        scoring = len(obj.get("scoringPlays") or [])
        hl = [l.get("text") for l in (obj.get("header") or {}).get("links") or []]
        tally["with_player_lines" if athletes else "no_player_lines"] += 1
        tally["with_plays" if plays else "no_plays"] += 1
        print(f"   {d} id={e['id']} {e.get('shortName')} playerLines={athletes} teamStatRows={team_stat_rows} plays={plays} scoringPlays={scoring} headerLinks={hl}")
    print("   tally:", dict(tally))

# ------------------------------------------------------------------ E
header("E: What does ESPN's website return to a script? (one page, to document it)")
status, body, err = fetch("https://www.espn.com/mens-college-basketball/boxscore/_/gameId/401921886", cap=5000)
text = body.decode("utf-8", "replace")
print(f"status={status} bytes={len(body)} err={err}")
print("looks like a script-challenge page:", any(w in text.lower() for w in ("challenge", "captcha", "awswaf", "javascript is disabled", "enable javascript")))
print("first 240 characters:", " ".join(text.split())[:240])

header("DONE")
print(f"elapsed seconds: {time.time() - START:.0f}  out_of_time={out_of_time()}")
