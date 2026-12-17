"""Spojí doklady k ihriskám z CRZ a z webov obcí.

Vstupy:  data/kontroly_ihrisk.csv (CRZ, celé SK, kontroly), data/historia_crz.csv, data/historia_firmy.csv,
         data/prepojenia.csv, data/ipkd_crz.csv (CRZ, KE+PO), data/kontroly_web*.csv (weby obcí)
Výstupy: data/ihriska_doklady.csv      – všetky doklady k ihriskám (obec, okres, kod, rok, druh, kategoria, ...)
         data/kontroly_obce.csv        – hlavná ročná kontrola: obec + rok, priorita zmluva > objednávka > faktúra
         data/kontroly_obce_posledna.json {obec: {rok, dodavatel, suma, zdroj, url, okres}}
"""
import csv, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot import norm, DATA, ROOT
from ihriska_klasif import klasif, PRAH

ROKY_K = {"2023", "2024", "2025", "2026"}
PRIO = {"zmluva": 3, "objednávka": 2, "faktúra": 1, "iné": 0}
OBCE = {norm(o["nazov"]): o for o in csv.DictReader(open(os.path.join(ROOT, "obce.csv"), encoding="utf-8"))}
try:
    from zdroje import match_obec
except Exception:
    match_obec = lambda t: None


def rok_z(d):
    m = re.search(r"(20\d{2})", d or "")
    return m.group(1) if m else ""


def obec_z(obec, objednavatel):
    if obec:
        o = OBCE.get(norm(obec))
        return obec, (o or {}).get("okres", ""), (o or {}).get("kod", "")
    o = match_obec(objednavatel or "")
    if o:
        return o["nazov"], o["okres"], o.get("kod", "")
    if re.match(r"(?i)\s*(obec|mesto|mestská časť)\s", objednavatel or ""):
        n = re.sub(r"(?i)^\s*(obec|mesto|mestská časť)\s+", "", objednavatel).strip()
        return n, "", ""
    return "", "", ""


doklady, seen = [], set()


def pridaj(obec, objednavatel, druh, dodavatel, predmet, suma, datum, url, zdroj, kat=None, sk=None, hl=None):
    if url and url in seen:
        return
    if kat is None:
        sk, kat, hl = klasif(predmet)
        if sk < PRAH:
            return
    ob, okres, kod = obec_z(obec, objednavatel)
    if not ob:
        ob = objednavatel or ""
    seen.add(url)
    doklady.append({"obec": ob, "okres": okres, "kod": kod, "ico": "", "rok": rok_z(datum), "druh": druh, "kategoria": kat,
                    "hlavna_kontrola": int(bool(hl)), "dodavatel": dodavatel, "predmet": predmet[:300], "suma": suma,
                    "datum": datum, "url": url, "zdroj": zdroj, "skore": sk, "objednavatel": objednavatel})


def rd(name):
    p = os.path.join(DATA, name)
    return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []


for r in rd("kontroly_ihrisk.csv"):
    pridaj("", r["objednavatel"], "zmluva", r["dodavatel"], r["nazov"], r["suma"], r["datum"], r["url"], "CRZ")
for r in rd("historia_crz.csv"):
    pridaj(r.get("obec", ""), r["objednavatel"], "zmluva", r["firma"], r["nazov"], r["suma"], r["datum"], r["url"], "CRZ")
for r in rd("historia_firmy.csv"):
    pridaj(r.get("obec", ""), r["objednavatel"], "zmluva", r.get("dodavatel_v_crz") or r["firma"], r["nazov"], r["suma"], r["datum"], r["url"], "CRZ")
for r in rd("prepojenia.csv"):
    pridaj(r.get("obec", ""), r["objednavatel"], "zmluva", r.get("dodavatel") or r["firma"], r["nazov"], r["suma"], r["datum"], r["url"], "CRZ")
for r in rd("ipkd_crz.csv"):
    if r.get("url"):
        pridaj(r["nazov"], "", "zmluva", r["dodavatel"], r["zmluva"], r["suma_zmluvy"], r["datum"], r["url"], "CRZ")
for f in sorted(glob.glob(os.path.join(DATA, "kontroly_web*.csv"))):
    for r in csv.DictReader(open(f, encoding="utf-8")):
        k = (r["obec"], r["predmet"][:120], r["datum"])
        if k in seen:
            continue
        seen.add(k)
        doklady.append({"obec": r["obec"], "okres": r["okres"], "kod": r.get("kod", ""), "ico": "", "rok": r.get("rok", ""),
                        "druh": r["druh"], "kategoria": r.get("kategoria", ""), "hlavna_kontrola": r.get("hlavna", "0"),
                        "dodavatel": r["dodavatel"], "predmet": r["predmet"], "suma": r["suma"], "datum": r["datum"],
                        "url": r["url"], "zdroj": "web obce", "skore": r.get("skore", ""), "objednavatel": r["obec"]})

doklady.sort(key=lambda r: (norm(r["obec"]), r["rok"], r["kategoria"]))
cols = ["obec", "okres", "kod", "ico", "rok", "druh", "kategoria", "hlavna_kontrola", "dodavatel", "predmet", "suma", "datum", "url", "zdroj", "skore", "objednavatel"]
with open(os.path.join(DATA, "ihriska_doklady.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(doklady)

# hlavná ročná kontrola: obec + rok
best = {}
for r in doklady:
    if r["kategoria"] != "kontrola" or str(r["hlavna_kontrola"]) != "1" or (r["rok"] and r["rok"] not in ROKY_K):
        continue
    k = (norm(r["obec"]), r["rok"] or "?")
    sc = (PRIO.get(r["druh"], 0), bool(r["dodavatel"]), bool(r["suma"]))
    if k not in best or sc > best[k][0]:
        best[k] = (sc, r)
out = sorted((v[1] for v in best.values()), key=lambda r: (norm(r["obec"]), r["rok"]))
kc = ["obec", "okres", "rok", "druh", "zdroj", "dodavatel", "suma", "datum", "predmet", "url"]
with open(os.path.join(DATA, "kontroly_obce.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=kc, extrasaction="ignore"); w.writeheader(); w.writerows(out)
last = {}
for r in out:
    if r["obec"] not in last or (r["rok"] or "0") >= (last[r["obec"]]["rok"] or "0"):
        last[r["obec"]] = {"rok": r["rok"], "dodavatel": r["dodavatel"], "suma": r["suma"], "zdroj": f"{r['druh']} ({r['zdroj']})", "url": r["url"], "okres": r["okres"]}
json.dump(last, open(os.path.join(DATA, "kontroly_obce_posledna.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
from collections import Counter
print("doklady", len(doklady), Counter(r["kategoria"] for r in doklady).most_common(), "| kontroly obec+rok", len(out), "obcí", len(last))
