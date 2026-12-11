"""READ-ONLY trial. Prints what ESPN's public data offers for college hockey. Stores nothing, changes nothing."""
import json, sys, urllib.request, urllib.parse
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API = "https://site.api.espn.com/apis/site/v2/sports/hockey/{lg}/scoreboard"
CORE = "https://sports.core.api.espn.com/v2/sports/hockey/leagues/{lg}"
LEAGUES = {"MIH": "mens-college-hockey", "WIH": "womens-college-hockey"}

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "NcaaHockeyReadOnlyTrial/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read()

def show(url, limit=600):
    try:
        status, body = get(url)
        print("GET", url, "->", status, len(body), "bytes")
        return json.loads(body)
    except Exception as exc:
        print("GET", url, "-> FAILED", type(exc).__name__, str(exc)[:200])
        return None

today = datetime.now(ZoneInfo("America/New_York")).date()
days = [today + timedelta(days=i) for i in range(-6, 4)]
print("today (ET):", today)

for code, lg in LEAGUES.items():
    print("\n==========", code, lg)
    # 1. which filters (groups) does ESPN define?
    groups = show(CORE.format(lg=lg) + "/groups?limit=100")
    ids = []
    if groups and isinstance(groups.get("items"), list):
        print("groups listed:", groups.get("count"), "(showing refs)")
        for item in groups["items"][:60]:
            ref = item.get("$ref", "")
            ids.append(ref)
        for ref in ids[:60]:
            detail = show(ref.replace("http://", "https://"))
            if detail:
                print("   group", detail.get("id"), "|", detail.get("name"), "|", detail.get("abbreviation"), "| parent:", (detail.get("parent") or {}).get("$ref", "")[-40:])
    # 2. the scoreboard's own description of itself
    sb = show(API.format(lg=lg) + "?dates=" + today.strftime("%Y%m%d"))
    if sb:
        print("top-level keys:", sorted(sb.keys()))
        for lg0 in (sb.get("leagues") or [])[:1]:
            print("league keys:", sorted(lg0.keys()))
            print("league name/abbrev:", lg0.get("name"), lg0.get("abbreviation"), "| season:", json.dumps(lg0.get("season"))[:200])
            print("league groups-like fields:", {k: (v if not isinstance(v, (list, dict)) else "<%s %d>" % (type(v).__name__, len(v))) for k, v in lg0.items() if "group" in k.lower() or "conf" in k.lower()})
        print("filters:", json.dumps(sb.get("filters"))[:300] if "filters" in sb else "none")
    # 3. how many games per day, with and without a group filter
    candidates = [None] + [None]
    print("\n-- games per day (events listed) --")
    group_ids = []
    for ref in ids:
        tail = ref.split("?")[0].rstrip("/").split("/")[-1]
        if tail.isdigit(): group_ids.append(tail)
    group_ids = group_ids[:12]
    for d in days:
        row = {"day": d.isoformat()}
        for g in [None] + group_ids:
            q = {"dates": d.strftime("%Y%m%d"), "limit": 500}
            if g: q["groups"] = g
            try:
                _, body = get(API.format(lg=lg) + "?" + urllib.parse.urlencode(q))
                n = len(json.loads(body).get("events") or [])
            except Exception as exc:
                n = "ERR " + type(exc).__name__
            row["all" if g is None else "g" + g] = n
        print(json.dumps(row))
    # 4. one finished, one live-or-upcoming event in full detail (links, teams, status)
    seen = {"post": None, "pre": None, "in": None}
    for d in days:
        sb = show(API.format(lg=lg) + "?" + urllib.parse.urlencode({"dates": d.strftime("%Y%m%d"), "limit": 500})) if not all(seen.values()) else None
        for ev in (sb or {}).get("events") or []:
            st = ((ev.get("status") or {}).get("type") or {}).get("state")
            if st in seen and seen[st] is None:
                seen[st] = ev
    for st, ev in seen.items():
        if not ev:
            print("\n(no", st, "event found in the window)")
            continue
        comp = (ev.get("competitions") or [{}])[0]
        print("\nEVENT", st, "id", ev.get("id"), "date", ev.get("date"), "name", ev.get("name"))
        print("  status:", json.dumps(ev.get("status"))[:300])
        print("  event keys:", sorted(ev.keys()))
        print("  links:", json.dumps(ev.get("links")))
        print("  neutral:", comp.get("neutralSite"), "| conferenceCompetition:", comp.get("conferenceCompetition"), "| type:", json.dumps(comp.get("type")))
        for c in comp.get("competitors") or []:
            t = c.get("team") or {}
            print("  side", c.get("homeAway"), "score", c.get("score"), "| team id", t.get("id"), "|", t.get("displayName"), "|", t.get("shortDisplayName"), "|", t.get("location"), "| conf:", json.dumps(c.get("team", {}).get("conferenceId")))
print("\nDONE (read-only; nothing stored)")
