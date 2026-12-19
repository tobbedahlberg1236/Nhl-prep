"""Gemensam NHL-statistik för både sidan och Excel-arket.

Körs av GitHub-roboten:  python3 -I kit/nhlstats.py stats
Skriver stats/spelare.json, malvakter.json och lagstats.json med samma kolumner som Excel-frågorna
NHL_Spelare, NHL_Malvakter och NHL_Lagstats. Allt kommer från api-web.nhle.com.
Går något fel skrivs ingenting: de senaste fungerande siffrorna ligger kvar.
"""
import json, os, sys, time, datetime, urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api-web.nhle.com/v1/"
MAX_AGE = 3 * 3600     # hämta om minst var tredje timme, även utan nya matcher
PPP_DEADLINE = 300     # sekunder för powerplaypoängen; resten tas vid nästa körning

# Spelare som heter annorlunda i NHL:s trupplistor än i statistiken som arket är byggt för (id -> arkets namn)
NAMES = {
    "8482691": "Aatu Raty",
    "8479423": "Alexander Nylander",
    "8477919": "Freddy Gaudreau",
    "8482765": "Isak Rosén",
    "8478136": "Jacob Middleton",
    "8479705": "Jeff Viel",
    "8483476": "Jonathan Lekkerimaki",
    "8479976": "Juuso Valimaki",
    "8482447": "Leevi Merilainen",
    "8476822": "Lucas Glendening",
    "8484958": "Maksim Tsyplakov",
    "8480796": "Martin Fehervary",
    "8481720": "Nicholas Abruzzese",
    "8478104": "Samuel Blais",
    "8478840": "William Borgen",
}

def get(path, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(API + path, headers={"User-Agent": "Mozilla/5.0 (nhl-prep build)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 + 3 * i)

def pmap(fn, items, workers=4):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))

def read(d, name, default):
    try:
        with open(os.path.join(d, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default

def write(d, name, obj, rows=False):
    txt = ("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in obj) + "\n]\n") if rows \
        else json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n"
    tmp = os.path.join(d, name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(txt)
    os.replace(tmp, os.path.join(d, name))

def season():
    t = datetime.date.today()
    y = t.year - (1 if t.month < 8 else 0)
    return f"{y}{y + 1}"

def full_name(p):
    return NAMES.get(str(p["playerId"])) or f'{p["firstName"]["default"]} {p["lastName"]["default"]}'

def landing(pid):
    """(powerplaypoäng, nuvarande lag)"""
    d = get(f"player/{pid}/landing", 2)
    cur = ((d.get("featuredStats") or {}).get("regularSeason") or {}).get("subSeason") or {}
    ok = str((d.get("featuredStats") or {}).get("season", "")) == season()
    return (cur.get("powerPlayPoints") if ok else None), d.get("currentTeamAbbrev", "")

def main(out):
    os.makedirs(out, exist_ok=True)
    info, se = read(out, "info.json", {}), season()
    st = get("standings/now")["standings"]
    sig = se + ":" + str(sum(t["gamesPlayed"] for t in st))
    if info.get("sig") == sig and not info.get("kvar") and time.time() - info.get("ts", 0) < MAX_AGE:
        print("Statistiken är redan färsk:", info.get("hamtad"))
        return
    gp = {t["teamAbbrev"]["default"]: t["gamesPlayed"] for t in st}
    club = dict(zip(gp, pmap(lambda ab: get(f"club-stats/{ab}/{se}/2"), gp)))

    sk, go = {}, {}
    for ab, d in club.items():
        for p in d.get("skaters", []):
            x = sk.setdefault(p["playerId"], {"lag": [], "p": p, **dict.fromkeys(("GP", "G", "A", "PTS", "+/-", "PIM", "PPG", "GWG", "SOG"), 0)})
            x["lag"].append(ab)
            for k, src in (("GP", "gamesPlayed"), ("G", "goals"), ("A", "assists"), ("PTS", "points"), ("+/-", "plusMinus"),
                           ("PIM", "penaltyMinutes"), ("PPG", "powerPlayGoals"), ("GWG", "gameWinningGoals"), ("SOG", "shots")):
                x[k] += p.get(src) or 0
        for p in d.get("goalies", []):
            x = go.setdefault(p["playerId"], {"lag": [], "p": p, **dict.fromkeys(("GP", "W", "L", "OTL", "SO", "sv", "sa", "ga", "toi"), 0)})
            x["lag"].append(ab)
            for k, src in (("GP", "gamesPlayed"), ("W", "wins"), ("L", "losses"), ("OTL", "overtimeLosses"), ("SO", "shutouts"),
                           ("sv", "saves"), ("sa", "shotsAgainst"), ("ga", "goalsAgainst"), ("toi", "timeOnIce")):
                x[k] += p.get(src) or 0
    tot = sum(x["GP"] for x in sk.values())
    if len(gp) != 32 or len(sk) < 100 or (info.get("sasong") == se and tot < 0.97 * info.get("tot", 0)):
        raise RuntimeError(f"orimligt svar från NHL ({len(gp)} lag, {len(sk)} utespelare) – behåller de gamla siffrorna")

    # Powerplaypoäng finns bara på spelarens egen sida: hämta bara dem som fått nya poäng sedan sist
    old = read(out, "ppp.json", {}) if info.get("sasong") == se else {}
    ppp = {str(i): old[str(i)] for i in sk if str(i) in old}
    need = [i for i, x in sk.items() if (x["PTS"] and (ppp.get(str(i)) or [None])[0] != x["PTS"]) or len(x["lag"]) > 1]
    t0 = time.time()
    def one(i):
        if time.time() - t0 > PPP_DEADLINE:
            return i, None
        try:
            return i, landing(i)
        except Exception:  # noqa: BLE001
            return i, None
    missing = 0
    for i, r in pmap(one, need):
        if not r or r[0] is None:
            missing += 1
            continue
        ppp[str(i)] = [sk[i]["PTS"], r[0]]
        if r[1] in sk[i]["lag"]:     # nuvarande lag sist
            sk[i]["lag"] = [a for a in sk[i]["lag"] if a != r[1]] + [r[1]]

    players = [{"Player": full_name(x["p"]), "Lag": ",".join(x["lag"]), "Pos": x["p"]["positionCode"], "GP": x["GP"], "G": x["G"],
                "A": x["A"], "PTS": x["PTS"], "+/-": x["+/-"], "PIM": x["PIM"], "PPG": x["PPG"],
                "PPP": 0 if not x["PTS"] else (ppp.get(str(i)) or [0, None])[1], "GWG": x["GWG"], "SOG": x["SOG"]}
               for i, x in sorted(sk.items(), key=lambda t: (-t[1]["PTS"], t[0]))]
    goalies = [{"Player": full_name(x["p"]), "Lag": ",".join(x["lag"]), "GP": x["GP"], "W": x["W"], "L": x["L"], "OTL": x["OTL"],
                "SV%": round(x["sv"] / x["sa"], 5) if x["sa"] else None,
                "GAA": round(x["ga"] * 3600 / x["toi"], 5) if x["toi"] else None, "SO": x["SO"]}
               for i, x in sorted(go.items(), key=lambda t: (-t[1]["W"], t[0]))]

    # Lagstatistik: NHL visar säsongens PP, BP och tekningar inför varje lags nästa match
    nxt, day = {}, "now"
    for _ in range(5):
        wk = get(f"schedule/{day}")
        for d in wk.get("gameWeek", []):
            for g in d["games"]:
                if g.get("gameState") in ("FUT", "PRE") and g.get("gameType") == 2:
                    for side in ("homeTeam", "awayTeam"):
                        nxt.setdefault(g[side]["abbrev"], (g["id"], side, g[side]["id"]))
        day = wk.get("nextStartDate")
        if set(gp) <= set(nxt) or not day:
            break
    ids = sorted({v[0] for v in nxt.values()})
    def rail(i):
        try:
            return i, get(f"gamecenter/{i}/right-rail").get("teamSeasonStats") or {}
        except Exception:  # noqa: BLE001
            return i, {}
    rails = dict(pmap(rail, ids))
    stand = {t["teamAbbrev"]["default"]: t for t in st}
    names = {t["teamAbbrev"]["default"]: t["teamName"]["default"] for t in st}
    prev = {t["Lag"]: t for t in read(out, "lagstats.json", [])}
    teams = []
    for ab in sorted(gp):
        gid, side, tid = nxt.get(ab, (0, "", 0))
        r = rails.get(gid) or {}
        t = r.get(side) if r.get("contextLabel") == "regular_season" and str(r.get("contextSeason")) == se else None
        if t and gp[ab]:
            c, q, n = club[ab], stand[ab], gp[ab]
            # Tabellens mål räknar med straffläggningar; statistiken gör det inte. Mål i tom kasse är också skott emot.
            gf, ga = q["goalFor"] - q.get("shootoutWins", 0), q["goalAgainst"] - q.get("shootoutLosses", 0)
            sa = sum((p.get("shotsAgainst") or 0) - (p.get("goalsAgainst") or 0) for p in c["goalies"]) + ga
            teams.append({"Lag": names[ab], "LagId": tid, "PP%": t.get("ppPctg"), "BP%": t.get("pkPctg"),
                          "Skott/m": round(sum(p.get("shots") or 0 for p in c["skaters"]) / n, 5),
                          "SkottEmot/m": round(sa / n, 5),
                          "Tekning%": t.get("faceoffWinningPctg"), "GM/m": round(gf / n, 5), "IM/m": round(ga / n, 5)})
        elif names[ab] in prev:
            teams.append(prev[names[ab]])

    write(out, "spelare.json", players, True)
    write(out, "malvakter.json", goalies, True)
    if teams:
        write(out, "lagstats.json", teams, True)
    write(out, "ppp.json", ppp)
    now = datetime.datetime.now(datetime.timezone.utc)
    write(out, "info.json", {"hamtad": now.isoformat(timespec="minutes"), "ts": int(time.time()), "sig": sig, "sasong": se,
                             "tot": tot, "kvar": missing, "spelare": len(players), "malvakter": len(goalies), "lag": len(teams)})
    print(f"Statistik: {len(players)} utespelare, {len(goalies)} målvakter, {len(teams)} lag, {len(need)} PPP-hämtningar, {missing} kvar")

# ---------------- Läses av build.py ----------------

def load():
    """(utespelare, målvakter, lag, info) från ./stats, annars från webbplatsen."""
    files = ("spelare.json", "malvakter.json", "lagstats.json", "info.json")
    d = os.environ.get("NHL_STATS") or os.path.join(os.getcwd(), "stats")
    if os.path.exists(os.path.join(d, "spelare.json")):
        return tuple(read(d, f, [] if f != "info.json" else {}) for f in files)
    out = []
    for f in files:
        req = urllib.request.Request("https://nhl.dahlbergfrilans.com/stats/" + f, headers={"User-Agent": "Mozilla/5.0 (nhl-prep build)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            out.append(json.load(r))
    return tuple(out)

if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "stats")
    except Exception as e:  # noqa: BLE001
        print(f"Statistiken uppdaterades inte: {type(e).__name__}: {e}")
