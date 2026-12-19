"""Throwaway READ-ONLY check (never merged): how does ESPN's college football scoreboard label College Football
Playoff games, now and for later rounds? Prints a short summary of each event; writes nothing anywhere."""
import json, urllib.request, urllib.parse

UA = "MegaBoardReadOnlyCheck/1.0 (+https://github.com/NikkiVeracruz)"

def get(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except Exception as exc:          # a failed look must not fail the run
        return {"_error": repr(exc)[:200]}

def show(day, group):
    url = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?" + urllib.parse.urlencode(
        {"dates": day, "groups": group, "limit": 500})
    data = get(url)
    print("=== %s groups=%s" % (day, group))
    if "_error" in data:
        print("  ERROR", data["_error"]); return
    lg = (data.get("leagues") or [{}])[0]
    print("  league season:", json.dumps(lg.get("season"))[:200])
    for e in data.get("events") or []:
        comp = (e.get("competitions") or [{}])[0]
        notes = [{"type": n.get("type"), "headline": n.get("headline")} for n in comp.get("notes") or []]
        out = {"id": e.get("id"), "short": e.get("shortName"), "season": e.get("season"), "week": e.get("week"),
               "notes": notes, "status": ((e.get("status") or {}).get("type") or {}).get("name"),
               "neutral": comp.get("neutralSite"), "ctype": comp.get("type"), "name": e.get("name")}
        print("  " + json.dumps(out, ensure_ascii=False)[:520])
    if not (data.get("events") or []):
        print("  (no events)")

for day, group in [(d, 81) for d in ('20261212','20261213','20270108','20270109','20270110','20270111')]:
    show(day, group)

