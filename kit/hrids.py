"""
Hämtar Hockey-Reference-ID:n för NHL-spelare från Wikidata (egenskap P3598, kopplad till NHL.com-ID P3522).
Skriver stats/hrids.json: {"ts":..., "byId": {"8477479": "b/bertuty01"}, "byName": {"tyler bertuzzi": "b/bertuty01"}}.
Körs i GitHub Actions; hämtar bara om filen är äldre än 3 dygn. Fel stoppar aldrig bygget.
"""
import json, os, sys, time, unicodedata, urllib.parse, urllib.request

OUT = os.path.join("stats", "hrids.json")
MAXAGE = 3 * 86400
Q = """SELECT ?n ?h ?l WHERE { ?p wdt:P3598 ?h . OPTIONAL { ?p wdt:P3522 ?n } OPTIONAL { ?p rdfs:label ?l FILTER(lang(?l)="en") } }"""

def fold(n):
    n = "".join(c for c in unicodedata.normalize("NFKD", n or "") if not unicodedata.combining(c)).lower()
    return " ".join(n.replace(".", " ").replace("-", " ").split())

def main():
    try:
        old = json.load(open(OUT))
        if time.time() - old.get("ts", 0) < MAXAGE and len(old.get("byId", {})) > 1000:
            print(f"hrids: färsk ({len(old['byId'])} id), hoppar över"); return
    except Exception:
        pass
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": Q, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": "nhl-prep/1.0 (https://github.com/tobbedahlberg1236/nhl-prep)",
                                               "Accept": "application/sparql-results+json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        rows = json.load(r)["results"]["bindings"]
    by_id, by_name, dup = {}, {}, set()
    for b in rows:
        h = b["h"]["value"].strip().removesuffix(".html")
        if "/" not in h:
            h = h[0] + "/" + h
        if "n" in b:
            by_id[b["n"]["value"]] = h
        if "l" in b:
            k = fold(b["l"]["value"])
            if k in by_name and by_name[k] != h:
                dup.add(k)
            by_name.setdefault(k, h)
    for k in dup:
        by_name.pop(k, None)  # namnkrock: lös via NHL-id eller gissning
    if len(by_id) < 1000:
        raise RuntimeError(f"för få id från Wikidata ({len(by_id)})")
    os.makedirs("stats", exist_ok=True)
    json.dump({"ts": int(time.time()), "byId": by_id, "byName": by_name}, open(OUT, "w"), separators=(",", ":"))
    print(f"hrids: {len(by_id)} id, {len(by_name)} namn ({len(dup)} namnkrockar borttagna)")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"hrids: misslyckades ({e}) – sidan gissar id i stället", file=sys.stderr)
