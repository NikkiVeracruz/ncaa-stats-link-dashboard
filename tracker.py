"""Standalone NCAA tracker. ESPN data and independently reviewed optional links.
Atomic current/forward-only archive feed; no school-site scraping or historical backfill.
One narrow exception (DEC-011): finished college hockey games get a Box score link read from College Hockey, Inc.
(see hockey_site_links.py for its safeguards).
"""
import argparse,csv,json,os,re,tempfile
from link_enrichment import apply_links, match
from hockey_site_links import attach as attach_site_links
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlsplit
from ncaa_poc import SPORTS,HOCKEY,EASTERN,fetch_bytes,parse_event,scoreboard_url,clean_id
from university_probe import ROOT,index,resolve,identity,norm,host
from published_link_probe import allowed_url

SCOREBOARDS={"FBS":"https://stats.ncaa.org/contests/scoreboards?division=11&sport_code=MFB","FCS":"https://stats.ncaa.org/contests/scoreboards?division=12&sport_code=MFB","MBB":"https://stats.ncaa.org/contests/scoreboards?division=1&sport_code=MBB","WBB":"https://stats.ncaa.org/contests/scoreboards?division=1&sport_code=WBB"}
SLUGS={"FBS":"football","FCS":"football","MBB":"mens-basketball","WBB":"womens-basketball"}
# Hockey (DEC-010) is optional: if ESPN fails for hockey, or a hockey record is malformed, that is noted and skipped.
# It must never stop basketball or football from updating. The original four still stop the run on any error, as before.
# No NCAA scoreboard address and no school schedule shortcut are given for hockey: neither has been verified.
TRACKED={**SPORTS,**HOCKEY}
OPTIONAL=frozenset(HOCKEY)
TERMINAL={"STATUS_CANCELED","STATUS_CANCELLED","STATUS_POSTPONED","STATUS_ABANDONED"}
FINAL={"STATUS_FINAL","STATUS_FULL_TIME","STATUS_FINAL_OVERTIME"}
# ESPN's own per-game pages. Only addresses ESPN itself put on the game are kept, and only
# after they pass strict checks (see espn_url); nothing is built or guessed.
ESPN_HOSTS={"www.espn.com","espn.com"}
ESPN_LEAGUE={"FBS":"college-football","FCS":"college-football","MBB":"mens-college-basketball","WBB":"womens-college-basketball","MIH":"mens-college-hockey","WIH":"womens-college-hockey"}
ESPN_REL={"summary":("game_page","game"),"live":("game_page","game"),"boxscore":("box_score","boxscore"),"pbp":("play_by_play","playbyplay")}
ESPN_SLUG=re.compile(r"[^/\\?#\s]{1,200}")  # the cosmetic name part of a game address (can hold non-English letters, e.g. hawaiʻi)
MAX_NOTES=100
# An unfinished game this many days old is no longer chased. After a pause this is what keeps the tracker
# from fetching or showing games played while it was off (no catch-up, no backfill).
RECONCILE_DAYS=7

class IdentityConflict(ValueError):
    """Two reports about the same ESPN game ID disagree. The game is set aside, never merged."""

def directory():
    with (ROOT/"school_directory.csv").open(newline="") as f: rows=list(csv.DictReader(f))
    return index(rows),{r["key"]:r for r in rows}

def school_link(key,rows,group):
    if key not in rows:return None
    r=rows[key]; base="https://"+r["site"]
    u=urlsplit(base)
    if not u.hostname or u.path or u.query or u.fragment or not allowed_url(base,r["site"]):return None
    # Common platform navigation path, NOT a verified game report.
    schedule=base+"/sports/"+SLUGS[group]+"/schedule" if r["platform"] in ("sidearm","sidearm_legacy","wmt") and group in SLUGS else None
    return {"name":r["name"],"website":base,"schedule_shortcut":schedule}

def espn_url(href,league,page,game_id):
    """The address if it is ESPN's https page of this kind for exactly this game, otherwise None."""
    if not isinstance(href,str):return None
    try:
        u=urlsplit(href)
        port=u.port
    except ValueError:return None
    if u.scheme!="https" or u.hostname not in ESPN_HOSTS or u.username or u.password or port not in (None,443) or u.fragment:return None
    parts=u.path.strip("/").split("/")
    if parts[:2]!=[league,page]:return None
    # /<league>/<page>/_/gameId/<id>[/<slug>]
    if parts[2:5]==["_","gameId",game_id] and not u.query and (len(parts)==5 or len(parts)==6 and ESPN_SLUG.fullmatch(parts[5])):return href
    # Live game page: /<league>/game?gameId=<id>
    if page=="game" and len(parts)==2 and u.query=="gameId="+game_id:return href
    return None

def espn_links(event,group,game_id):
    """ESPN's own game page, box score and play-by-play addresses from the scoreboard event."""
    found={}
    links=event.get("links")
    if not isinstance(links,list):return found
    for item in links:
        if not isinstance(item,dict) or not isinstance(item.get("rel"),list):continue
        for rel in item["rel"]:
            if isinstance(rel,str) and rel in ESPN_REL:
                key,page=ESPN_REL[rel]
                if key not in found:
                    url=espn_url(item.get("href"),ESPN_LEAGUE[group],page,game_id)
                    if url:found[key]=url
                break
    return found

def read_overrides(path):
    if not path.exists():return []
    rows=json.loads(path.read_text())
    if not isinstance(rows,list):raise ValueError("Reviewed links must be a list")
    return rows

# DEC-015: playoff games get a short label. ESPN names the round in the game's "notes" ("College Football Playoff First
# Round Game", "College Football Playoff Quarterfinal at the Vrbo Fiesta Bowl", "FCS Championship - Semifinals", ...).
# Only these exact shapes are accepted; any other note (an ordinary bowl, odd wording) simply gets no label.
CFP_NOTE=re.compile(r"College Football Playoff (First Round|Quarterfinal|Semifinal|National Championship)(?: Game)?(?: at the ([A-Za-z0-9][A-Za-z0-9 '&.\-]{0,59}))?")
FCS_NOTE=re.compile(r"FCS Championship(?: - (First Round|Second Round|Quarterfinals|Semifinals))?")
def playoff_label(notes):
    """'College Football Playoff · First Round', 'College Football Playoff · Quarterfinal · Vrbo Fiesta Bowl',
    'FCS Playoff · Semifinals' or 'FCS Playoff · Championship' from ESPN's game notes; None for anything else."""
    if not isinstance(notes,list):return None
    for note in notes:
        head=note.get("headline") if isinstance(note,dict) else None
        if not isinstance(head,str) or len(head)>200:continue
        text=re.sub(r"\s+Presented by\b.*$",""," ".join(head.split()),flags=re.I)
        m=CFP_NOTE.fullmatch(text)
        if m:return "College Football Playoff \u00b7 "+m.group(1)+(" \u00b7 "+m.group(2).strip() if m.group(2) else "")
        m=FCS_NOTE.fullmatch(text)
        if m:return "FCS Playoff \u00b7 "+(m.group(1) or "Championship")
    return None

def from_event(event,group,idx,rows,overrides):
    g=parse_event(event,group)
    if not g:raise ValueError("Malformed game")
    comp=event["competitions"][0]
    sides={s["homeAway"]:s["team"] for s in comp["competitors"]}
    family=TRACKED[group][2]
    g["key"]=family+":"+g["espn_game_id"]
    g["start_utc"]=event["date"]
    g["espn_links"]=espn_links(event,group,g["espn_game_id"])
    rawstatus=event.get("status") or {}
    typ=rawstatus.get("type") or {}
    state=typ.get("state")
    if state not in ("pre","in","post"):raise ValueError("Unknown game state")
    g["state"]=state
    ids={s:clean_id(sides[s].get("id")) for s in ("home","away")}
    if (state=="in" or typ.get("completed") and g["status"] in FINAL) and any(not ids[s] or not sides[s].get("displayName") for s in ids):
        raise ValueError(f"Missing team identity in live/final {group} {g['date_et']} game {g['espn_game_id']}")
    for side in ids:
        if not ids[side]:
            g[side+"_team"]=sides[side].get("displayName") or "TBD"
    g["status_text"]=typ.get("shortDetail") or typ.get("description") or g["status"]
    g["completed"]=bool(typ.get("completed")) and g["status"] in FINAL and state=="post" and g["home_score"] is not None and g["away_score"] is not None
    g["neutral_site"]=bool(comp.get("neutralSite"))
    if group in ("FBS","FCS"):
        label=playoff_label(comp.get("notes"))
        if label:g["playoff"]=label
    if state=="pre":g["home_score"]=g["away_score"]=None
    g["clock"]=rawstatus.get("displayClock") if state=="in" else None
    g["period"]=rawstatus.get("period") if state=="in" else None
    g["team_ids"]=ids
    keys={s:resolve(sides[s],idx) if ids[s] else None for s in ("home","away")}
    g["schools"]={s:school_link(keys[s],rows,group) for s in keys}
    g["school_keys"]=keys
    g["team_names"]={s:sorted({norm(sides[s].get(f)) for f in ("displayName","shortDisplayName","location")} - {""}) for s in sides}
    g["scoreboards"]={group:SCOREBOARDS[group]} if group in SCOREBOARDS else {}
    names={s:{norm(sides[s].get(f)) for f in ("displayName","shortDisplayName","location")} for s in sides}
    g["reports"]=[]
    for r in overrides:
        school=r.get("school")
        if r.get("espn_game_id")!=g["espn_game_id"] or school not in keys.values() or school not in rows:continue
        if r.get("report")!="box_score" or r.get("reviewed") is not True or not identity(g,r,names):continue
        if not allowed_url(r.get("url",""),rows[school]["site"]):continue
        g["reports"].append({"url":r["url"],"school":rows[school]["name"],"side":"home" if school==keys["home"] else "away"})
    g["reports"].sort(key=lambda r:(r["side"]!="home",r["url"]))
    return g

def team_conflict(a,b):
    return any(a.get(s) and b.get(s) and a[s]!=b[s] for s in ("home","away"))

def identity_relation(a,b):
    """How two reports of one game's team IDs relate: same, swapped (home and away reversed), or different."""
    if not team_conflict(a,b):return "same"
    flipped={"home":b.get("away"),"away":b.get("home")}
    if not team_conflict(a,flipped) and any(a.get(s) and flipped.get(s) for s in ("home","away")):return "swapped"
    return "different"

def matchup(g):
    return f"{g.get('away_team')} at {g.get('home_team')}"

def merge_game(g,h):
    if any(g[k]!=h[k] for k in ("date_et","start_utc")):raise IdentityConflict("Conflicting game date or start time "+g["key"])
    relation=identity_relation(g["team_ids"],h["team_ids"])
    if relation=="different":raise IdentityConflict("Conflicting game teams "+g["key"])
    if g["completed"] and h["completed"]:
        other=(h["away_score"],h["home_score"]) if relation=="swapped" else (h["home_score"],h["away_score"])
        if (g["home_score"],g["away_score"])!=other:raise IdentityConflict("Conflicting final scores "+g["key"])
    # Within a poll, prefer final over live, live over scheduled.
    rank=lambda x: (x["completed"],x["state"]=="in",sum(bool(v) for v in x["team_ids"].values()))
    best=dict(max((g,h),key=rank))
    best["sports"]=sorted(set(g["sports"]+h["sports"]))
    best["scoreboards"]={**g["scoreboards"],**h["scoreboards"]}
    best["espn_links"]={**g.get("espn_links",{}),**h.get("espn_links",{})}
    return best

def collect(days,idx,rows,overrides,fetcher=fetch_bytes,groups=None,notes=None):
    """One poll of ESPN. A game whose own reports disagree is set aside and noted; it never stops the run."""
    notes=[] if notes is None else notes
    games={};set_aside=set();wanted={d.isoformat() for d in days};unavailable=set()
    def give_up(group,day,why):
        # Optional sports only: say so once per run and move on.
        if group not in unavailable:
            unavailable.add(group)
            notes.append({"key":group,"kind":"sport_unavailable","detail":f"{group} games could not be updated this time ({why}, {day}); the {group} list may be out of date. Other sports were not affected."})
    for day in sorted(set(days)):
        for group,(sport,groupid,_) in TRACKED.items():
            if groups is not None and group not in groups.get(day,set()):continue
            url=scoreboard_url(sport,groupid,day)
            optional=group in OPTIONAL
            try:
                payload=json.loads(fetcher(url))
            except Exception as exc:
                if optional:
                    give_up(group,day,"ESPN did not answer");continue
                raise RuntimeError(f"Scoreboard request failed: {group} {day}: {exc}") from exc
            if optional and not isinstance(payload,dict):
                give_up(group,day,"ESPN's answer was not understood");continue
            events=payload.get("events")
            if not isinstance(events,list) or len(events)>=500:
                if optional:
                    give_up(group,day,"ESPN's list looked incomplete");continue
                raise ValueError(f"Incomplete scoreboard {group} {day}")
            skipped=0
            for event in events:
                try:
                    g=from_event(event,group,idx,rows,overrides)
                except Exception:
                    if not optional:raise
                    skipped+=1;continue
                if g["date_et"] not in wanted:continue
                key=g["key"]
                if key in set_aside:continue
                try:
                    games[key]=merge_game(games[key],g) if key in games else g
                except IdentityConflict as exc:
                    games.pop(key,None);set_aside.add(key)
                    notes.append({"key":key,"kind":"set_aside","detail":f"ESPN's lists disagree about {matchup(g)}; left out of this update ({exc})."})
            if skipped:
                notes.append({"key":group,"kind":"games_skipped","detail":f"{skipped} {group} game{'s' if skipped!=1 else ''} on {day} left out because ESPN's record for {'them' if skipped!=1 else 'it'} was incomplete."})
    return games

def display_day(now):
    return (now.astimezone(EASTERN)-timedelta(hours=3)).date()

def football_start(day):
    return day-timedelta(days=(day.weekday()-3)%7)

def window_days(group,day):
    if group in ("FBS","FCS"):
        start=football_start(day)
        return {start+timedelta(days=i) for i in range(7)}
    return {day-timedelta(days=1),day,day+timedelta(days=1)}

def requested_days(now,prior):
    day=display_day(now)
    groups={}
    for group in TRACKED:
        for d in window_days(group,day):
            groups.setdefault(d,set()).add(group)
    # Reconcile only previously tracked unresolved games outside normal windows.
    for g in prior.get("current",[]):
        if not g["completed"] and g["status"] not in TERMINAL:
            d=date.fromisoformat(g["date_et"])
            if d<day and (day-d).days<=RECONCILE_DAYS and any(d not in window_days(s,day) for s in g["sports"]):
                groups.setdefault(d,set()).update(g["sports"])
    return groups

# DEC-016: the date of the next game, for a sport with nothing live or scheduled in its window.
# One look per Eastern day, only for a sport that has had games in the last NEXT_ACTIVE_DAYS days (so the
# off-season costs no extra requests), going no further than NEXT_LOOKAHEAD days past the window. It uses the
# same scoreboard requests and the same checks as the normal update. If a look fails for any reason the
# sport simply has no next date this time; it never stops the update and never marks a sport unavailable.
NEXT_LOOKAHEAD=14
NEXT_ACTIVE_DAYS=30

def has_upcoming(group,games):
    return any(group in g["sports"] and not g["completed"] and g["status"] not in TERMINAL for g in games)

def recently_active(group,games,today):
    return any(group in g["sports"] and 0<=(today-date.fromisoformat(g["date_et"])).days<=NEXT_ACTIVE_DAYS for g in games)

def find_next_games(today,current,archive,prior,idx,rows,overrides,fetcher=fetch_bytes):
    out={}
    prior=prior if isinstance(prior,dict) else {}
    for group in TRACKED:
        if has_upcoming(group,current) or not recently_active(group,current+archive,today):continue
        old=prior.get(group)
        if isinstance(old,dict) and old.get("checked_on")==today.isoformat():
            out[group]=old;continue
        start=max(window_days(group,today))+timedelta(days=1)
        try:
            found=None
            for i in range(NEXT_LOOKAHEAD):
                day=start+timedelta(days=i);look=[]
                games=collect([day],idx,rows,overrides,fetcher=fetcher,groups={day:{group}},notes=look)
                if look:raise RuntimeError("scoreboard not fully read")
                if any(not g["completed"] and g["status"] not in TERMINAL for g in games.values()):
                    found=day;break
            out[group]={"date":found.isoformat() if found else None,"checked_on":today.isoformat(),"looked_through":(start+timedelta(days=NEXT_LOOKAHEAD-1)).isoformat()}
        except Exception:
            if isinstance(old,dict):out[group]=old
    return out

def make_feed(games,prior,cutoff,today,now,observations=None,notes=None):
    notes=[] if notes is None else notes
    cutoff=cutoff.isoformat()
    if prior and prior.get("archive_start")!=cutoff:raise ValueError("Archive start cannot change silently")
    archive={g["key"]:g for g in prior.get("archive",[]) if g["completed"] and g["date_et"]>=cutoff}
    previous={g["key"]:g for g in prior.get("current",[])}
    previous.update(archive)
    active={k:g for k,g in previous.items() if not g["completed"] and g["status"] not in TERMINAL}
    stale={k for k,g in active.items() if (today-date.fromisoformat(g["date_et"])).days>RECONCILE_DAYS}
    if stale:
        days=sorted(active[k]["date_et"] for k in stale)
        notes.append({"key":"*","kind":"aged_out","detail":f"{len(stale)} unfinished games dated {days[0]} to {days[-1]} were more than {RECONCILE_DAYS} days old and were removed from the current list; no catch-up was attempted."})
        for k in stale:del active[k]
    for key,g in games.items():
        old=previous.get(key)
        if old:
            # ESPN sometimes reverses home/away (mostly at neutral sites) or corrects a team ID.
            # Neither may stop the run. A finished result is never rewritten; an unfinished game follows ESPN.
            relation=identity_relation(old["team_ids"],g["team_ids"])
            if relation!="same":
                if old["completed"]:
                    notes.append({"key":key,"kind":"kept_final_result","detail":f"ESPN now lists {matchup(g)}; the finished record {matchup(old)} was kept."})
                    g=dict(old)
                elif relation=="swapped":
                    notes.append({"key":key,"kind":"sides_swapped","detail":f"Home and away reversed since the last update ({matchup(old)} is now {matchup(g)}); following ESPN."})
                else:
                    same_names=(old.get("home_team"),old.get("away_team"))==(g.get("home_team"),g.get("away_team"))
                    what=f"ESPN gave a team a new ID but the same name ({matchup(g)})" if same_names else f"ESPN changed the teams ({matchup(old)} is now {matchup(g)})"
                    notes.append({"key":key,"kind":"teams_changed","detail":f"{what} since the last update; following ESPN."})
        if key in archive:
            if old["date_et"]!=g["date_et"]:
                notes.append({"key":key,"kind":"kept_final_result","detail":f"ESPN now dates {matchup(g)} {g['date_et']}; the finished record dated {old['date_et']} was kept."})
                g=dict(old)
            elif not g["completed"]:g=dict(old)
        if old:g["espn_links"]={**old.get("espn_links",{}),**g.get("espn_links",{})}
        # A hockey box score link, once found, stays with the game (the site's weekly page moves on).
        if old and old.get("site_box_score") and not g.get("site_box_score") and old["date_et"]==g["date_et"]:g["site_box_score"]=old["site_box_score"]
        if g["completed"]:
            g["final_seen_at"]=(old.get("final_seen_at") if old else None) or now.isoformat()
        if old and old["date_et"]==g["date_et"] and old["team_ids"]==g["team_ids"]:
            if old.get("discovery"):g["discovery"]=old["discovery"]
            g["reports"]=list({(r.get("kind","box_score"),r["url"]):r for r in old.get("reports",[])+g.get("reports",[])}.values())
        active[key]=g
        if g["completed"] and g["date_et"]>=cutoff:archive[key]=g
    # Archived games remain eligible for optional enrichment even after display rollover.
    pool={**active,**archive}
    # Disallow ambiguous same-day matchups when a reviewed observation lacks a unique event ID.
    eligible=[r for r in (observations or []) if r.get("espn_game_id") or sum(match(g,r,r.get("kind")) for g in pool.values())==1]
    for g in pool.values():
        if g["date_et"]>=cutoff:
            apply_links(g,eligible,now)
    current=[]
    for g in pool.values():
        d=date.fromisoformat(g["date_et"])
        if any(d in window_days(s,today) for s in g["sports"]) or (not g["completed"] and g["status"] not in TERMINAL and d<today):
            current.append(g)
    order=lambda g:(g["date_et"],g["start_utc"],g["key"])
    return {"archive_start":cutoff,"updated_at":now.isoformat(),"current":sorted(current,key=order),"archive":sorted(archive.values(),key=order,reverse=True),"scoreboards":SCOREBOARDS,"unavailable_sports":sorted({n["key"] for n in notes if n.get("kind")=="sport_unavailable"}),"display_day":today.isoformat(),"optional_discovery_source":"reviewed_links_only","identity_notes":notes[:MAX_NOTES]}

def write_feed(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
        tmp=Path(f.name);json.dump(data,f,ensure_ascii=False,separators=(",",":"));f.write("\n")
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive-start",type=date.fromisoformat)
    p.add_argument("--observations",type=Path,default=ROOT.parent/"reviewed_game_links.json")
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    now=datetime.now(timezone.utc);today=display_day(now)
    prior=json.loads(a.output.read_text()) if a.output.exists() else {}
    cutoff=a.archive_start or (date.fromisoformat(prior["archive_start"]) if prior else now.astimezone(EASTERN).date())
    if cutoff>now.astimezone(EASTERN).date():raise ValueError("Archive start is in the future")
    if not prior and cutoff!=now.astimezone(EASTERN).date():raise ValueError("New archive starts today; no historical backfill")
    idx,rows=directory()
    groups=requested_days(now,prior)
    notes=[]
    games=collect(sorted(groups),idx,rows,read_overrides(ROOT.parent/"reviewed_reports.json"),groups=groups,notes=notes)
    # Older dates outside display windows are only for resolving tracked games, not backfills.
    known={g["key"] for g in prior.get("current",[])+prior.get("archive",[])}
    games={k:g for k,g in games.items() if k in known or any(date.fromisoformat(g["date_et"]) in window_days(s,today) for s in g["sports"])}
    site=attach_site_links(games,prior,now,notes)
    data=make_feed(games,prior,cutoff,today,now,read_overrides(a.observations),notes)
    data["hockey_site"]={"checked_at":now.isoformat(),"paused_until":site["paused_until"],"requests":site["requests"]}
    try:data["next_games"]=find_next_games(today,data["current"],data["archive"],prior.get("next_games"),idx,rows,read_overrides(ROOT.parent/"reviewed_reports.json"))
    except Exception:data["next_games"]=prior.get("next_games") if isinstance(prior.get("next_games"),dict) else {}
    print("HOCKEY SITE LINKS",json.dumps({**site,"games_with_link":sum(bool(g.get("site_box_score")) for g in data["current"])}),flush=True)
    for n in data["identity_notes"]:print("IDENTITY NOTE",json.dumps(n),flush=True)
    if "university_discovery" in prior:
        data["university_discovery"]=prior["university_discovery"]
    write_feed(a.output,data)
    print("TRACKER",json.dumps({"today":today.isoformat(),"current":len(data["current"]),"archive":len(data["archive"]),"schedule_shortcuts":sum(any(s and s["schedule_shortcut"] for s in g["schools"].values()) for g in data["current"]),"reviewed_reports":sum(bool(g["reports"]) for g in data["current"]),"source":"ESPN and reviewed link observations","display_day":today.isoformat(),"optional_discovery_source":data["optional_discovery_source"],"game_centers":sum(any(r.get("kind")=="game_center" for r in g["reports"]) for g in data["current"]),"identity_notes":len(data["identity_notes"]),"espn_links":{k:sum(k in g.get("espn_links",{}) for g in data["current"]) for k in ("game_page","box_score","play_by_play")}}))
if __name__=="__main__":main()
