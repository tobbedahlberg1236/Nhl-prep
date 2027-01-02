#!/usr/bin/env python3
"""Läser NHL-förberedelsearket och bygger index.html för kommenteringssidan.
Användning: python3 -I build.py <arket.xlsx> <mall.html> <ut.html>
"""
import sys, re, json, datetime, warnings, unicodedata
import openpyxl
from zoneinfo import ZoneInfo

warnings.filterwarnings("ignore")
src, tpl, out = sys.argv[1], sys.argv[2], sys.argv[3]
wb = openpyxl.load_workbook(src, data_only=True)

def s(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()

COUNTRY = {
    "Sweden": "SE", "Finland": "FI", "USA": "US", "Canada": "CA", "Russia": "RU",
    "Czechia": "CZ", "Czech Republic": "CZ", "Slovakia": "SK", "Switzerland": "CH",
    "Germany": "DE", "Denmark": "DK", "Norway": "NO", "Latvia": "LV", "Belarus": "BY",
    "Austria": "AT", "France": "FR", "Slovenia": "SI", "Kazakhstan": "KZ",
    "Ukraine": "UA", "Netherlands": "NL", "Great Britain": "GB", "UK": "GB",
    "Australia": "AU", "Italy": "IT", "Poland": "PL", "Hungary": "HU", "Japan": "JP",
    "Portugal": "PT", "Lithuania": "LT", "Estonia": "EE", "Jamaica": "JM",
}

def flag_from_ep(txt):
    m = re.findall(r"([A-Z][A-Za-z .]+?) flag", txt or "")
    return COUNTRY.get(m[0].strip(), "") if m else ""

def flag_from_hr(txt):
    m = re.match(r"([a-z]{2})\s", txt or "")
    if not m or m.group(1) == "su":
        return ""
    return m.group(1).upper()

def team_flags(team):
    """nummer -> ISO-landskod, från lagfliken (EliteProspects först, Hockey-Reference som reserv)."""
    flags = {}
    if team not in wb.sheetnames:
        return flags
    ws = wb[team]
    # Kolumnerna hittas via rubrikerna på rad 2 (de flyttar när kolumner läggs till i lagbladet):
    # EliteProspects "Nr" + "Nat" (förr AK/AL), Hockey-Reference "No." + "Birth" (förr BA/BC)
    hdr = [s(ws.cell(2, c).value).strip() for c in range(1, ws.max_column + 1)]
    def pair(a, b, default):
        for i in range(len(hdr) - 1):
            if hdr[i] == a and hdr[i + 1] == b:
                return i + 1, i + 2
        return default
    ep_c = pair("Nr", "Nat", (37, 38))
    hr_c = pair("No.", "Player", None)
    hr_c = (hr_c[0], hr_c[0] + 2) if hr_c else (51, 53)
    for r in range(3, ws.max_row + 1):
        hr_no, hr_nat = s(ws.cell(r, hr_c[0]).value), s(ws.cell(r, hr_c[1]).value)
        if hr_no.isdigit() and flag_from_hr(hr_nat):
            flags.setdefault(hr_no, flag_from_hr(hr_nat))
    for r in range(3, ws.max_row + 1):
        ep_no, ep_nat = s(ws.cell(r, ep_c[0]).value).lstrip("#"), s(ws.cell(r, ep_c[1]).value)
        if ep_no.isdigit() and flag_from_ep(ep_nat):
            flags[ep_no] = flag_from_ep(ep_nat)
    return flags

def team_facts(team):
    ws = wb["Lagfakta"]
    hdr = {s(ws.cell(3, c).value): c for c in range(1, ws.max_column + 1)}
    for r in range(4, ws.max_row + 1):
        if s(ws.cell(r, 1).value) == team:
            g = lambda k: s(ws.cell(r, hdr[k]).value) if k in hdr else ""
            return {
                "abbr": g("Förk"), "bullets": g("Bullets"), "injuries": g("Frånvaro/skador"),
                "form": g("Form & spel"), "playerBullets": g("Bullets spelare"),
                "table": g("Tabell (auto)"), "l10": g("Form L10 (auto)"),
                "homeAway": g("Hemma/borta (auto)"), "special": g("PP/BP (auto)"),
                "coach": g("Tränare"), "assistants": g("Assisterande"),
                "goalieCoach": g("Målvaktstränare"), "gm": g("General Manager"),
                "captain": g("Kapten (auto)") or g("Kapten"), "in": g("Truppförändring in"), "out": g("Truppförändring ut"),
                "history": g("Klubbens historia"), "titles": g("Titlar"), "retired": g("Pensionerade tröjor"),
            }
    return {}

# --- Match och läge (LIVE) ---
live = wb["LIVE"]
home, away = s(live["B2"].value), s(live["B3"].value)
standing = {"H": s(live["B4"].value), "B": s(live["B5"].value)}

# --- Spelarkort (LIVE-kort) ---
FIELDS = ["Sänd", "Kan hända", "Statistik", "Aktuellt", "Denna säsong", "Tillfälligt",
          "Karriär", "Meriter", "Bakgrund", "Sagt om", "Familj"]
kort = wb["LIVE-kort"]
cards = {}
r = 1
while r <= kort.max_row:
    a = s(kort.cell(r, 1).value)
    no = s(kort.cell(r, 3).value)
    if re.match(r"^[HB] (K\d|B\d|MV)$", a) and no:
        side = a[0]
        head = s(kort.cell(r, 2).value)
        lines = head.split("\n")
        m = re.match(r"#(\d+)\s+(.*?)\s*(?:\[(.*?)\])?\s*$", lines[0])
        card = {"no": no, "nameCaps": m.group(2) if m else lines[0],
                "pron": (m.group(3) or "") if m else "", "meta": " ".join(lines[1:]).strip(),
                "fields": {}}
        rr = r + 1
        while rr <= kort.max_row and s(kort.cell(rr, 1).value) in FIELDS:
            card["fields"][s(kort.cell(rr, 1).value)] = s(kort.cell(rr, 2).value)
            rr += 1
        cards[f"{side}{no}"] = card
        r = rr
    else:
        r += 1

# --- Uppställning ---
up = wb["Uppställning"]
def sheet_stats(team):
    """nummer -> årets statistik från lagbladet (M–P: GP, G, A, TP), används när Uppställning bara har fjolårssiffror."""
    out = {}
    if team not in wb.sheetnames:
        return out
    ws = wb[team]
    for r in range(3, ws.max_row + 1):
        no = ws.cell(r, 1).value
        if not isinstance(no, (int, float)) or not ws.cell(r, 2).value:
            continue
        gp, g, a, tp = (ws.cell(r, c).value for c in (13, 14, 15, 16))
        if not isinstance(gp, (int, float)) or gp <= 0:
            continue
        if s(ws.cell(r, 4).value).strip("() ").startswith("G"):
            out[s(no)] = f"{s(gp)} m i år"
        else:
            out[s(no)] = f"{s(gp)} m: {s(g) or 0}+{s(a) or 0}={s(tp) or 0}"
    return out

def fold_name(n):
    """Namnnyckel: utan accenter och med enhetlig -sky-ändelse (Vasilevskiy = Vasilevsky, Šilovs = Silovs)."""
    n = "".join(c for c in unicodedata.normalize("NFKD", n) if not unicodedata.combining(c)).lower()
    return re.sub(r"sk(iy|ij|yi|ii|i)\b", "sky", " ".join(n.split()))

def goalie_stats():
    """namn -> årets målvaktsrad från NHL_Malvakter, i samma format som Uppställning."""
    if "NHL_Malvakter" not in wb.sheetnames:
        return {}
    rows = wb["NHL_Malvakter"].iter_rows(values_only=True)
    head = [s(x) for x in next(rows)]
    out = {}
    for row in rows:
        r = dict(zip(head, row))
        if not all(isinstance(r.get(k), (int, float)) for k in ("GP", "W", "L", "OTL", "SV%", "GAA")) or r["GP"] <= 0:
            continue
        sv = f"{r['SV%'] * 100:.1f}".replace(".", ",")
        gaa = f"{r['GAA']:.2f}".replace(".", ",")
        out[fold_name(s(r.get("Player")))] = f"{int(r['GP'])} m, {int(r['W'])}-{int(r['L'])}-{int(r['OTL'])}, {sv} %, {gaa} GAA"
    return out

def lineup(c0, side, team):
    flags = team_flags(team)
    cur_stats = sheet_stats(team)
    goalies = goalie_stats()
    groups, cur = [], None
    for r in range(4, up.max_row + 1):
        label = s(up.cell(r, c0).value)
        no, name, stat = (s(up.cell(r, c0 + k).value) for k in (1, 2, 3))
        if label and "▶" not in label and not no and not name:
            cur = {"label": label, "players": []}
            groups.append(cur)
        elif cur is not None and (no or name):
            if not stat or stat.startswith("Fjol"):
                stat = goalies.get(fold_name(name)) or cur_stats.get(no) or stat
            cur["players"].append({
                "pos": label, "no": no, "name": name, "stat": stat,
                "flag": flags.get(no, ""), "key": f"{side}{no}",
            })
    return [g for g in groups if g["players"]]

# --- Trupper (lagflikarna) ---
RCOLS = ["no","name","pron","pos","age","dob","h","w","shoots","pob","since","contract","gp","g","a","tp",
         "lastSeason","statsClub","clubs","lk","ld","ms","draft","awards","indAwards","streak","statSpec","pp",
         "news","season","temp","career","quotes","family","cap","salary"]
def roster(team, slots):
    ws = wb[team]
    flags = team_flags(team)
    send_col = next((c for c in range(1, ws.max_column + 1)
                     if s(ws.cell(2, c).value).lower() == "sänd"), None)  # kolumn med rubriken "Sänd" på rad 2
    out = []
    # Fälten från "Aktuellt" och framåt hittas via rubriken på rad 2, eftersom kolumner
    # (t.ex. Kedja och PP-enhet) har lagts in före dem. Saknas rubriken används den gamla platsen.
    hdr = {}
    for c in range(1, min(ws.max_column, 60) + 1):
        hdr.setdefault(s(ws.cell(2, c).value).strip().lower(), c)
    by_head = {"news": "aktuellt", "season": "denna säsongen", "temp": "tillfälliga anmärkningar",
               "career": "karriär", "quotes": "sagt om", "family": "familj", "cap": "cap hit", "salary": "salary"}
    col = {k: hdr.get(by_head[k], i + 1) if k in by_head else i + 1 for i, k in enumerate(RCOLS)}
    for r in range(3, ws.max_row + 1):
        no = ws.cell(r, 1).value
        if not isinstance(no, (int, float)) or not ws.cell(r, 2).value:
            continue
        p = {}
        for k in RCOLS:
            v = s(ws.cell(r, col[k]).value)
            if v in ("None", "-", "–") or (v == "0" and k not in ("gp", "g", "a", "tp")):
                v = ""
            p[k] = v
        p["send"] = s(ws.cell(r, send_col).value) if send_col else ""
        p["flag"] = flags.get(p["no"], "")
        pos = p["pos"].strip("() ")
        p["grp"] = "G" if pos.startswith("G") else ("D" if pos.startswith("D") else "F")
        p["slot"] = slots.get(p["no"], "")
        out.append(p)
    return out

def slots_for(side):
    m = {}
    for g in data_groups[side]:
        L = g["label"].lower()
        tag = ("K" + re.sub(r"\D", "", g["label"])) if L.startswith("kedja") else \
              ("B" + re.sub(r"\D", "", g["label"])) if L.startswith("backpar") else "MV"
        for i, p in enumerate(g["players"]):
            m[p["no"]] = tag if tag != "MV" else ("MV1" if i == 0 else "MV2")
    return m

# --- Head-to-head ---
def h2h():
    if "Head-to-head" not in wb.sheetnames:
        return None
    ws = wb["Head-to-head"]
    v = lambda r, c: ws.cell(r, c).value
    out = {"title": s(v(1, 2)), "sub": s(v(2, 2)), "home": s(v(4, 2)), "away": s(v(4, 4)),
           "homeAbbr": s(v(5, 2)), "awayAbbr": s(v(5, 4)), "fetched": s(v(7, 2)), "note": "", "sections": []}
    cur = None
    for r in range(8, ws.max_row + 1):
        B, C, D, F = v(r, 2), v(r, 3), v(r, 4), v(r, 6)
        if B is None and C is None and D is None:
            continue
        if isinstance(B, str) and C is None and D is None and not re.search(r"\d+/\d+", B) and B.split()[0].isupper():
            cur = {"name": B.strip(), "rows": []}
            out["sections"].append(cur)
            continue
        if cur is None:
            continue
        if isinstance(B, str) and B.startswith(("Grönt", "Lagdata")) and C is None:
            out["note"] = B.strip()
            continue
        if isinstance(C, (int, float)) and not isinstance(C, bool):
            cur["rows"].append({"t": "pair", "h": s(B), "a": s(D)})
        elif isinstance(C, str) and F is not None:
            cur["rows"].append({"t": "stat", "label": C.strip(), "h": B, "a": D,
                                "dir": int(F) if isinstance(F, (int, float)) else 0})
        elif isinstance(C, str):
            cur["rows"].append({"t": "lead", "label": C.strip(), "h": s(B), "a": s(D)})
        elif B is not None and D is None:
            cur["rows"].append({"t": "line", "h": s(B)})
    out["sections"] = [x for x in out["sections"] if x["rows"]]
    return out

def lineup_kedjor(side, team):
    """Reserv när Uppställning är tom: läs lagets block (t.ex. Ottawa_27) direkt i fliken Kedjor&PP."""
    if "Kedjor&PP" not in wb.sheetnames:
        return []
    ws = wb["Kedjor&PP"]
    key = re.sub(r"\W", "", team).lower() + "_27"
    pos0 = next(((c.row, c.column) for row in ws.iter_rows() for c in row
                 if isinstance(c.value, str) and re.sub(r"[^\w]", "", c.value).lower() == key), None)
    if not pos0:
        return []
    r0, c0 = pos0
    flags, cur_stats, goalies = team_flags(team), sheet_stats(team), goalie_stats()
    def pl(pos, no, name):
        no, name = s(no), s(name).strip()
        if not no or not name:
            return None
        stat = goalies.get(fold_name(name)) or cur_stats.get(no) or ""
        return {"pos": pos, "no": no, "name": name, "stat": stat, "flag": flags.get(no, ""), "key": f"{side}{no}"}
    v = lambda r, k: ws.cell(r, c0 + k).value
    groups, mv = [], []
    for r in range(r0 + 1, r0 + 10):
        lab = s(v(r, 0)).strip().lower()
        m = re.match(r"(\d)(st|nd|rd|th)$", lab)
        if m:
            ps = [pl(p, v(r, k), v(r, k + 1)) for p, k in (("LW ▶", 1), ("C ▶", 3), ("RW ▶", 5))]
            groups.append({"label": f"Kedja {m.group(1)}", "players": [x for x in ps if x]})
        elif lab.startswith("backpar"):
            ps = [pl(p, v(r, k), v(r, k + 1)) for p, k in (("V ▶", 1), ("H ▶", 3))]
            groups.append({"label": s(v(r, 0)).strip(), "players": [x for x in ps if x]})
            g = pl("Start ▶" if not mv else "Reserv ▶", v(r, 5), v(r, 6))
            if g and isinstance(v(r, 5), (int, float)):
                mv.append(g)
    if mv:
        groups.append({"label": "Målvakter", "players": mv[:2]})
    return [g for g in groups if g["players"]]

def lineup_any(c0, side, team):
    g = lineup(c0, side, team)
    if not g:
        g = lineup_kedjor(side, team)
        if g:
            LINEUP_SRC[side] = "Kedjor&PP"
    return g

LINEUP_SRC = {}
data_groups = {"H": lineup_any(1, "H", home), "B": lineup_any(6, "B", away)}
team_sheets = [w.title for w in wb.worksheets if w["A2"].value == "Nr" and w.title != "Mall"]
rosters = {}
for tname in team_sheets:
    sl = slots_for("H") if tname == home else slots_for("B") if tname == away else {}
    rosters[tname] = {"abbr": (team_facts(tname) or {}).get("abbr", ""), "players": roster(tname, sl)}

# Spelarkort som LIVE-kort inte kunde fylla (t.ex. när uppställningen kommer från Kedjor&PP och
# LIVE-kort visar "finns inte i ..."): fyll dem direkt från lagbladets rad för spelaren.
def card_from_roster(p):
    stat = (f"{p['gp']} m i år" if p["grp"] == "G" else f"{p['gp']} m: {p['g'] or 0}+{p['a'] or 0}={p['tp'] or 0}") if p["gp"] else ""
    if p.get("lastSeason"):
        stat += ("  ·  " if stat else "") + f"Fjol {p['lastSeason']}"
    bg = "\n".join(x for x in [f"Född: {p['pob']}" if p["pob"] else "", f"Draft: {p['draft']}" if p["draft"] else "",
                                f"Klubbar: {p['clubs']}" if p["clubs"] else ""] if x)
    mer = "\n".join(x for x in [f"Utmärkelser: {p['awards']}" if p["awards"] else "",
                                 f"Individuellt: {p['indAwards']}" if p["indAwards"] else ""] if x)
    return {"Sänd": p.get("send", ""), "Kan hända": "", "Statistik": stat, "Aktuellt": p["news"], "Denna säsong": p["season"],
            "Tillfälligt": p["temp"], "Karriär": p["career"], "Meriter": mer, "Bakgrund": bg, "Sagt om": p["quotes"], "Familj": p["family"]}
CARD_FILLED = []
for _side, _team in (("H", home), ("B", away)):
    for _p in (rosters.get(_team) or {}).get("players", []):
        _k = f"{_side}{_p['no']}"
        _c = cards.get(_k)
        _empty = not _c or not any(v for k, v in (_c.get("fields") or {}).items() if k != "Statistik") or "finns inte" in (_c.get("nameCaps") or "")
        if _c and _empty:
            _f = card_from_roster(_p)
            if any(_f.values()):
                _c["fields"] = _f
                _c["nameCaps"] = _p["name"].upper()
                _c["pron"] = _c.get("pron") or _p.get("pron", "")
                CARD_FILLED.append(_p["name"])

# --- Kontroll inför sändning (automatiska kontroller; får aldrig stoppa bygget) ---
def checks():
    out = []
    def add(level, title, detail=""):
        out.append({"level": level, "title": title, "detail": detail})
    names = {"H": home, "B": away}
    # 1. Matchval
    miss = [n for n in (home, away) if n not in team_sheets]
    if miss:
        add("err", "Matchval i LIVE B2/B3 saknar lagblad", ", ".join(miss))
    else:
        add("ok", "Matchval", f"{home} hemma, {away} borta")
    # 2. NHL_Spelare komplett?
    if "NHL_Spelare" in wb.sheetnames:
        ns = wb["NHL_Spelare"]
        n = sum(1 for r in range(2, ns.max_row + 1) if ns.cell(r, 1).value)
        if STATS_INFO:
            pass  # sidan använder den gemensamma statistikfilen i stället
        elif n < 500:
            add("err", f"NHL_Spelare har bara {n} spelare (ska vara ca 790)",
                "Kör Data → Uppdatera alla i Excel och spara igen. Spelare som saknas får fjolårssiffror i uppställningen.")
        else:
            add("ok", "NHL_Spelare", f"{n} spelare")
    # 3–5. Uppställningen mot lagbladen
    fjol, empty, nocard, nogp, counts = [], [], [], [], {}
    raw_stat = {}
    for side, c0 in (("H", 1), ("B", 6)):
        for r in range(4, up.max_row + 1):
            no = s(up.cell(r, c0 + 1).value)
            if no:
                raw_stat[(side, no)] = s(up.cell(r, c0 + 3).value)
    for side in ("H", "B"):
        t = names[side]
        gp = {}
        if t in wb.sheetnames:
            ws = wb[t]
            for r in range(3, ws.max_row + 1):
                no = ws.cell(r, 1).value
                if isinstance(no, (int, float)) and ws.cell(r, 2).value:
                    gp[s(no)] = ws.cell(r, 13).value
        c = {"F": 0, "D": 0, "G": 0}
        for g in data_groups[side]:
            L = g["label"].lower()
            k = "F" if L.startswith("kedja") else "D" if L.startswith("backpar") else "G"
            for p in g["players"]:
                c[k] += 1
                who = f"{p['name']} ({t})"
                st = p["stat"]
                raw = raw_stat.get((side, p["no"]), "")
                if raw.startswith("Fjol") and isinstance(gp.get(p["no"]), (int, float)) and gp[p["no"]] > 0:
                    fjol.append(who)
                if st in ("", "None"):
                    empty.append(who)
                if p["key"] not in cards:
                    nocard.append(who)
                if gp.get(p["no"]) in (None, ""):
                    nogp.append(who)
        counts[t] = c
    if STATS_INFO:
        pass
    elif fjol:
        add("warn", f"{len(fjol)} spelare saknar NHL-statistik i Uppställning – sidan visar lagbladets siffror",
            "Lagbladets GP–TP kan ligga några matcher efter. " + ", ".join(fjol))
    else:
        add("ok", "Uppställningen visar årets NHL-statistik")
    if empty:
        add("warn", "Spelare utan statistikrad i uppställningen", ", ".join(empty))
    if nogp and not STATS_INFO:
        add("warn", "Spelare i uppställningen utan GP–TP i lagbladet", ", ".join(nogp))
    if nocard:
        add("warn", "Spelare i uppställningen utan spelarkort", ", ".join(nocard))
    bad = [f"{t}: {c['F']} F, {c['D']} B, {c['G']} MV" for t, c in counts.items() if (c["F"], c["D"], c["G"]) != (12, 6, 2)]
    if bad:
        add("warn", "Uppställningen är inte 12 forwards, 6 backar, 2 målvakter", " · ".join(bad))
    else:
        add("ok", "Uppställningen komplett", "12 forwards, 6 backar och 2 målvakter per lag")
    for sd, src in LINEUP_SRC.items():
        add("ok", f"{home if sd == 'H' else away}: uppställningen hämtad från {src}",
            "Fliken Uppställning var tom för laget, så kedjorna lästes direkt från lagets block i Kedjor&PP")
    # 6. KONTROLL-kolumnen (DY) i lagbladen
    for t in (home, away):
        if t not in wb.sheetnames:
            continue
        ws = wb[t]
        issues = []
        for r in range(2, 20):
            lab, val = s(ws.cell(r, 129).value), s(ws.cell(r + 1, 129).value)
            if lab.endswith(":") and val and val not in ("–", "-"):
                issues.append(f"{lab} {val}")
        if issues:
            add("warn", f"KONTROLL i lagbladet {t}", " · ".join(issues))
        else:
            add("ok", f"KONTROLL i lagbladet {t}", "Inga avvikelser")
    # 7. Head-to-head rätt lagpar
    if "Head-to-head" in wb.sheetnames:
        hh = wb["Head-to-head"]
        pair = (s(hh.cell(4, 2).value), s(hh.cell(4, 4).value))
        if set(pair) != {home, away}:
            add("err", "Head-to-head gäller fel lagpar", f"{pair[0]} – {pair[1]}")
        else:
            add("ok", "Head-to-head", s(hh.cell(7, 2).value) or "Rätt lagpar")
    # 8. Excel-fel i flikar som sidan läser
    errs = {}
    for name in ["LIVE", "Uppställning", "LIVE-kort", "Lagfakta", "Head-to-head", home, away]:
        if name not in wb.sheetnames:
            continue
        for row in wb[name].iter_rows(max_col=36):
            for cell in row:
                if isinstance(cell.value, str) and re.match(r"^#(N/A|REF!|VALUE!|NAME\?|DIV/0!|NUM!|SPILL!|CALC!|NULL!)", cell.value):
                    errs[name] = errs.get(name, 0) + 1
    if errs:
        add("err", "Excel-fel (#N/A, #REF! m.fl.) i celler som sidan visar", ", ".join(f"{k}: {v}" for k, v in errs.items()))
    else:
        add("ok", "Inga Excel-fel i flikarna som sidan läser")
    return out

# --- Statistik direkt från NHL (stats/*.json, se nhlstats.py) – ersätter arkets siffror när den är minst lika färsk ---
STATS_INFO, STATS_N, STATS_MISS, STATS_ERR = {}, 0, [], ""
def kit_module(name):
    import importlib.util, os
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m

def apply_stats():
    global STATS_INFO, STATS_N
    sk, go, lag, info = kit_module("nhlstats").load()
    if len(sk) < 100 or not go:
        raise ValueError("statistikfilen är tom")
    abbr = kit_module("nhldata").abbr_for
    num = lambda v, d: f"{v:.{d}f}".replace(".", ",")
    def newer(gp, old):
        try:
            return gp >= int(float(old or 0))
        except ValueError:
            return True
    for side, team in (("H", home), ("B", away)):
        ab = abbr(team, (rosters.get(team) or {}).get("abbr", ""))
        pools = {"G": [x for x in go if ab in x["Lag"].split(",")], "S": [x for x in sk if ab in x["Lag"].split(",")]}
        def find(name, grp):
            pool, f = pools["G" if grp == "G" else "S"], fold_name(name)
            hit = [x for x in pool if fold_name(x["Player"]) == f]
            if not hit:
                hit = [x for x in pool if fold_name(x["Player"]).split(" ")[-1] == f.split(" ")[-1]]
            if len(hit) > 1:
                hit = [x for x in hit if (x.get("Pos") == "D") == (grp == "D")]
            return hit[0] if len(hit) == 1 else None
        line = {}
        for p in (rosters.get(team) or {}).get("players", []):
            x = find(p["name"], p["grp"])
            if not x:
                # Utan rad hos NHL: antingen inte spelat i år, eller ett namn som inte kunde matchas
                if p["gp"] not in ("", "0"):
                    STATS_MISS.append(f"{p['name']} ({team})")
                continue
            if not newer(x["GP"], p["gp"]):
                continue
            p["gp"] = str(x["GP"])
            p["st"] = {k: v for k, v in x.items() if k not in ("Player", "Lag", "Pos")}
            if p["grp"] == "G":
                if x["SV%"] is None or x["GAA"] is None:
                    continue
                rec = f"{x['W']}-{x['L']}-{x['OTL']}"
                p["g"], p["a"], p["tp"] = rec, num(x["SV%"] * 100, 1) + "%", num(x["GAA"], 2)
                line[p["no"]] = f"{x['GP']} m, {rec}, {num(x['SV%'] * 100, 1)} %, {num(x['GAA'], 2)} GAA"
            else:
                p["g"], p["a"], p["tp"] = str(x["G"]), str(x["A"]), str(x["PTS"])
                line[p["no"]] = f"{x['GP']} m: {x['G']}+{x['A']}={x['PTS']},  +/- {x['+/-']},  PPG {x['PPG']}"
            STATS_N += 1
        for g in data_groups[side]:
            for p in g["players"]:
                p["stat"] = line.get(p["no"], p["stat"])
        for no, txt in line.items():
            c = cards.get(f"{side}{no}")
            if c and c.get("fields"):
                old = c["fields"].get("Statistik", "")
                i = old.find("Fjol")
                c["fields"]["Statistik"] = txt + ("  ·  " + old[i:] if i >= 0 else "")
        full = {x["Förk"]: x["Lag"] for x in nhl_names()}
        for x in lag:
            if x["Lag"] == full.get(ab) and x.get("PP%") is not None:
                SPECIAL[side] = f"PP {num(x['PP%'] * 100, 1)} % · BP {num(x['BP%'] * 100, 1)} %"
    STATS_INFO = info

def nhl_names():
    rows = wb["NHL_Data"].iter_rows(values_only=True) if "NHL_Data" in wb.sheetnames else iter([()])
    head = [s(x) for x in next(rows)]
    return [r for r in (dict(zip(head, x)) for x in rows) if r.get("Förk") and r.get("Lag")]

SPECIAL = {}
try:
    apply_stats()
except Exception as e:  # noqa: BLE001
    STATS_ERR = f"{type(e).__name__}: {e}"

# --- NHL-data (tabell, form, schema, målfakta) – hämtas vid bygget; får aldrig stoppa bygget ---
def nhl_data():
    import importlib.util, os
    kit = os.path.dirname(os.path.abspath(__file__))
    cache = os.environ.get("NHL_CACHE") or os.path.join(os.getcwd(), "nhl-cache.json")
    fh, fb = team_facts(home).get("abbr", ""), team_facts(away).get("abbr", "")
    err = []
    try:
        spec = importlib.util.spec_from_file_location("nhldata", os.path.join(kit, "nhldata.py"))
        nd = importlib.util.module_from_spec(spec); spec.loader.exec_module(nd)
        d, err = nd.fetch(home, away, fh, fb)
    except Exception as e:  # noqa: BLE001
        d, err = None, [f"{type(e).__name__}: {e}"]
    # Spelarnyheter (Google News, senaste 30 dagarna) för båda lagens spelare i arket.
    # Hämtas högst var tredje timme; däremellan (och om Google säger stopp) används sparade rubriker.
    if d is not None:
        try:
            try:
                prev = json.load(open(cache, encoding="utf-8"))
            except Exception:  # noqa: BLE001
                prev = {}
            per_team = [[(f"{t}|{p['no']}", p["name"], p.get("flag") == "SE")
                         for p in (rosters.get(t) or {}).get("players", []) if p.get("name")] for t in (home, away)]
            # Varannan spelare från vardera lag, så att båda lagen får rubriker även om Google säger stopp halvvägs
            items = [x for pair in __import__("itertools").zip_longest(*per_team) for x in pair if x]
            keys = {k for k, _, _ in items}
            old = {k: v for k, v in (prev.get("pnews") or {}).items() if k in keys}
            now = datetime.datetime.now(ZoneInfo("Europe/Stockholm"))
            try:
                age = (now - datetime.datetime.fromisoformat(prev.get("pnewsAt", ""))).total_seconds()
            except Exception:  # noqa: BLE001
                age = 1e9
            # Färskt (under 3 timmar): hämta bara spelare som saknas. Äldre: hämta om alla.
            todo = [x for x in items if x[0] not in old] if age < 3 * 3600 else items
            pn = nd.player_news(todo) if todo else {}
            d["pnews"] = {**old, **pn}
            # Ny 3-timmarsperiod startar när en omgång har kommit igång; spelare som inte hanns med tas vid nästa bygge
            d["pnewsAt"] = now.isoformat(timespec="minutes") if (age >= 3 * 3600 and pn) else prev.get("pnewsAt", "")
            miss = len(keys) - len(d["pnews"])
            if miss:
                err.append(f"Spelarnyheter: {miss} av {len(keys)} spelare saknar rubriker ännu – hämtas vid nästa bygge")
        except Exception as e:  # noqa: BLE001
            err.append(f"Spelarnyheter: {e}")
    if d and d.get("match"):
        try:
            json.dump(d, open(cache, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        except Exception:  # noqa: BLE001
            pass
        return d, err, "live"
    # Ingen nätkontakt (t.ex. molnmiljö utan internet): använd senast sparade NHL-data om den finns
    try:
        c = json.load(open(cache, encoding="utf-8"))
        m = c.get("match") or {}
        if d is None:
            d = c
        elif m:
            d["match"] = m
        if d is not c:
            for k in ("game", "pnews", "pnewsAt"):
                if k not in d and k in c:
                    d[k] = c[k]
        if m and {m.get("home"), m.get("away")} != {fh, fb} and fh and fb:
            d.pop("match", None)
            d.pop("game", None)
            err.append(f"Sparade målfakta gäller {m.get('home')}–{m.get('away')}, inte {fh}–{fb}")
        return d, err, "cache"
    except Exception:  # noqa: BLE001
        return d, err, "live" if d else "none"

NHL, NHL_ERR, NHL_SRC = nhl_data()

# --- Tröjnummer: jämför arkets nummer med NHL:s aktuella trupp ---
def number_fix():
    out, notes = {}, []
    m = (NHL or {}).get("match") or {}
    nums = m.get("numbers") or {}
    for side, team in (("H", home), ("B", away)):
        nl = nums.get(m.get("home" if side == "H" else "away"), [])
        if not nl:
            continue
        full = {fold_name(n): no for no, n, _ in nl}
        lastn = {}
        for no, n, _ in nl:
            f = fold_name(n).split(" ")
            lastn.setdefault((f[-1], f[0][:1]), []).append(no)
        for p in (rosters.get(team) or {}).get("players", []):
            f = fold_name(p["name"])
            nhl = full.get(f)
            if nhl is None:
                cand = lastn.get((f.split(" ")[-1], f[:1]), [])
                nhl = cand[0] if len(cand) == 1 else None
            if nhl and nhl != p["no"]:
                out.setdefault(team, {})[p["no"]] = nhl
                notes.append(f"{team} #{p['no']} {p['name']} → #{nhl}")
    return out, notes

try:
    NUMFIX, NUM_NOTES = number_fix()
except Exception as e:  # noqa: BLE001
    NUMFIX, NUM_NOTES = {}, []

try:
    CHECKS = checks()
except Exception as e:
    CHECKS = [{"level": "warn", "title": "Automatisk kontroll kunde inte köras", "detail": str(e)[:200]}]
if STATS_INFO:
    try:
        _t = datetime.datetime.fromisoformat(STATS_INFO["hamtad"]).astimezone(ZoneInfo("Europe/Stockholm"))
        _age = (datetime.datetime.now(ZoneInfo("Europe/Stockholm")) - _t).total_seconds() / 3600
        _when = _t.strftime("%Y-%m-%d %H:%M")
    except Exception:  # noqa: BLE001
        _age, _when = 999, "okänd tid"
    CHECKS.append({"level": "warn" if _age > 12 else "ok",
                   "title": f"Statistiken är {int(_age)} timmar gammal – NHL svarar inte" if 12 < _age < 999 else "Statistik direkt från NHL",
                   "detail": f"Hämtad {_when} · {STATS_N} spelare uppdaterade, oberoende av när Excel senast uppdaterades"})
    if STATS_MISS:
        CHECKS.append({"level": "warn", "title": "Spelare som inte hittades i NHL:s statistik – sidan visar arkets siffror",
                       "detail": ", ".join(STATS_MISS)})
else:
    CHECKS.append({"level": "warn", "title": "Den gemensamma statistikfilen kunde inte läsas – sidan visar arkets siffror",
                   "detail": STATS_ERR[:200]})
if CARD_FILLED:
    CHECKS.append({"level": "ok", "title": f"{len(CARD_FILLED)} spelarkort hämtade direkt från lagbladet",
                   "detail": "LIVE-kort hittade inte spelarna (uppställningen kommer från Kedjor&PP), så korten fylldes från lagbladets kolumner: "
                             + ", ".join(CARD_FILLED)})
if NUM_NOTES:
    CHECKS.append({"level": "warn", "title": f"Nytt nummer enligt NHL ({len(NUM_NOTES)} spelare)",
                   "detail": "; ".join(NUM_NOTES) + ". Sidan visar det nya numret med det gamla överstruket. Rätta i arket när du hinner."})
elif NHL and (NHL.get("match") or {}).get("numbers"):
    CHECKS.append({"level": "ok", "title": "Tröjnummer stämmer med NHL:s trupper"})
if not NHL:
    CHECKS.append({"level": "warn", "title": "NHL-data kunde inte hämtas – fliken Form & schema och målfakta saknas",
                   "detail": "; ".join(NHL_ERR)[:300]})
elif NHL_SRC == "cache" or NHL_ERR:
    CHECKS.append({"level": "warn", "title": f"NHL-data från {NHL.get('fetched', '?')}" + (" (sparad kopia)" if NHL_SRC == "cache" else ""),
                   "detail": "; ".join(NHL_ERR)[:300] or "Kunde inte hämta färsk data vid bygget."})
else:
    CHECKS.append({"level": "ok", "title": "NHL-data (tabell, form, schema, målfakta)",
                   "detail": f"Hämtad {NHL['fetched']} · {len(NHL['match']['players'])} spelare med målfakta"})

def facts_for(side, team):
    f = team_facts(team)
    if f and SPECIAL.get(side):
        f["special"] = SPECIAL[side]
    return f

def hr_ids():
    """Hockey-Reference-id för spelarna på sidan (stats/hrids.json från hrids.py). Saknas något gissar sidan."""
    import os
    try:
        H = json.load(open(os.path.join("stats", "hrids.json")))
    except Exception:
        return {}
    fold = lambda n: " ".join("".join(c for c in unicodedata.normalize("NFKD", n or "") if not unicodedata.combining(c)).lower().replace(".", " ").replace("-", " ").split())
    out = {}
    for team in (rosters or {}).values():
        for p in team.get("players", []):
            h = H.get("byName", {}).get(fold(p.get("name", "")))
            if h: out[fold(p["name"])] = h
    for p in ((NHL or {}).get("match") or {}).get("players", {}).values():
        h = H.get("byId", {}).get(str(p.get("id")))
        if h: out["#" + str(p["id"])] = h
    return out

data = {
    "checks": CHECKS,
    "built": int(datetime.datetime.now().timestamp()),
    "statsTs": STATS_INFO.get("ts", 0),
    "updated": datetime.datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d %H:%M"),
    "teams": {
        "H": {"name": home, "standing": standing["H"], "facts": facts_for("H", home), "groups": data_groups["H"]},
        "B": {"name": away, "standing": standing["B"], "facts": facts_for("B", away), "groups": data_groups["B"]},
    },
    "cards": cards,
    "h2h": h2h(),
    "rosters": rosters,
    "numfix": NUMFIX,
    "nhl": NHL,
    "hr": hr_ids(),
    "myTeams": [s(wb["Lagfakta"].cell(r, 1).value) for r in range(4, wb["Lagfakta"].max_row + 1) if s(wb["Lagfakta"].cell(r, 1).value)],
}

html = open(tpl, encoding="utf-8").read()
import base64, os, glob
fdir = os.path.join(os.path.dirname(os.path.abspath(tpl)), "fonts")
EXT = "U+0100-02AF,U+0304,U+0308,U+0329,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"
LAT = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
faces = []
for f in sorted(glob.glob(os.path.join(fdir, "*.woff2"))):
    n = os.path.basename(f)
    m = re.match(r"(barlow(?:-condensed)?)-(latin(?:-ext)?)-(\d+)-normal", n)
    fam = "Barlow Condensed" if m.group(1) == "barlow-condensed" else "Barlow"
    b64 = base64.b64encode(open(f, "rb").read()).decode()
    faces.append(f"@font-face{{font-family:'{fam}';font-weight:{m.group(3)};font-display:swap;"
                 f"src:url(data:font/woff2;base64,{b64}) format('woff2');unicode-range:{EXT if m.group(2)=='latin-ext' else LAT}}}")
html = html.replace("/*__FONTS__*/", "".join(faces))
# Adress till NHL-reläet (Cloudflare Worker) för live-läget; tom = live-läget av
_relay = os.path.join(os.path.dirname(os.path.abspath(tpl)), "relay.txt")
RELAY = open(_relay, encoding="utf-8").read().strip() if os.path.exists(_relay) else ""
if not re.match(r"^https://[\w.-]+(:\d+)?$|^http://(localhost|127\.0\.0\.1)(:\d+)?$|^$", RELAY):
    RELAY = ""
html = html.replace('/*__RELAY__*/""', json.dumps(RELAY))
blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
html = html.replace("/*__DATA__*/null", blob).replace("__TITLE__", f"{home} – {away}")
open(out, "w", encoding="utf-8").write(html)
print(f"OK: {home} – {away}, {len(cards)} spelarkort, "
      f"{sum(len(g['players']) for t in data['teams'].values() for g in t['groups'])} i uppställning, "
      f"NHL-data: {NHL_SRC}, kontroll: {sum(c['level']=='err' for c in CHECKS)} fel, {sum(c['level']=='warn' for c in CHECKS)} varningar")
