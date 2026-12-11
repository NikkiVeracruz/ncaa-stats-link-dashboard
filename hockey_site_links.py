"""Box score links for finished college hockey games, read from College Hockey, Inc. (DEC-011).

ESPN supplies the games. This module only adds one address to a finished game: the box score page that
collegehockeyinc.com itself lists on its weekly schedule pages. Nothing is built or guessed, and a wrong
link is treated as worse than no link:

* the site's robots rules are read first and obeyed; a refusal or rate limit stops reading and pauses it for a day;
* the request carries this project's real name, never a browser's;
* at most three requests per run (robots rules plus the men's and women's weekly pages), a few seconds apart,
  and none at all when no finished hockey game is missing its link;
* a game is linked only when the date, both final scores and both team names agree with ESPN's record and
  exactly one row of the site fits; any doubt means no link;
* a problem here can only remove hockey box links. It never stops ESPN data from updating.
"""
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urlsplit

from university_probe import norm

SITE_HOST = "www.collegehockeyinc.com"
SITE = "https://" + SITE_HOST
USER_AGENT = "NcaaStatsLinkDashboard/1.0 (+https://github.com/NikkiVeracruz/ncaa-stats-link-dashboard)"
SIDE = {"MIH": "m", "WIH": "w"}
MAX_BYTES = 2_000_000
PAUSE_SECONDS = 3
BLOCK_PAUSE = timedelta(hours=24)
# /box/final/<yyyymmdd>/<away code>/<home code>/<m or w>, as the site writes it on its own pages.
BOX_PATH = re.compile(r"/box/final/(\d{8})/([a-z0-9_]{1,8})/([a-z0-9_]{1,8})/([mw])")
RANK = re.compile(r"^\s*[#(]?\d{1,2}[)]?\s+(?=[A-Za-z])")
# Site team names (as normalised by university_probe.norm) that differ from every ESPN name for the same team.
# Each entry below was seen in real games (read-only trial NCAA-RESEARCH-013, Dec 1-5 2026: the site row and ESPN's
# game had the same date and scores, and only the school's name was written differently). Add more only the same way;
# a missing entry only means one fewer link.
ALIASES = {
    "assumption": ("assumptioncollege",),
    "augustana": ("augustanasd",),
    "lakesuperior": ("lakesuperiorstate",),
    "longisland": ("longislanduniversity",),
    "miami": ("miamioh",),            # the only Miami with college hockey
    "post": ("postuniversity",),
    "rpi": ("rensselaer",),
    "saintanselm": ("stanselm",),
    "stthomas": ("stthomasminnesota",),
    "union": ("unionny",),            # Union College (NY), the only Union with college hockey
}


def week_pages(today):
    """The weekly schedule pages for the season that today falls in (the site numbers them by end year)."""
    season = "%02d" % ((today.year + (1 if today.month >= 8 else 0)) % 100)
    return {"m": SITE + "/men/compnat" + season + ".php", "w": SITE + "/women/compnat" + season + ".php"}


def fetch_page(url):
    """(status, text). Only the hockey site is read; a redirect to another host or a huge page is an error."""
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname != SITE_HOST:
        raise ValueError("Only the hockey site is read")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            if urlsplit(response.geturl()).hostname != SITE_HOST:
                raise ValueError("Redirected away from the hockey site")
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("Page larger than the size limit")
            return response.status, raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""


def clean(text):
    return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()


class RowParser(HTMLParser):
    """Rows of a page as {'cells': [text...], 'links': [(href, text)...]}. Tolerates unclosed tags."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row = None
        self._cell = None
        self._href = None
        self._link_text = []

    def _end_cell(self):
        if self._cell is not None and self._row is not None:
            self._row["cells"].append(clean("".join(self._cell)))
        self._cell = None

    def _end_row(self):
        self._end_cell()
        if self._row is not None and (self._row["cells"] or self._row["links"]):
            self.rows.append(self._row)
        self._row = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._end_row()
            self._row = {"cells": [], "links": []}
        elif tag in ("td", "th") and self._row is not None:
            self._end_cell()
            self._cell = []
        elif tag == "a" and self._row is not None:
            self._href = dict(attrs).get("href")
            self._link_text = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        if self._href is not None:
            self._link_text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None and self._row is not None:
            self._row["links"].append((self._href, clean("".join(self._link_text))))
            self._href = None
        elif tag in ("td", "th"):
            self._end_cell()
        elif tag == "tr":
            self._end_row()

    def close(self):
        super().close()
        self._end_row()


def box_path(href, side):
    """(yyyy-mm-dd, path) if href is this site's own box score address for this side, otherwise None."""
    if not isinstance(href, str):
        return None
    u = urlsplit(href)
    if u.scheme or u.netloc:
        if u.scheme != "https" or u.hostname not in (SITE_HOST, "collegehockeyinc.com") or u.port not in (None, 443):
            return None
    if u.username or u.password or u.query or u.fragment:
        return None
    m = BOX_PATH.fullmatch(u.path)
    if not m or m.group(4) != side:
        return None
    try:
        day = date(int(m.group(1)[:4]), int(m.group(1)[4:6]), int(m.group(1)[6:]))
    except ValueError:
        return None
    return day.isoformat(), u.path


def parse_rows(html, side):
    """Finished-game rows that carry a Box link. Returns (rows, skipped); a row that does not look exactly like a
    finished game is skipped, never guessed at."""
    parser = RowParser()
    parser.feed(html)
    parser.close()
    rows, skipped = [], 0
    for raw in parser.rows:
        boxes = [href for href, text in raw["links"] if text.lower() == "box"]
        if not boxes:
            continue
        cells = raw["cells"]
        found = box_path(boxes[0], side) if len(boxes) == 1 else None
        if not found or len(cells) < 5 or cells[2].lower() not in ("at", "vs", "vs.") or not cells[1].isdigit() or not cells[4].isdigit():
            skipped += 1
            continue
        rows.append({"date": found[0], "path": found[1], "away": cells[0], "home": cells[3],
                     "away_score": int(cells[1]), "home_score": int(cells[4]), "neutral": cells[2].lower() != "at"})
    return rows, skipped


def name_ok(site_name, espn_names):
    key = norm(RANK.sub("", site_name or ""))
    if not key:
        return False
    return bool(({key} | set(ALIASES.get(key, ()))) & set(espn_names or ()))


def link_for(game, rows):
    """('linked', url) for exactly one agreeing row, ('ambiguous', None) for several, ('none', None) for no row."""
    names = game.get("team_names") or {}
    away_score, home_score = game.get("away_score"), game.get("home_score")
    if not isinstance(away_score, int) or not isinstance(home_score, int):
        return "none", None
    found = set()
    for row in rows:
        if row["date"] != game["date_et"]:
            continue
        # The site writes 'away at home' (or 'vs.' at a neutral site, where ESPN may list the sides the other way round).
        for swapped in (False, True) if row["neutral"] else (False,):
            a, h = (row["home"], row["away"]) if swapped else (row["away"], row["home"])
            a_score, h_score = (row["home_score"], row["away_score"]) if swapped else (row["away_score"], row["home_score"])
            if a_score == away_score and h_score == home_score and name_ok(a, names.get("away")) and name_ok(h, names.get("home")):
                found.add(row["path"])
    if len(found) == 1:
        return "linked", SITE + next(iter(found))
    return ("ambiguous", None) if found else ("none", None)


def read_site(sides, today, fetch=fetch_page, sleep=time.sleep):
    """{'rows': {side: [row...]}, 'requests': n, 'problem': text or None, 'blocked': bool, 'skipped': n}.
    Robots rules are read first. Any refusal stops everything; nothing is retried."""
    out = {"rows": {}, "requests": 0, "problem": None, "blocked": False, "skipped": 0}
    pages = week_pages(today)

    def get(url):
        if out["requests"]:
            sleep(PAUSE_SECONDS)
        out["requests"] += 1
        return fetch(url)

    status, text = get(SITE + "/robots.txt")
    robots = urllib.robotparser.RobotFileParser()
    if status == 200:
        robots.parse(text.splitlines())
    elif status in (404, 410):
        robots.parse([])
    else:
        out["problem"] = "its robots rules could not be read (answer %s)" % status
        out["blocked"] = status in (401, 403, 429)
        return out
    for side in sorted(sides):
        url = pages[side]
        if not robots.can_fetch(USER_AGENT, url):
            out["problem"] = "its robots rules do not allow reading its schedule pages"
            out["blocked"] = True
            return out
        status, text = get(url)
        if status != 200:
            out["problem"] = "its %s schedule page answered %s" % ("men's" if side == "m" else "women's", status)
            out["blocked"] = status in (401, 403, 429)
            return out
        rows, skipped = parse_rows(text, side)
        out["rows"][side] = rows
        out["skipped"] += skipped
    return out


def attach(games, prior, now, notes, fetch=fetch_page, sleep=time.sleep):
    """Add 'site_box_score' to finished hockey games that have no link yet. Never raises. Returns a small report."""
    report = {"requests": 0, "wanted": 0, "linked": 0, "ambiguous": 0, "unmatched": 0, "paused_until": None}
    try:
        paused = (prior.get("hockey_site") or {}).get("paused_until")
        if paused and datetime.fromisoformat(paused) > now:
            report["paused_until"] = paused
            return report
        known = {g["key"] for g in prior.get("current", []) + prior.get("archive", []) if g.get("site_box_score")}
        todo = [g for g in games.values() if g.get("completed") and g.get("sports") and g["sports"][0] in SIDE and g["key"] not in known]
        report["wanted"] = len(todo)
        if not todo:
            return report
        today = now.date()
        result = read_site({SIDE[g["sports"][0]] for g in todo}, today, fetch=fetch, sleep=sleep)
        report["requests"] = result["requests"]
        if result["problem"]:
            notes.append({"key": "hockey_site", "kind": "site_links_unavailable",
                          "detail": "Box score links from the hockey site could not be added this time (%s). Hockey games are shown without them." % result["problem"]})
            if result["blocked"]:
                report["paused_until"] = (now + BLOCK_PAUSE).isoformat()
            return report
        for game in todo:
            outcome, url = link_for(game, result["rows"].get(SIDE[game["sports"][0]], []))
            if outcome == "linked":
                game["site_box_score"] = url
                report["linked"] += 1
            elif outcome == "ambiguous":
                report["ambiguous"] += 1
                notes.append({"key": game["key"], "kind": "site_link_ambiguous",
                              "detail": "More than one box score on the hockey site fit %s on %s; no link was added." % (
                                  "%s at %s" % (game.get("away_team"), game.get("home_team")), game["date_et"])})
            else:
                report["unmatched"] += 1
    except Exception as exc:  # hockey links must never stop the run
        notes.append({"key": "hockey_site", "kind": "site_links_unavailable",
                      "detail": "Box score links from the hockey site could not be added this time (%s). Hockey games are shown without them." % type(exc).__name__})
    return report
