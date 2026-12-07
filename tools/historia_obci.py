"""Týždenne: história obce za posledné 3 roky (verejné zdroje) -> data/historia_obci.json.

Pre obce z Danielových okresov + obce z data/extra_obce.txt (naše IPKD obce mimo okresov).
Zdroje:
  * CRZ – zmluvy s poskytovateľmi dotácií (Envirofond, FnPŠ, MIRRI, PPA, MPSVR, MŠVVaM, MF SR, kraje...)
  * CRZ – zmluvy na ihriská, športoviská, workout, fitness, pumptrack, telocvične (kto robil, za koľko)
  * MPSVR – zoznam schválených IPKD (data/ipkd_schvalene.csv) a ich dodávatelia (data/ipkd_crz.csv)
Len verejné údaje o obciach a zmluvách, žiadne osobné kontakty.
"""
import csv, json, os, re, sys, time, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from zdroje import crz_rows, match_obec, norm, DATA, OBCE

ROOT = os.path.dirname(DATA)
MOJE = {"Košice I", "Košice II", "Košice III", "Košice IV", "Košice-okolie", "Michalovce", "Sobrance", "Trebišov",
        "Stropkov", "Medzilaborce", "Humenné", "Snina", "Vranov nad Topľou"}
TODAY = datetime.date.today()
OD_ROK = TODAY.year - 2   # posledné 3 roky vrátane bežného
LIMIT = os.environ.get("HISTORIA_LIMIT")   # na test: menej strán

extra = set()
p = os.path.join(DATA, "extra_obce.txt")
if os.path.exists(p):
    extra = {norm(l.strip()) for l in open(p, encoding="utf-8") if l.strip() and not l.startswith("#")}


def moja(o):
    return bool(o) and (o["okres"] in MOJE or o["okres"].startswith("Košice") or norm(o["nazov"]) in extra)


# poskytovateľ -> (skratka, ako hľadať v CRZ)
GRANTORI = [
    ("Envirofond", "Environmentálny fond"),
    ("FnPŠ", "Fond na podporu športu"),
    ("FNPCR", "Fond na podporu cestovného ruchu"),
    ("MIRRI", "Ministerstvo investícií, regionálneho rozvoja"),
    ("PPA / LEADER", "Pôdohospodárska platobná agentúra"),
    ("MPSVR", "Ministerstvo práce, sociálnych vecí a rodiny"),
    ("MŠVVaM", "Ministerstvo školstva"),
    ("MF SR", "Ministerstvo financií Slovenskej republiky"),
    ("Úrad vlády", "Úrad vlády Slovenskej republiky"),
    ("KSK", "Košický samosprávny kraj"),
    ("PSK", "Prešovský samosprávny kraj"),
]
SKIP_GRANT = re.compile(r"dohod[ay] o (vykonani|pracovnej)|najomn|kupn|vecne bremen|zamen|darovac|licencn|"
                        r"pripojen|servis|telekomun|dodatok c\. ?\d+ k zmluve o (dielo|najme)|zmluva o dielo")

KAT = [
    ("ihrisko", r"ihrisk|hrac[ie]+ prvk|herne prvk|inkluz"),
    ("multifunkčné", r"multifunk|umel[aeoy]+ trav"),
    ("workout / fitness", r"workout|fitnes|street ?work|posilnov"),
    ("pumptrack / skate", r"pumptrack|skate|bmx"),
    ("telocvičňa / šport", r"telocvic|sportov|sportovisk|futbal|stadion|atlet|tenis"),
    ("oddych / park", r"oddych|park|naucn|mobiliar|zelen|altan|pergol"),
    ("zastávky", r"zastav"),
    ("kamery", r"kamer"),
]


def kat(nazov):
    n = norm(nazov)
    for k, rx in KAT:
        if re.search(rx, n):
            return k
    return ""


def suma(s):
    try:
        return round(float(re.sub(r"[^\d,]", "", s or "").replace(",", ".") or 0))
    except ValueError:
        return 0


def rok(datum):
    m = re.search(r"(20\d\d)", datum or "")
    return int(m.group(1)) if m else 0


H = {}   # obec -> zoznam položiek
seen = set()


def add(o, it):
    if not moja(o) or it.get("r", 0) < OD_ROK:
        return
    key = (o["nazov"], it.get("u") or it["n"])
    if key in seen:
        return
    seen.add(key)
    H.setdefault(o["nazov"], {"okres": o["okres"], "items": []})["items"].append(it)


def pages(n):
    return int(LIMIT) if LIMIT else n


# 1) dotácie – zmluvy s poskytovateľmi
for skr, meno in GRANTORI:
    for y in range(OD_ROK, TODAY.year + 1):
        for strana in ("art_zs1", "art_zs2"):
            got = crz_rows({strana: meno, "art_datum_zverejnene_od": f"01.01.{y}",
                            "art_datum_zverejnene_do": f"31.12.{y}"}, pages=pages(150))
            print(skr, y, strana, len(got), flush=True)
            for z in got:
                druha = z["dodavatel"] if norm(meno)[:20] in norm(z["objednavatel"]) else z["objednavatel"]
                o = match_obec(druha)
                n = norm(z["nazov"])
                if not o or SKIP_GRANT.search(n) or re.match(r"\W*dodatok", n):   # dodatky by zdvojili sumy
                    continue
                add(o, {"z": skr, "t": "dotácia", "k": kat(z["nazov"]), "n": z["nazov"][:180], "s": suma(z["suma"]),
                        "d": z["datum"], "r": rok(z["datum"]), "u": z["url"]})
            time.sleep(0.5)

# 2) kto robil ihriská a športoviská – predmet zmluvy
Q = ["ihrisk", "športovisk", "workout", "multifunkčn", "hracie prvky", "hracích prvkov", "fitnes", "pumptrack",
     "skatepark", "telocvič", "dopadov", "oddychov"]
GRANT_NAMES = [norm(m)[:20] for _, m in GRANTORI]
for q in Q:
    for y in range(OD_ROK, TODAY.year + 1):
        got = crz_rows({"art_predmet": q, "art_datum_zverejnene_od": f"01.01.{y}",
                        "art_datum_zverejnene_do": f"31.12.{y}"}, pages=pages(60))
        print(q, y, len(got), flush=True)
        for z in got:
            o = match_obec(z["objednavatel"])
            firma = z["dodavatel"]
            if not o:
                o = match_obec(z["dodavatel"])
                firma = z["objednavatel"]
            if not o or re.match(r"\W*dodatok", norm(z["nazov"])):
                continue
            grant = next((s for (s, m), g in zip(GRANTORI, GRANT_NAMES) if g in norm(firma)), "")
            add(o, {"z": grant or "CRZ", "t": "dotácia" if grant else "zmluva", "k": kat(z["nazov"]) or "ihrisko",
                    "n": z["nazov"][:180], "f": "" if grant else firma[:90], "s": suma(z["suma"]), "d": z["datum"],
                    "r": rok(z["datum"]), "u": z["url"]})
        time.sleep(0.5)

# 3) IPKD zo zoznamu MPSVR + dodávateľ z CRZ
dod = {}
p = os.path.join(DATA, "ipkd_crz.csv")
if os.path.exists(p):
    for r in csv.DictReader(open(p, encoding="utf-8")):
        if r.get("dodavatel"):
            dod.setdefault(r["nazov"], r)
for r in csv.DictReader(open(os.path.join(DATA, "ipkd_schvalene.csv"), encoding="utf-8")):
    o = OBCE.get(norm(r["nazov"]).replace(" - ", "-").strip()) or match_obec(r["nazov"])
    d = dod.get(r["nazov"], {})
    add(o, {"z": "IPKD", "t": "dotácia", "k": "ihrisko", "n": f"Ihrisko pre každé dieťa {r['rok']} – schválené",
            "s": suma(r["suma"]), "d": r["rok"], "r": int(r["rok"] or 0), "u": "",
            "f": (d.get("dodavatel") or "")[:90]})

# zhrnutie na jeden riadok
for ob, v in H.items():
    it = sorted(v["items"], key=lambda x: (x["r"], x["d"]), reverse=True)
    v["items"] = it[:60]
    dot = [x for x in it if x["t"] == "dotácia"]
    ihr = [x for x in it if x["t"] == "zmluva" and x["k"] in ("ihrisko", "multifunkčné", "workout / fitness", "pumptrack / skate")]
    firmy = {}
    for x in ihr:
        if x.get("f"):
            f = re.sub(r",? ?(s\. ?r\. ?o\.|a\. ?s\.|spol\..*)$", "", x["f"], flags=re.I).strip()
            firmy[f] = firmy.get(f, 0) + 1
    zdroje = {}
    for x in dot:
        zdroje[x["z"]] = zdroje.get(x["z"], 0) + x["s"]
    casti = []
    if firmy:
        casti.append("ihriská: " + ", ".join(f"{f} ({n}×)" if n > 1 else f for f, n in sorted(firmy.items(), key=lambda a: -a[1])[:3]))
    if zdroje:
        casti.append("dotácie: " + ", ".join(f"{z} {round(s / 1000)} tis. €" if s >= 1000 else z for z, s in sorted(zdroje.items(), key=lambda a: -a[1])[:4]))
    casti.append("IPKD už mali" if any(x["z"] == "IPKD" for x in it) else "IPKD ešte nemali")
    v["sum"] = " · ".join(casti)
    v["dot_spolu"] = sum(x["s"] for x in dot)

out = {"aktualizovane": TODAY.isoformat(), "od_roku": OD_ROK, "obce": H}
with open(os.path.join(DATA, "historia_obci.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print("obcí s históriou:", len(H), "položiek:", sum(len(v["items"]) for v in H.values()))
