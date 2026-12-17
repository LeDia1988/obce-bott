"""Doklady obcí k ihriskám (2023–2026) z webov obcí: zmluvy, objednávky, faktúry; zvlášť hlavná ročná kontrola.

Pre každú obec z obce.csv (alebo iného zoznamu cez --obce) nájde na webe stránky so zmluvami,
objednávkami a faktúrami, prejde ich (aj stránkovanie a roky 2023–2026) a otvorí aj prehľady
faktúr/objednávok v PDF/XLS. Hľadá záznamy s témou kontrola/revízia/prehliadka + ihrisko
alebo dodávateľa zo zoznamu kontrolných firiem.

Použitie:  python tools/kontroly_web.py --kraj "Košický kraj" [--limit 50] [--out data/kontroly_web_ke.csv]
Výstup:    CSV obec, kod, okres, kraj, rok, druh, dodavatel, predmet, suma, datum, url, zdroj_stranka
"""
import argparse, csv, os, re, sys, time, io, subprocess, tempfile, threading, datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot
from bot import norm, ROOT, DATA
from ihriska_klasif import klasif, PRAH

ROKY = ("2023", "2024", "2025", "2026")
OBEC_BUDGET_S = 75          # max. čas na jednu obec
MAX_PAGES = 28              # max. HTML stránok na obec
MAX_DOCS = 10               # max. PDF/XLS prehľadov na obec
MAX_DOC_BYTES = 6 * 1024 * 1024
TIMEOUT = 15

# kontrolné firmy (časť názvu, normalizovaná) -> pekný názov
FIRMY = [
    (r"ekotec", "EKOTEC – kontroly bezpečnosti ihrísk"),
    (r"\bkontroly,? s\.? ?r\.? ?o", "Kontroly s.r.o."),
    (r"\brkdi\b", "RKDI, s.r.o."),
    (r"miky ?zabava", "MikyZábava, s.r.o."),
    (r"transportexpert", "Transportexpert, s.r.o."),
    (r"\bcsala\b", "CSALA s.r.o."),
    (r"ekotech", "Ekotech"),
    (r"playtest|play ?check|ihriskokontrola|safeplay|bezpecne ihrisko|kontrola ihrisk", ""),
]
FIRMY_RE = [(re.compile(p), n) for p, n in FIRMY]

KONTROLA = re.compile(r"kontrol|reviz|prehliad|inspekc|posud\w* bezpec|audit bezpec|odborn\w* prehliad")
IHRISKO = re.compile(r"ihrisk|hracich prvk|hracie prvky|hraci\w* zostav|detsk\w* (zariad|kut)|herne prvky|hernych prvkov")
NEG = re.compile(r"vystavb|vybudovan|dodavk\w* (a montaz|hrac|prvk|zostav)|\bmontaz\w*|zhotoven|rekonstrukc|revitaliz|"
                 r"realizac|stavebn\w* dozor|projektov\w* dokument|\bnajom|dotaci|\boprav\w* (hrac|prvk)|"
                 r"kosenie|cistenie|elektro|hasiac|komin|plyn|bleskozvod|vytah|kotol|ochrann\w* pomock|bozp|"
                 r"pozarn|dopravn\w* znac|verejn\w* osvetl|\bzap\b|tlakov")
PAGE_HINT = re.compile(r"zmluv|objednav|faktur|transparent|zverejn|povinne zverej|infozakon|financ")
YEAR_LINK = re.compile(r"\b(2023|2024|2025|2026)\b")
NEXT_LINK = re.compile(r"(^|\b)(dalsi|dalej|nasledujuc|starsie|>>|›|»|next)\b|^\d{1,3}$")
DATE_RE = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(20\d{2})\b")
MONEY_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[ \u00a0.]\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s?(?:€|eur\b)", re.I)
COMPANY_RE = re.compile(r"[^,;|]{2,80}?\b(?:s\.\s?r\.\s?o\.?|spol\.\s?s\s?r\.\s?o\.?|a\.\s?s\.|v\.\s?o\.\s?s\.|k\.\s?s\.)", re.I)

lock = threading.Lock()


def get(url, stream=False):
    r = bot.session.get(url, timeout=TIMEOUT, allow_redirects=True, stream=stream)
    r.raise_for_status()
    return r


def firma_v(t):
    n = norm(t)
    for rx, name in FIRMY_RE:
        if rx.search(n):
            return name or None
    return None


def posud(t):
    """Záznam (riadok tabuľky, položka) súvisí s ihriskom? -> (skore, kategoria, hlavna_kontrola) alebo None."""
    bez = re.sub(r"(?i)ekotec[^,;|]*|kontroly,? s\.? ?r\.? ?o\.?|kontroly bezpe\w+ ihr\w+", " ", t)
    sk, kat, hl = klasif(bez)
    if sk >= PRAH:
        return sk, kat, hl
    if firma_v(t) and sk > -3:  # známa kontrolná firma bez slova ihrisko – ich služba sú kontroly ihrísk
        return 6, "kontrola", True
    return None


def suma_z(t):
    vals = []
    for m in MONEY_RE.findall(t):
        try:
            if "," not in m and re.search(r"\.\d{1,2}$", m):
                v = float(re.sub(r"[ \u00a0]", "", m))
            else:
                v = float(re.sub(r"[ \u00a0.]", "", m).replace(",", "."))
            if 20 <= v <= 50000:
                vals.append(v)
        except ValueError:
            pass
    return f"{max(vals):.2f}".replace(".", ",") + " €" if vals else ""


def datum_z(t):
    ds = DATE_RE.findall(t)
    for d, m, y in ds:
        if y in ROKY:
            return f"{int(d)}. {int(m)}. {y}", y
    if ds:  # dátum mimo sledovaných rokov
        return "", ds[0][2]
    m = re.search(r"\b(20[0-2]\d)\b", t)
    return ("", m.group(1)) if m else ("", "")


def _firma_clean(x):
    x = " ".join(x.split())
    m = re.search(r"((?:[^\s\d|;:€/]+\s){0,5}?)(s\.\s?r\.\s?o\.?|spol\.\s?s\s?r\.\s?o\.?|a\.\s?s\.|v\.\s?o\.\s?s\.|k\.\s?s\.)\s*$", x, re.I)
    return (m.group(1) + m.group(2)).strip(" ,-") if m else x[-60:]


def dodavatel_z(cells, full):
    f = firma_v(full)
    if f:
        return f
    for c in cells:
        m = COMPANY_RE.search(c)
        if m and not re.search(r"\bobec\b|\bmesto\b|obecny urad", norm(m.group(0))):
            return _firma_clean(m.group(0))[:80]
    m = COMPANY_RE.search(full)
    return _firma_clean(m.group(0))[:80] if m else ""


def druh_z(*texts):
    n = norm(" ".join(texts))
    if "faktur" in n:
        return "faktúra"
    if "objednav" in n:
        return "objednávka"
    if "zmluv" in n:
        return "zmluva"
    return "iné"


def zaznamy_html(soup):
    """Záznamy na stránke: riadky tabuliek a položky zoznamov/článkov (text + bunky + odkazy)."""
    out = []
    for tr in soup.find_all("tr"):
        cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all(["td", "th"])]
        if cells:
            out.append((" | ".join(cells), cells))
    for el in soup.find_all(["li", "article", "p"]):
        if el.find(["tr", "li", "article"]):
            continue
        t = " ".join(el.get_text(" ", strip=True).split())
        if 15 <= len(t) <= 400 and (DATE_RE.search(t) or MONEY_RE.search(t) or el.find("a", href=re.compile(r"\.(pdf|docx?|xlsx?)$", re.I))):
            out.append((t, [t]))
    for el in soup.select("div.item, div.row, div.zaznam, div.record, div.list-item, div.document, div.card"):
        t = " ".join(el.get_text(" ", strip=True).split())
        if 15 <= len(t) <= 700:
            out.append((t, [t]))
    return out


def doc_text(url):
    try:
        r = get(url, stream=True)
        buf = b""
        for ch in r.iter_content(65536):
            buf += ch
            if len(buf) > MAX_DOC_BYTES:
                return ""
        path = urlparse(r.url).path.lower()
        with tempfile.TemporaryDirectory() as td:
            if buf[:4] == b"%PDF":
                f = os.path.join(td, "d.pdf"); open(f, "wb").write(buf)
                o = subprocess.run(["pdftotext", "-l", "60", "-layout", f, "-"], capture_output=True, timeout=60)
                return o.stdout.decode("utf-8", "ignore")
            if buf[:2] == b"PK":  # xlsx/docx/ods
                import zipfile
                z = zipfile.ZipFile(io.BytesIO(buf)); parts = []
                for nm in z.namelist():
                    if nm.endswith((".xml",)) and ("sharedStrings" in nm or "document.xml" in nm or "content.xml" in nm or "/sheet" in nm):
                        parts.append(re.sub(r"<[^>]+>", " ", z.read(nm).decode("utf-8", "ignore")))
                return "\n".join(parts)[:400000]
            if path.endswith(".xls") or buf[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                return re.sub(rb"[^\x20-\x7e\xa0-\xff\n]", b" ", buf).decode("cp1250", "ignore")[:400000]
            return ""
    except Exception:
        return ""


def zaznamy_doc(text):
    """Riadky z PDF/XLS prehľadu: kontext 3 riadkov okolo zhody (tabuľky v PDF lámu riadky)."""
    lines = [l for l in text.splitlines() if l.strip()]
    out = []
    for i, l in enumerate(lines):
        n = norm(l)
        if IHRISKO.search(n) or re.search(r"workout|fitnes|pieskovisk|hojdac|smykl|preliezk|dopadov|zatravnovac", n) or firma_v(l):
            ctx = " ".join(" ".join(lines[max(0, i - 1):i + 2]).split())
            out.append((ctx, [l]))
    return out


def skenuj(obec):
    t0 = time.time()
    web = (obec.get("web") or "").strip()
    found, stat = [], {"stranky": 0, "doky": 0, "chyba": ""}
    if not web:
        stat["chyba"] = "bez webu"; return found, stat
    try:
        r = get(web)
    except Exception as e:
        stat["chyba"] = f"web nedostupný ({type(e).__name__})"; return found, stat
    base = r.url
    queue, seen, docs = [], set(), []

    def add_links(soup, cur, depth):
        for l in bot.links_of(soup, cur):
            u = l["url"]
            if u in seen:
                continue
            ext = urlparse(u).path.lower()
            key = norm(l["text"] + " " + l["ctx"][:120] + " " + urlparse(u).path.replace("-", " ").replace("_", " "))
            ext_ok = bot.same_site(u, base) or any(p in u for p in ("e-obce", "obce.info", "egov", "dcom", "transparent", "zverejnovanie", "mojaobec", "obcan", "unipolis", "webygroup"))
            if not ext_ok:
                continue
            if ext.endswith((".pdf", ".xls", ".xlsx", ".ods", ".docx")):
                if re.search(r"faktur|objednav|zmluv", key) and (YEAR_LINK.search(key) or depth > 0):
                    if not YEAR_LINK.search(key) or any(y in key for y in ROKY):
                        docs.append((u, druh_z(key, ext)))
                        seen.add(u)
                continue
            if ext.endswith(bot.SKIP_EXT + bot.DOC_EXT):
                continue
            pri = 0
            if depth == 0 and PAGE_HINT.search(key):
                pri = 3 if re.search(r"faktur|objednav", key) else 2
            elif depth > 0:
                ln = norm(l["text"]).strip()
                if any(y == ln or (y in ln and re.search(r"faktur|objednav|zmluv|rok", ln)) for y in ROKY):
                    pri = 2
                elif NEXT_LINK.search(ln) and re.search(r"faktur|objednav|zmluv|page|strana|pg=|start=|offset|p=", key + " " + u.lower()):
                    pri = 1
                elif re.search(r"faktur|objednav", key) and PAGE_HINT.search(norm(u)):
                    pri = 1
            if pri:
                seen.add(u); queue.append((pri, depth + 1, u, druh_z(key)))

    s = bot.soup_of(r); seen.add(base)
    add_links(s, base, 0)
    # aj titulka môže mať tabuľku (zriedka)
    for txt, cells in zaznamy_html(s):
        pass
    pages = 0
    while queue and pages < MAX_PAGES and time.time() - t0 < OBEC_BUDGET_S:
        queue.sort(key=lambda x: (-x[0], x[1]))
        pri, depth, u, druh = queue.pop(0)
        try:
            rr = get(u)
            if "html" not in rr.headers.get("content-type", "html"):
                continue
            ss = bot.soup_of(rr)
        except Exception:
            continue
        pages += 1
        title = " ".join((ss.title.get_text(" ", strip=True) if ss.title else "").split())
        d_page = druh if druh != "iné" else druh_z(title, u)
        for txt, cells in zaznamy_html(ss):
            ps = posud(txt) if len(txt) < 700 else None
            if ps and (d_page != "iné" or re.search(r"faktur|objednav|zmluv|€|\beur\b", norm(txt))):
                dat, rok = datum_z(txt)
                if rok and rok not in ROKY:
                    continue
                found.append({"druh": druh_z(txt) if druh_z(txt) != "iné" else d_page, "dodavatel": dodavatel_z(cells, txt),
                              "predmet": txt[:300], "suma": suma_z(txt), "datum": dat, "rok": rok, "url": u,
                              "kategoria": ps[1], "skore": ps[0], "hlavna": int(ps[2])})
        if depth < 3:
            add_links(ss, rr.url, depth)
        time.sleep(0.15)
    stat["stranky"] = pages
    for u, druh in docs[:MAX_DOCS]:
        if time.time() - t0 > OBEC_BUDGET_S + 30:
            break
        t = doc_text(u); stat["doky"] += 1
        for txt, cells in zaznamy_doc(t):
            ps = posud(txt)
            if ps and ps[1] == "kontrola":
                ln = norm(cells[0])
                if not (firma_v(cells[0]) or (KONTROLA.search(ln) and IHRISKO.search(ln))):
                    ps = None
            if ps:
                dat, rok = datum_z(txt)
                if not rok:
                    m = YEAR_LINK.search(u); rok = m.group(1) if m else ""
                if rok and rok not in ROKY:
                    continue
                found.append({"druh": druh, "dodavatel": dodavatel_z(cells, txt), "predmet": txt[:300],
                              "suma": suma_z(cells[0]), "datum": dat, "rok": rok, "url": u,
                              "kategoria": ps[1], "skore": ps[0], "hlavna": int(ps[2])})
    # duplicity (rovnaký text na viacerých stránkach)
    uniq, keys = [], set()
    for f in found:
        k = re.sub(r"[\d\W]+", " ", norm(f["predmet"]))[:80]
        if k not in keys:
            keys.add(k); uniq.append(f)
    return uniq, stat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--obce", default=os.path.join(ROOT, "obce.csv"))
    ap.add_argument("--kraj", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="kódy obcí oddelené čiarkou")
    ap.add_argument("--out", default=os.path.join(DATA, "kontroly_web.csv"))
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    obce = [o for o in csv.DictReader(open(a.obce, encoding="utf-8")) if (not a.kraj or o.get("kraj") == a.kraj)]
    if a.only:
        ks = set(a.only.split(",")); obce = [o for o in obce if o["kod"] in ks]
    if a.limit:
        obce = obce[:a.limit]
    print(f"obcí: {len(obce)}", flush=True)
    rows, stats, t0 = [], {"ok": 0, "chyba": 0, "s_nalezom": 0, "stranky": 0, "doky": 0}, time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        fut = {ex.submit(skenuj, o): o for o in obce}
        for i, f in enumerate(as_completed(fut), 1):
            o = fut[f]
            try:
                found, st = f.result()
            except Exception as e:
                found, st = [], {"chyba": type(e).__name__, "stranky": 0, "doky": 0}
            stats["chyba" if st.get("chyba") else "ok"] += 1
            stats["stranky"] += st.get("stranky", 0); stats["doky"] += st.get("doky", 0)
            if found:
                stats["s_nalezom"] += 1
                print(f"+ {o['nazov']} ({o['okres']}): {len(found)} | " + " ;; ".join(f"{x['rok']} {x['druh']} [{x['kategoria']}] {x['dodavatel'][:30]} {x['suma']} :: {x['predmet'][:90]}" for x in found[:4]), flush=True)
            for x in found:
                rows.append({"obec": o["nazov"], "kod": o["kod"], "okres": o["okres"], "kraj": o["kraj"], **x})
            if i % 50 == 0:
                print(f"… {i}/{len(obce)} za {int(time.time() - t0)} s, {stats}", flush=True)
    cols = ["obec", "kod", "okres", "kraj", "rok", "druh", "kategoria", "hlavna", "skore", "dodavatel", "predmet", "suma", "datum", "url"]
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    print("HOTOVO", stats, "záznamov", len(rows), f"{int(time.time() - t0)} s", flush=True)


if __name__ == "__main__":
    main()
