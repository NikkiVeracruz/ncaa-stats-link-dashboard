"""READ-ONLY trial (DEC-011). Looks at the public pages of collegehockeyinc.com that the Mega Board's hockey
Box score links would come from, and prints what is there. Stores nothing, changes nothing.

Safeguards: the site's robots rules are read first and obeyed; the request names this project honestly;
at most 5 requests to the site (robots, two schedule pages, two box pages named by those pages), 3 seconds apart;
no address is guessed; a refusal or error stops the trial.
"""
import json, re, sys, time, urllib.request, urllib.robotparser
from datetime import datetime, timedelta
from html import unescape
from zoneinfo import ZoneInfo

UA = "NcaaStatsLinkDashboard-HockeyTrial/1.0 (+https://github.com/NikkiVeracruz/ncaa-stats-link-dashboard)"
SITE = "https://www.collegehockeyinc.com"
PAGES = {"men": SITE + "/men/compnat27.php", "women": SITE + "/women/compnat27.php"}
ESPN = "https://site.api.espn.com/apis/site/v2/sports/hockey/{lg}/scoreboard?dates={d}&limit=200"
LEAGUES = {"men": "mens-college-hockey", "women": "womens-college-hockey"}
MAX_BYTES = 2_000_000
site_requests = 0

def get(url, site=True):
    global site_requests
    if site:
        site_requests += 1
        if site_requests > 5:
            raise SystemExit("STOPPED: request budget for the site used up")
        if site_requests > 1:
            time.sleep(3)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise SystemExit("STOPPED: page larger than the size limit")
        return r.status, r.geturl(), r.headers.get("content-type", ""), body

def text(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()

# ---------- 1. robots rules ----------
print("== 1. robots.txt")
robots_url = SITE + "/robots.txt"
rp = urllib.robotparser.RobotFileParser()
try:
    status, final, ctype, body = get(robots_url)
    raw = body.decode("utf-8", "replace")
    print("GET", robots_url, "->", status, final, ctype, len(body), "bytes")
    print(raw[:3000])
    rp.parse(raw.splitlines())
    robots_ok = True
except urllib.error.HTTPError as exc:
    print("GET", robots_url, "-> HTTP", exc.code)
    if exc.code in (404, 410):
        rp.parse([])  # no robots file: nothing is disallowed
        print("no robots file: treated as nothing disallowed")
    else:
        print("STOPPED: robots file could not be read cleanly; reading nothing else")
        sys.exit(0)
except Exception as exc:
    print("STOPPED: robots file failed:", type(exc).__name__, str(exc)[:200])
    sys.exit(0)
for name, url in PAGES.items():
    ok = rp.can_fetch(UA, url)
    print("robots allows", url, "->", ok)
    if not ok:
        print("STOPPED: robots rules disallow a page this trial needs; reading nothing else")
        sys.exit(0)
print("robots rules allow /box/final/ :", rp.can_fetch(UA, SITE + "/box/final/20261204/min/ndm/m"))

# ---------- 2. the two weekly schedule pages ----------
print("\n== 2. weekly schedule pages")
BOX = re.compile(r'<a\b[^>]*?href="([^"]*?/box/final/(\d{8})/([^/"]+)/([^/"]+)/([mw]))"[^>]*>', re.I)
pages = {}
sample_box = {}
for side, url in PAGES.items():
    try:
        status, final, ctype, body = get(url)
    except Exception as exc:
        print("GET", url, "-> FAILED", type(exc).__name__, str(exc)[:200])
        continue
    html = body.decode("utf-8", "replace")
    pages[side] = html
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    print("GET", url, "->", status, final, ctype, len(body), "bytes | title:", text(title.group(1))[:120] if title else None)
    for kind in ("/box/final/", "/live/", "/gameday/", "/watch", "recap"):
        print("   links containing", kind, ":", len(re.findall(r'href="[^"]*' + re.escape(kind), html, re.I)))
    dates = re.findall(r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), [A-Z][a-z]+ \d{1,2}, 20\d\d", text(html))
    print("   date headings:", sorted(set(dates))[:12])
    boxes = list(BOX.finditer(html))
    print("   box links:", len(boxes))
    # what sits in front of each box link: the text of the row, tags stripped
    print("   --- row text before each box link (first 70) ---")
    prev_end = 0
    for m in boxes[:70]:
        seg = html[max(prev_end, m.start() - 700):m.start()]
        # keep only what follows the last row/line break so each row stands alone
        seg = re.split(r"</tr>|<tr\b|</li>|<li\b|<br\s*/?>|</p>|<p\b|</div>|<div\b", seg, flags=re.I)[-1]
        print("   ", m.group(2), m.group(3), m.group(4), m.group(5), "|", text(seg)[:150])
        prev_end = m.end()
    print("   --- raw HTML of the first 2 rows ---")
    for m in boxes[:2]:
        start = html.rfind("<tr", 0, m.start())
        start = start if start != -1 and m.start() - start < 1500 else max(0, m.start() - 500)
        end = html.find("</tr>", m.end())
        end = end + 5 if end != -1 and end - m.end() < 1500 else m.end() + 300
        print(html[start:end][:1800].replace("\n", " "))
        print("   ...")
    if boxes:
        last = boxes[-1]
        sample_box[side] = SITE + "/" + last.group(1).split("collegehockeyinc.com/")[-1].lstrip("/") if "http" in last.group(1) else SITE + last.group(1)

# ---------- 3. one box page per side, named by the schedule pages ----------
print("\n== 3. one finished game's box page per side (addresses the site itself published)")
for side, url in sample_box.items():
    if not rp.can_fetch(UA, url):
        print("robots disallows", url, "- not read")
        continue
    try:
        status, final, ctype, body = get(url)
    except Exception as exc:
        print("GET", url, "-> FAILED", type(exc).__name__, str(exc)[:200])
        continue
    html = body.decode("utf-8", "replace")
    t = text(html)
    print("GET", url, "->", status, final, ctype, len(body), "bytes")
    print("   'Game Not Available' present:", "Game Not Available" in html, "| 'Final' present:", "Final" in t, "| has scoring tables:", len(re.findall(r"<table", html, re.I)))
    print("   text start:", t[:260])

# ---------- 4. what ESPN says for the same days (ESPN is already read by the tracker) ----------
print("\n== 4. ESPN finished hockey games for the same days")
today = datetime.now(ZoneInfo("America/New_York")).date()
for side, lg in LEAGUES.items():
    for back in range(0, 4):
        day = today - timedelta(days=back)
        url = ESPN.format(lg=lg, d=day.strftime("%Y%m%d"))
        try:
            status, final, ctype, body = get(url, site=False)
            data = json.loads(body)
        except Exception as exc:
            print("ESPN", side, day, "-> FAILED", type(exc).__name__, str(exc)[:120])
            continue
        events = data.get("events") or []
        fin = []
        for ev in events:
            comp = (ev.get("competitions") or [{}])[0]
            st = (comp.get("status") or ev.get("status") or {}).get("type", {})
            if not st.get("completed"):
                continue
            c = {x.get("homeAway"): x for x in comp.get("competitors", [])}
            fin.append("%s %s %s @ %s %s" % (ev.get("date", "")[:16], (c.get("away", {}).get("team", {}) or {}).get("displayName"), c.get("away", {}).get("score"), (c.get("home", {}).get("team", {}) or {}).get("displayName"), c.get("home", {}).get("score")))
        print("ESPN", side, day, "events", len(events), "finished", len(fin))
        for line in fin[:40]:
            print("    ", line)

# ---------- 5. which ESPN fields exist for a hockey game (names and short values only) ----------
print("\n== 5. ESPN fields on one hockey event per side")
for side, lg in LEAGUES.items():
    for back in range(0, 3):
        day = today - timedelta(days=back)
        try:
            status, final, ctype, body = get(ESPN.format(lg=lg, d=day.strftime("%Y%m%d")), site=False)
            events = json.loads(body).get("events") or []
        except Exception:
            continue
        if not events:
            continue
        ev = events[0]
        comp = (ev.get("competitions") or [{}])[0]
        cmp1 = (comp.get("competitors") or [{}])[0]
        print(side, day, "event keys:", sorted(ev.keys()))
        print("   competition keys:", sorted(comp.keys()))
        print("   competitor keys:", sorted(cmp1.keys()))
        for key in ("venue", "broadcasts", "notes", "series", "neutralSite", "conferenceCompetition", "attendance", "geoBroadcasts", "odds", "headlines"):
            if key in comp:
                print("   comp.%s: %s" % (key, json.dumps(comp[key])[:300]))
        for key in ("records", "linescores", "statistics", "leaders", "curatedRank", "ranks"):
            if key in cmp1:
                print("   competitor.%s: %s" % (key, json.dumps(cmp1[key])[:300]))
        break
print("\nsite requests made:", site_requests)
