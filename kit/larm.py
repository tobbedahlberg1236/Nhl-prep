"""Larm: skapar ett GitHub-ärende (som GitHub mejlar till ägaren) när hämtningen varit trasig i ungefär en timme,
och stänger det när allt fungerar igen. Körs sist i varje robotkörning, även när något steg har misslyckats.

Ärendena är offentliga: skriv bara teknisk information här, aldrig något ur Excel-arket.
"""
import datetime, json, os, time, urllib.request

WAIT = 50 * 60            # så länge ska bygget ha misslyckats innan larmet går
STATS_MAX = 4 * 3600      # statistiken hämtas var tredje timme; äldre än så = minst en timmes fel
TITLE = "Larm: "
STEPS = {"excel": "Excel-filen kunde inte laddas ner från Google Drive", "kolla": "Kontrollen av Excel-filen misslyckades",
         "bygg": "Sidan kunde inte byggas av Excel-filen", "krypt": "Sidan kunde inte krypteras",
         "spara": "Den nya sidan kunde inte sparas i GitHub"}

REPO = os.environ.get("GITHUB_REPOSITORY", "")
OWNER = REPO.split("/")[0]

def api(path, method="GET", body=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + os.environ.get("GITHUB_TOKEN", ""),
                                          "Accept": "application/vnd.github+json", "User-Agent": "nhl-prep-larm"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def ts(txt):
    return datetime.datetime.fromisoformat(txt.replace("Z", "+00:00")).timestamp()

def failing_since(now):
    """När den obrutna raden av misslyckade körningar började (den här körningen räknas med)."""
    since = now
    for r in api("actions/workflows/bygg.yml/runs?status=completed&per_page=50")["workflow_runs"]:
        if r["conclusion"] == "success":
            break
        if r["conclusion"] in ("failure", "timed_out"):
            since = ts(r["created_at"])
    return since

def mine(state):
    """Ärenden som roboten själv har skapat (projektet är öppet, andra kan också skriva ärenden)."""
    return [i for i in api(f"issues?state={state}&per_page=100")
            if i["user"]["login"] == "github-actions[bot]" and "pull_request" not in i]

def create(title, body):
    i = api("issues", "POST", {"title": title, "body": f"@{OWNER}\n\n{body}", "assignees": [OWNER]})
    print("Larm skapat:", i["html_url"])

def close(i, text):
    api(f"issues/{i['number']}/comments", "POST", {"body": text})
    api(f"issues/{i['number']}", "PATCH", {"state": "closed"})
    print("Larm stängt:", i["number"])

def main():
    now = time.time()
    reasons, ok = [], True
    if os.environ.get("JOB_STATUS") != "success":
        ok = False
        out = json.loads(os.environ.get("STEG") or "{}")
        what = next((t for k, t in STEPS.items() if (out.get(k) or {}).get("outcome") == "failure"), "Roboten stannade innan bygget var klart")
        since = failing_since(now)
        if now - since >= WAIT:
            reasons.append(f"{what}. Felet har pågått i {round((now - since) / 60)} minuter. Sidan visar den senaste fungerande versionen.")
    try:
        with open("stats/info.json", encoding="utf-8") as f:
            age = now - json.load(f)["ts"]
    except Exception:  # noqa: BLE001
        age = None
    # Stannar bygget tidigare hinner statistiken inte hämtas; då är det bygget som är felet
    if os.environ.get("JOB_STATUS") == "success" and (age is None or age > STATS_MAX):
        ok = False
        reasons.append("Statistiken från NHL kunde inte läsas." if age is None else
                       f"Statistiken från NHL har inte kunnat hämtas på {int(age // 3600)} timmar. Sidan och Excel visar de senaste siffrorna som gick att hämta.")

    issues = mine("all")
    alarm = next((i for i in issues if i["state"] == "open" and i["title"].startswith(TITLE)), None)
    if reasons and not alarm:
        url = f"https://github.com/{REPO}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
        create(TITLE + "nhl.dahlbergfrilans.com uppdateras inte",
               "\n".join("- " + r for r in reasons) + f"\n\nTeknisk logg: {url}\n\nÄrendet stängs automatiskt när allt fungerar igen. "
               "Klistra in texten till Claude om du vill ha hjälp med felsökningen.")
    elif ok and alarm:
        close(alarm, "Allt fungerar igen. Sidan och statistiken uppdateras som vanligt.")

    # Provlarm: innehållet i .provlarm är rubriken. Varje rubrik larmar en gång och stängs vid nästa körning.
    try:
        with open(".provlarm", encoding="utf-8") as f:
            test = f.read().strip()
    except OSError:
        test = ""
    if test:
        old = next((i for i in issues if i["title"] == test), None)
        if not old:
            create(test, "Det här är bara ett prov. Inget är fel. Kom det här som mejl så fungerar larmet.\n\nÄrendet stängs automatiskt vid nästa körning.")
        elif old["state"] == "open":
            close(old, "Provet är klart. Så här ser det ut när ett fel är löst.")
    print("Larmkontroll klar:", "; ".join(reasons) or ("allt fungerar" if ok else "fel, men kortare än en timme"))

if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"Larmkontrollen misslyckades: {type(e).__name__}: {e}")
