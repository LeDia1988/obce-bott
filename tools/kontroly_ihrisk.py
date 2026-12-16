"""Celé Slovensko: kto si v CRZ objednal kontrolu (revíziu) detských ihrísk, u koho a za koľko.

Výstup:
  data/kontroly_ihrisk.csv              – jedna zmluva na riadok
  data/kontroly_ihrisk_dodavatelia.csv  – súhrn podľa dodávateľa (počet zmlúv, obcí, posledná zmluva)
Použitie: zoznam obcí na oslovenie s Doktor Ihrisko.
"""
import csv, os, sys, time, re, datetime
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from zdroje import crz_rows, norm, DATA

Q = ["kontrola detsk", "kontrolu detsk", "kontroly detsk", "kontrola ihr", "kontrolu ihr", "kontroly ihr",
     "kontrol ihr", "revízi", "revízn", "ročnej kontroly", "ročná kontrola", "prevádzkovej kontroly",
     "detských ihrísk", "detského ihriska"]
KONTROLA = re.compile(r"kontrol|reviz|inspekc|prehliadk|posudz|certifik|audit bezpec")
IHRISKO = re.compile(r"ihrisk|hracich prvkov|hracie prvky|zariadeni\w* detsk")
NEG = re.compile(r"vystavb|dodavk\w* (a montaz|hrac|prvk)|zhotoven|rekonstrukc|realizaci|stavebn\w* dozor|"
                 r"\bnajom|dotaci|poskytnut\w* (dotac|financ)|projektov\w* dokument")


def druh(obj):
    n = norm(obj)
    if re.search(r"materska skola|\bms\b|zakladna skola|\bzs\b|skola|gymnazi|skolsk", n):
        return "škola / škôlka"
    if re.search(r"\bobec\b|\bmesto\b|mestska cast|obecny urad|mestsky urad|statutarne mesto", n):
        return "obec / mesto"
    return "iné"


rows, seen = [], set()
rok = datetime.date.today().year
for q in Q:
    for year in range(2019, rok + 1):
        got = crz_rows({"art_predmet": q, "art_datum_zverejnene_od": f"01.01.{year}",
                        "art_datum_zverejnene_do": f"31.12.{year}"}, pages=40)
        print(q, year, len(got), flush=True)
        for z in got:
            if z["url"] in seen:
                continue
            seen.add(z["url"])
            n = norm(z["nazov"])
            if not (KONTROLA.search(n) and IHRISKO.search(n)) or NEG.search(n):
                continue
            rows.append({"objednavatel": z["objednavatel"], "druh": druh(z["objednavatel"]),
                         "dodavatel": z["dodavatel"], "nazov": z["nazov"], "suma": z["suma"],
                         "datum": z["datum"], "rok": year, "url": z["url"]})
        time.sleep(0.5)

rows.sort(key=lambda r: (r["objednavatel"], -r["rok"]))
cols = ["objednavatel", "druh", "dodavatel", "nazov", "suma", "datum", "rok", "url"]
with open(os.path.join(DATA, "kontroly_ihrisk.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)

agg = defaultdict(lambda: {"zmluv": 0, "objednavatelia": set(), "posledny_rok": 0})
for r in rows:
    a = agg[r["dodavatel"]]
    a["zmluv"] += 1; a["objednavatelia"].add(r["objednavatel"]); a["posledny_rok"] = max(a["posledny_rok"], r["rok"])
with open(os.path.join(DATA, "kontroly_ihrisk_dodavatelia.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["dodavatel", "zmluv", "objednavatelov", "posledny_rok"])
    for d, a in sorted(agg.items(), key=lambda x: -x[1]["zmluv"]):
        w.writerow([d, a["zmluv"], len(a["objednavatelia"]), a["posledny_rok"]])
print("spolu zmlúv", len(rows), "objednávateľov", len({r["objednavatel"] for r in rows}), "dodávateľov", len(agg))
