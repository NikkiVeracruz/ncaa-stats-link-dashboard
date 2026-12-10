#!/usr/bin/env python3
"""Read-only ESPN coverage trial (temporary branch only).

Only reads public ESPN pages and the same public scoreboard feed the tracker
already uses. Prints a report to the log. Saves nothing, writes nothing.
Roughly 250 requests in total, one at a time, with a short pause between them.
"""
import collections
import datetime as dt
import json
import re
import time
import urllib.error
import urllib.request

UA = "ncaa-stats-contest-link-poc/0.1 (read-only feasibility probe)"
API = "https://site.api.espn.com/apis/site/v2/sports/"
WEB = "https://www.espn.com/"
LEAGUES = [
    ("football/college-football", "college-football"),
    ("basketball/mens-college-basketball", "mens-college-basketball"),
    ("basketball/womens-college-basketball", "womens-college-basketball"),
    ("hockey/mens-college-hockey", "mens-college-hockey"),
    ("hockey/womens-college-hockey", "womens-college-hockey"),
    ("volleyball/womens-college-volleyball", "womens-college-volleyball"),
    ("volleyball/mens-college-volleyball", "mens-college-volleyball"),
    ("baseball/college-baseball", "college-baseball"),
]
DATES = [dt.date(2026, 12, 6) + dt.timedelta(days=i) for i in range(8)]  # Dec 6..13
START = time.time()
DEADLINE = 11 * 60  # stop gracefully after 11 minutes
PAUSE = 0.25


def out_of_time():
    return time.time() - START > DEADLINE


def fetch(url, attempts=2, cap=3_000_000):
    """Return (status, final_url, body_bytes, error)."""
    last = None
    for attempt in range(attempts):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/html,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read(cap)
                time.sleep(PAUSE)
                return r.status, r.geturl(), body, None
        except urllib.error.HTTPError as e:
            time.sleep(PAUSE)
            if e.code < 500:
                return e.code, url, b"", f"HTTP {e.code}"
            last = f"HTTP {e.code}"
        except Exception as e:  # network trouble, timeout
            last = type(e).__name__ + ": " + str(e)[:100]
        time.sleep(1.5)
    return None, url, b"", last


def jget(url):
    status, final, body, err = fetch(url)
    if status != 200:
        return status, None, err
    try:
        return status, json.loads(body), None
    except Exception as e:
        return status, None, "bad json: " + str(e)[:80]


def shape(d):
    res = {}
    for k, v in d.items():
        if isinstance(v, list):
            res[k] = f"list[{len(v)}]"
        elif isinstance(v, dict):
            res[k] = f"dict[{len(v)}]"
        else:
            res[k] = type(v).__name__
    return res


def brief(ev):
    comp = (ev.get("competitions") or [{}])[0]
    st = (ev.get("status") or {}).get("type") or {}
    sides = {}
    for c in comp.get("competitors", []):
        t = c.get("team") or {}
        sides[c.get("homeAway")] = t.get("abbreviation") or t.get("displayName")
    links = []
    for l in ev.get("links", []) or []:
        links.append((l.get("text"), "/".join(l.get("rel") or []), l.get("href")))
    return {
        "id": ev.get("id"), "name": ev.get("shortName"), "date": ev.get("date"),
        "state": st.get("state"), "status": st.get("name"),
        "neutral": comp.get("neutralSite"), "away": sides.get("away"), "home": sides.get("home"),
        "links": links,
    }


def header(title):
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78, flush=True)


pool = {slug: {} for _, slug in LEAGUES}   # slug -> id -> brief + date key
top_groups = {}


def walk(groups, depth, rows, maxdepth):
    for g in groups or []:
        rows.append((depth, g.get("id"), g.get("name"), g.get("abbreviation") or g.get("shortName"), len(g.get("children") or [])))
        if depth < maxdepth:
            walk(g.get("children"), depth + 1, rows, maxdepth)


# ---------------------------------------------------------------- part 1
header("PART 1: ESPN filter lists (groups). These are the numbers the tracker passes as groups=")
for path, slug in LEAGUES:
    if out_of_time():
        break
    status, obj, err = jget(f"{API}{path}/groups")
    if not obj:
        print(f"[{slug}] groups lookup failed: status={status} {err}")
        continue
    roots = obj.get("groups") or obj.get("conferences") or []
    rows = []
    walk(roots, 0, rows, 1)
    top_groups[slug] = [r[1] for r in rows if r[0] == 0 and r[1]]
    print(f"[{slug}] top-level keys={list(obj.keys())} top-level group ids={top_groups[slug]}")
    for depth, gid, name, abbr, nkids in rows[:14]:
        print(f"    {'  ' * depth}id={gid} name={name!r} abbr={abbr} children={nkids}")
    if len(rows) > 14:
        print(f"    ... {len(rows) - 14} more rows")

# ---------------------------------------------------------------- part 2
header("PART 2: Scoreboard per sport per day, no filter (Dec 6-13). 'HIT500' means the 500 limit was reached")
link_stats = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))  # slug -> state -> text counter
state_counts = collections.defaultdict(collections.Counter)  # slug -> state counter
for path, slug in LEAGUES:
    print(f"\n[{slug}]")
    for d in DATES:
        if out_of_time():
            break
        status, obj, err = jget(f"{API}{path}/scoreboard?dates={d:%Y%m%d}&limit=500")
        if not obj:
            print(f"  {d} FAILED status={status} {err}")
            continue
        evs = obj.get("events") or []
        states = collections.Counter((e.get("status") or {}).get("type", {}).get("state") for e in evs)
        flag = " HIT500" if len(evs) >= 500 else ""
        print(f"  {d} events={len(evs)} states={dict(states)}{flag}")
        for e in evs:
            b = brief(e)
            b["day"] = str(d)
            b["src"] = "nofilter"
            pool[slug].setdefault(b["id"], b)
            state_counts[slug][b["state"]] += 1
            ctr = link_stats[slug][b["state"]]
            ctr["_events"] += 1
            for text, rel, href in b["links"]:
                ctr[f"{text}|{rel}"] += 1

header("PART 2b: Which link texts does ESPN itself attach to each game, by game state (from the scoreboard)")
for slug in pool:
    print(f"\n[{slug}]")
    if not state_counts[slug]:
        print("  (no events returned in Dec 6-13)")
        continue
    for state, ctr in link_stats[slug].items():
        print(f"  state={state} events={ctr['_events']}")
        for k, v in ctr.most_common():
            if k != "_events":
                print(f"      {v:4d} x {k}")

header("PART 2c: Same days with each top-level filter id (Dec 9 = played, Dec 11 = upcoming)")
extra = {"mens-college-basketball": ["50"], "womens-college-basketball": ["50"]}
for path, slug in LEAGUES:
    ids = list(dict.fromkeys([str(x) for x in top_groups.get(slug, [])][:6] + extra.get(slug, [])))
    for gid in ids:
        for d in (dt.date(2026, 12, 9), dt.date(2026, 12, 11)):
            if out_of_time():
                break
            status, obj, err = jget(f"{API}{path}/scoreboard?dates={d:%Y%m%d}&groups={gid}&limit=500")
            if not obj:
                print(f"[{slug}] groups={gid} {d} FAILED status={status} {err}")
                continue
            evs = obj.get("events") or []
            states = collections.Counter((e.get("status") or {}).get("type", {}).get("state") for e in evs)
            flag = " HIT500" if len(evs) >= 500 else ""
            print(f"[{slug}] groups={gid} {d} events={len(evs)} states={dict(states)}{flag}")
            for e in evs:
                b = brief(e)
                b["day"] = str(d)
                b["src"] = f"groups={gid}"
                pool[slug].setdefault(b["id"], b)

# ---------------------------------------------------------------- part 3 + 4
header("PART 3: One finished and one upcoming game per sport: what ESPN's game-detail feed (summary) holds")
chosen = {}
for path, slug in LEAGUES:
    evs = list(pool[slug].values())
    post = sorted([e for e in evs if e["state"] == "post"], key=lambda e: e["day"], reverse=True)
    pre = sorted([e for e in evs if e["state"] == "pre" and e["day"] >= "2026-12-11"], key=lambda e: e["day"])
    chosen[slug] = {"post": post[:1], "pre": pre[:1]}
    print(f"\n[{slug}] pool={len(evs)} finished={len(post)} upcoming(Dec11+)={len(pre)}")

for path, slug in LEAGUES:
    for kind in ("post", "pre"):
        for e in chosen[slug][kind]:
            if out_of_time():
                break
            print(f"\n[{slug}] {kind.upper()} id={e['id']} {e['away']} at {e['home']} day={e['day']} found via {e['src']} neutral={e['neutral']}")
            print("   scoreboard links:", [(t, r.split('/')[0] if r else r) for t, r, h in e["links"]])
            status, obj, err = jget(f"{API}{path}/summary?event={e['id']}")
            if not obj:
                print(f"   summary FAILED status={status} {err}")
                continue
            print("   summary keys:", json.dumps(shape(obj), separators=(",", ":")))
            bx = obj.get("boxscore") or {}
            print("   boxscore keys:", json.dumps(shape(bx), separators=(",", ":")))
            teams = bx.get("teams") or []
            players = bx.get("players") or []
            print(f"   boxscore teams={len(teams)} players blocks={len(players)}")
            if players:
                p0 = players[0]
                stats0 = p0.get("statistics") or []
                print(f"   players[0] keys={list(p0.keys())} stat groups={len(stats0)} athletes in first group={len((stats0[0].get('athletes') if stats0 else []) or [])}")
            plays = obj.get("plays") or []
            print(f"   plays={len(plays)} scoringPlays={len(obj.get('scoringPlays') or [])} drives={'yes' if obj.get('drives') else 'no'}")
            hl = (obj.get("header") or {}).get("links") or []
            print("   header links:", [(l.get("text"), "/".join(l.get("rel") or [])) for l in hl][:8])

header("PART 4: The actual web pages (status code, title, and what data sits inside the page)")
for path, slug in LEAGUES:
    for kind in ("post", "pre"):
        for e in chosen[slug][kind]:
            for page in ("game", "boxscore", "playbyplay"):
                if out_of_time():
                    break
                url = f"{WEB}{slug}/{page}/_/gameId/{e['id']}"
                status, final, body, err = fetch(url)
                html = body.decode("utf-8", "replace") if body else ""
                tm = re.search(r"<title[^>]*>(.*?)</title>", html, re.S)
                title = (tm.group(1).strip()[:90] if tm else None)
                info = ""
                try:
                    m = re.search(r"window\['__espnfitt__'\]\s*=\s*", html)
                    if m:
                        data, _ = json.JSONDecoder().raw_decode(html[m.end():])
                        gp = (((data.get("page") or {}).get("content") or {}).get("gamepackage")) or {}
                        keys = {k: (len(v) if isinstance(v, (list, dict)) else "·") for k, v in gp.items()}
                        info = " gamepackage=" + json.dumps(keys, separators=(",", ":"))[:420]
                except Exception as ex:
                    info = " (page data not readable: " + type(ex).__name__ + ")"
                moved = "" if final == url else f" -> {final}"
                print(f"[{slug}] {kind} {page:10s} id={e['id']} status={status} bytes={len(body)} title={title!r}{moved}{info if status == 200 else ' ' + str(err or '')}")

header("DONE")
print(f"elapsed seconds: {time.time() - START:.0f}  out_of_time={out_of_time()}")
