"""Hämtar färsk NHL-data vid bygget: tabell, form och schema för alla 32 lag,
samt målfakta (måltorka, senaste mål, gamla lagkamrater) för spelarna i den valda matchen.

Används av build.py. Allt här är frivilligt: fel eller blockerat nät ger None, aldrig ett krascht bygge.
"""
import json, re, time, unicodedata, datetime, urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

API = "https://api-web.nhle.com/v1/"
SE = ZoneInfo("Europe/Stockholm")
NAME2ABBR = {"Anaheim": "ANA", "Boston": "BOS", "Buffalo": "BUF", "Calgary": "CGY", "Carolina": "CAR", "Chicago": "CHI",
             "Colorado": "COL", "Columbus": "CBJ", "Dallas": "DAL", "Detroit": "DET", "Edmonton": "EDM", "Florida": "FLA",
             "LA Kings": "LAK", "Los Angeles": "LAK", "Minnesota": "MIN", "Montreal": "MTL", "Montréal": "MTL",
             "Nashville": "NSH", "New Jersey": "NJD", "New York Islanders": "NYI", "NY Islanders": "NYI",
             "New York Rangers": "NYR", "NY Rangers": "NYR", "Ottawa": "OTT", "Philadelphia": "PHI", "Pittsburgh": "PIT",
             "San Jose": "SJS", "Seattle": "SEA", "St. Louis": "STL", "Tampa": "TBL", "Tampa Bay": "TBL", "Toronto": "TOR",
             "Utah": "UTA", "Vancouver": "VAN", "Vegas": "VGK", "Washington": "WSH", "Winnipeg": "WPG"}
RECENT_GOALS = 3      # antal senaste målmatcher med videoklipp per spelare
SEASONS_BACK = 4      # så långt bakåt vi letar efter senaste målet match för match
DEADLINE = 240        # sekunder; därefter ger vi upp och bygger utan NHL-data

_t0 = time.time()

def get(path, tries=2):
    if time.time() - _t0 > DEADLINE:
        raise TimeoutError("NHL-hämtningen tog för lång tid")
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(API + path, headers={"User-Agent": "Mozilla/5.0 (nhl-prep build)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1 + i)
    raise last

def pmap(fn, items, workers=8):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))

def fold(n):
    n = "".join(c for c in unicodedata.normalize("NFKD", n or "") if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z ]", "", n).strip()

def season_label(s):
    s = str(s)
    return f"{s[:4]}/{s[6:]}" if len(s) == 8 else s

def se_date(iso):
    """'2026-12-14' -> '14 dec'"""
    try:
        d = datetime.date.fromisoformat(iso[:10])
    except Exception:  # noqa: BLE001
        return iso
    return f"{d.day} {['jan','feb','mar','apr','maj','jun','jul','aug','sep','okt','nov','dec'][d.month-1]}"

# ---------------- Tabell, form, schema ----------------

def standings():
    rows = get("standings/now")["standings"]
    out = {}
    for r in rows:
        ab = r["teamAbbrev"]["default"]
        out[ab] = {
            "abbr": ab, "name": r["teamName"]["default"], "place": r["placeName"]["default"],
            "conf": r.get("conferenceName", ""), "div": r.get("divisionName", ""),
            "divRank": r.get("divisionSequence"), "confRank": r.get("conferenceSequence"),
            "leagueRank": r.get("leagueSequence"), "wild": r.get("wildcardSequence"),
            "gp": r["gamesPlayed"], "w": r["wins"], "l": r["losses"], "otl": r["otLosses"], "pts": r["points"],
            "ptsPct": round(r.get("pointPctg") or 0, 3), "rw": r.get("regulationWins"),
            "gf": r["goalFor"], "ga": r["goalAgainst"], "gd": r["goalDifferential"],
            "l10": f'{r["l10Wins"]}-{r["l10Losses"]}-{r["l10OtLosses"]}', "l10pts": r.get("l10Points"),
            "home": f'{r["homeWins"]}-{r["homeLosses"]}-{r["homeOtLosses"]}',
            "road": f'{r["roadWins"]}-{r["roadLosses"]}-{r["roadOtLosses"]}',
            "streak": f'{r.get("streakCode") or ""}{r.get("streakCount") or ""}',
        }
    return out

def schedule(ab):
    games = get(f"club-schedule-season/{ab}/now")["games"]
    played, upcoming = [], []
    for g in games:
        if g.get("gameType") not in (2, 3):
            continue
        home = g["homeTeam"]["abbrev"] == ab
        me, op = (g["homeTeam"], g["awayTeam"]) if home else (g["awayTeam"], g["homeTeam"])
        start = g.get("startTimeUTC", "")
        try:
            loc = datetime.datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(SE)
            se_time = loc.strftime("%Y-%m-%d %H:%M")
        except Exception:  # noqa: BLE001
            se_time = ""
        item = {"id": g["id"], "start": start, "date": g["gameDate"], "se": se_time, "opp": op["abbrev"], "ha": "H" if home else "B",
                "type": g["gameType"]}
        if g.get("gameState") in ("FINAL", "OFF"):
            last = (g.get("gameOutcome") or {}).get("lastPeriodType", "REG")
            gf, ga = me.get("score"), op.get("score")
            if gf is None or ga is None:
                continue
            item.update({"gf": gf, "ga": ga, "res": "V" if gf > ga else ("F" if last == "REG" else "FÖ"),
                         "ot": "" if last == "REG" else ("SO" if last == "SO" else "ÖT")})
            played.append(item)
        else:
            upcoming.append(item)
    return {"last": played[-10:][::-1], "next": upcoming[:6]}

# ---------------- Målfakta för matchens spelare ----------------

def roster(ab):
    r = get(f"roster/{ab}/current")
    out = []
    for grp, pos in (("forwards", "F"), ("defensemen", "D"), ("goalies", "G")):
        for p in r.get(grp, []):
            out.append({"id": p["id"], "no": str(p.get("sweaterNumber") or ""), "pos": pos,
                        "name": f'{p["firstName"]["default"]} {p["lastName"]["default"]}'})
    return out

def game_log(pid, season, gtype):
    try:
        return get(f"player/{pid}/game-log/{season}/{gtype}").get("gameLog", [])
    except Exception:  # noqa: BLE001
        return []

def stints(landing):
    """Alla lag spelaren varit i: [(säsong, liga, lag)] – grunden för 'gammal lagkamrat'."""
    out = []
    for s in landing.get("seasonTotals", []):
        if not s.get("gamesPlayed"):
            continue
        team = (s.get("teamName") or {}).get("default", "")
        if team:
            out.append((s["season"], s.get("leagueAbbrev", ""), team))
    return sorted(set(out))

def player_facts(p, team_ab):
    landing = get(f"player/{p['id']}/landing")
    out = {"id": p["id"], "no": p["no"], "name": p["name"], "pos": p["pos"], "team": team_ab,
           "stints": stints(landing)}
    if p["pos"] == "G":
        return out
    seasons = [s for s in landing.get("seasonTotals", []) if s.get("leagueAbbrev") == "NHL" and s.get("gameTypeId") in (2, 3)]
    nhl_seasons = sorted({s["season"] for s in seasons}, reverse=True)
    cur = nhl_seasons[0] if nhl_seasons else None
    # årets mål (grundserie)
    out["seasonGoals"] = sum(s.get("goals", 0) for s in seasons if s["season"] == cur and s["gameTypeId"] == 2) if cur else 0
    out["seasonGp"] = sum(s.get("gamesPlayed", 0) for s in seasons if s["season"] == cur and s["gameTypeId"] == 2) if cur else 0
    out["careerGoals"] = ((landing.get("careerTotals") or {}).get("regularSeason") or {}).get("goals")
    # gå bakåt match för match tills vi hittar ett mål
    since, last, recent = 0, None, []
    for season in nhl_seasons[:SEASONS_BACK]:
        logs = []
        for gtype in (3, 2):  # slutspel kommer efter grundserien i en säsong
            if any(s["season"] == season and s["gameTypeId"] == gtype for s in seasons):
                logs += [dict(g, _type=gtype) for g in game_log(p["id"], season, gtype)]
        logs.sort(key=lambda g: g.get("gameDate", ""), reverse=True)
        for g in logs:
            if g.get("goals", 0) > 0:
                if last is None:
                    last = g
                recent.append(g)
                if len(recent) >= RECENT_GOALS:
                    break
            elif last is None:
                since += 1
        if last:
            last = {"date": last["gameDate"], "dateSv": se_date(last["gameDate"]), "season": season_label(season),
                    "opp": last.get("opponentAbbrev", ""), "ha": "H" if last.get("homeRoadFlag") == "H" else "B",
                    "goals": last.get("goals", 1), "playoff": last["_type"] == 3, "team": last.get("teamAbbrev", "")}
            break
    out["since"] = since
    out["last"] = last
    # Senaste målmatcherna (för videoklipp); klippen läggs till i match_facts
    out["recent"] = [{"gid": g.get("gameId"), "date": g["gameDate"], "dateSv": se_date(g["gameDate"]),
                      "opp": g.get("opponentAbbrev", ""), "ha": "H" if g.get("homeRoadFlag") == "H" else "B",
                      "goals": g.get("goals", 1), "playoff": g["_type"] == 3} for g in recent if g.get("gameId")]
    if not last:
        older = [s for s in seasons if s.get("goals", 0) > 0 and s["season"] not in nhl_seasons[:SEASONS_BACK]]
        out["lastSeasonWithGoal"] = season_label(max(s["season"] for s in older)) if older else ""
        out["searched"] = f"{season_label(nhl_seasons[min(len(nhl_seasons), SEASONS_BACK)-1])}–" if nhl_seasons else ""
    # de senaste 10 matcherna (mål per match) för formkurva
    recent = sorted(game_log(p["id"], cur, 2), key=lambda g: g.get("gameDate", ""), reverse=True)[:10] if cur else []
    out["last10"] = [g.get("goals", 0) for g in recent]
    out["last10pts"] = sum(g.get("points", 0) for g in recent)
    return out

def add_clips(facts):
    """Hämtar matchsammanfattningen för varje målmatch och kopplar NHL:s videoklipp till spelarens mål."""
    gids = sorted({r["gid"] for f in facts for r in f.get("recent", [])})
    def summary(gid):
        try:
            d = get(f"gamecenter/{gid}/landing")
        except Exception:  # noqa: BLE001
            return gid, {}
        clips = {}
        for per in (d.get("summary") or {}).get("scoring", []):
            for gl in per.get("goals", []):
                if gl.get("highlightClip"):
                    clips.setdefault(gl.get("playerId"), []).append(gl["highlightClip"])
        return gid, clips
    by_game = dict(pmap(summary, gids))
    for f in facts:
        for r in f.get("recent", []):
            r["clips"] = by_game.get(r["gid"], {}).get(f["id"], [])

def teammate_links(a, b):
    """Gemensamma lag (samma säsong, liga och lag) för två spelare, sammanslagna till perioder."""
    common = sorted(set(a["stints"]) & set(b["stints"]))
    groups = {}
    for season, league, team in common:
        groups.setdefault((league, team), []).append(season)
    out = []
    for (league, team), seasons in groups.items():
        seasons.sort()
        first, last = season_label(seasons[0]), season_label(seasons[-1])
        out.append({"team": team, "league": league, "seasons": first if first == last else f"{first}–{last}",
                    "n": len(seasons), "end": seasons[-1]})
    out.sort(key=lambda x: -x["end"])
    return out

def match_facts(home_ab, away_ab):
    rosters = {"H": roster(home_ab), "B": roster(away_ab)}
    todo = [(side, p, home_ab if side == "H" else away_ab) for side in ("H", "B") for p in rosters[side]]
    def one(t):
        side, p, ab = t
        try:
            f = player_facts(p, ab)
            f["side"] = side
            return f
        except Exception:  # noqa: BLE001
            return None
    facts = [f for f in pmap(one, todo) if f]
    # Lagens fullständiga NHL-namn (t.ex. "Chicago Blackhawks"), för "mål mot gamla klubben"
    club = {}
    for side in ("H", "B"):
        cnt = {}
        for f in facts:
            if f["side"] == side and f["stints"]:
                last = max(f["stints"])
                if last[1] == "NHL":
                    cnt[last[2]] = cnt.get(last[2], 0) + 1
        club[side] = max(cnt, key=cnt.get) if cnt else ""
    add_clips(facts)
    players = {}
    for f in facts:
        opp = [o for o in facts if o["side"] != f["side"]]
        links = []
        for o in opp:
            tl = teammate_links(f, o)
            if tl:
                links.append({"no": o["no"], "name": o["name"], "pos": o["pos"], "with": tl})
        links.sort(key=lambda x: (x["pos"] != "G", -x["with"][0]["end"]))
        f["mates"] = links
        oc = club["B" if f["side"] == "H" else "H"]
        ex = sorted(x[0] for x in f["stints"] if x[1] == "NHL" and x[2] == oc)
        if ex:
            a, b = season_label(ex[0]), season_label(ex[-1])
            f["exClub"] = {"team": oc, "seasons": a if a == b else f"{a}–{b}", "n": len(ex)}
        players[f"{f['side']}{f['no']}"] = f
    for f in facts:
        f.pop("stints", None)
    return {"players": players, "home": home_ab, "away": away_ab}

# ---------------- Ingång ----------------

def abbr_for(name, facts_abbr=""):
    if facts_abbr and len(facts_abbr) == 3:
        return facts_abbr.upper()
    if name in NAME2ABBR:
        return NAME2ABBR[name]
    for k, v in NAME2ABBR.items():
        if fold(k) == fold(name) or fold(name).startswith(fold(k)):
            return v
    return ""

def fetch(home_name, away_name, home_facts_abbr="", away_facts_abbr=""):
    """Returnerar (data, fel). data är None om inget gick att hämta."""
    errors = []
    out = {"fetched": datetime.datetime.now(SE).strftime("%Y-%m-%d %H:%M")}
    try:
        out["standings"] = standings()
    except Exception as e:  # noqa: BLE001
        return None, [f"Tabell: {e}"]
    teams = sorted(out["standings"])
    def sch(ab):
        try:
            return ab, schedule(ab)
        except Exception as e:  # noqa: BLE001
            errors.append(f"Schema {ab}: {e}")
            return ab, None
    out["schedule"] = {ab: s for ab, s in pmap(sch, teams) if s}
    h, b = abbr_for(home_name, home_facts_abbr), abbr_for(away_name, away_facts_abbr)
    if h and b:
        try:
            out["match"] = match_facts(h, b)
        except Exception as e:  # noqa: BLE001
            errors.append(f"Målfakta: {e}")
    else:
        errors.append(f"Hittade inte lagförkortning för {home_name if not h else away_name}")
    return out, errors

if __name__ == "__main__":
    import sys
    d, err = fetch(sys.argv[1], sys.argv[2])
    print(json.dumps(d, ensure_ascii=False, indent=1)[:6000])
    print("FEL:", err, f"{time.time()-_t0:.0f}s")
