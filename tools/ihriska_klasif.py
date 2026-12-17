"""Klasifikátor dokladov (zmluva, objednávka, faktúra) súvisiacich s ihriskami.

klasif(text) -> (skore, kategoria, kontrola_hlavna)
  skore >= PRAH  => doklad patrí k ihriskám
  kategoria: kontrola / prvky a montáž / doplnenie / oprava / dopadová plocha / multifunkčné /
             oplotenie a mobiliár / projekt / prevádzkový poriadok / iné ihrisko
"""
import re, unicodedata


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


PRAH = 5

# kotvy: čo robí z dokladu „ihrisko“ (aspoň jedna musí byť)
KOTVY = [
    (r"detsk\w* ihrisk|ihrisk\w* pre (deti|kazde)|inkluzivn\w* ihrisk|rodinka", 6),
    (r"multifunkcn\w* (ihrisk|sportov|ploch)|viacucelov\w* ihrisk|mfi\b", 6),
    (r"workout|street ?workout|fitnes\w* (prvk|zostav|ihrisk|park|zon|stroj)|vonkajs\w* fitnes|outdoor\w* fitnes|kalistenik", 6),
    (r"sportov\w* ihrisk|futbalov\w* ihrisk(?! .*stadion)|volejbal\w* ihrisk|basketbal\w* ihrisk|tenisov\w* (kurt|ihrisk)|ihrisk\w* s umel", 5),
    (r"\bihrisk|\bihrisko\b", 4),
    (r"hraci\w* prvk|hracie prvky|herne prvky|hernych prvkov|hraci\w* zostav|hraci\w* (vez|dom)", 5),
    (r"pieskovisk|smykl|hojdac|preliezk|kolotoc|prevazovac|lanov\w* (pyramid|kock|draha|prvok|zostav)|pruzinov\w* hojd|trampolin|hniezd\w* hojd", 5),
    (r"pumptrack|skatepark|dopravn\w* ihrisk", 5),
    (r"dopadov\w* plo|tlmiac\w* (dlazb|plo|povrch)|zatravnovac\w* rohoz|epdm|gumen\w* (dlazb|dlazd|rohoz)|liaty gumov", 3),
    (r"mantinel|umel\w* (trav|povrch)|polyuretanov\w* povrch|tartan", 2),
]
KOTVY = [(re.compile(p), w) for p, w in KOTVY]

# kategórie (prvá zhoda vyhráva, poradie je dôležité)
KATEG = [
    ("kontrola", r"kontrol|reviz|prehliad|inspekc|posud\w* (bezpec|stav)|audit bezpec|certifikac"),
    ("prevádzkový poriadok", r"prevadzkov\w* poriad|informacn\w* tabul\w* (ihrisk|s prevadz)"),
    ("projekt", r"ziadost\w* o (dotaci|prispev|nfp)|priprav\w* (podklad|ziadost)|spracovan\w* ziadost|projektov\w* dokument|projekt (stavby|ihrisk|pre)|\bstud(ia|ie|iu)\b|architektonick|vizualizac|situacn\w* vykres|vypracovan\w* (pd|projekt|dokument)|inzinier"),
    ("oprava", r"oprav|vymen|servis|udrzb|udrziav|naterov|nater|renovac|sanac|obnov\w* (hrac|prvk|nater)|lan[ao]\b|lan |siet\w* (na|pre)|sedak|retaz|uchyt|nahradn\w* diel"),
    ("prvky a montáž", r"(dodani|dodavk|montaz|osaden|instalac)\w*.{0,60}(hraci\w* prvk|hern\w* prvk|hracie prvky|workout|fitnes)"),
    ("doplnenie", r"doplnen|rozsiren|doplnk|pridan\w* prvk|dalsi\w* prvk"),
    ("dopadová plocha", r"dopadov\w* plo|tlmiac|zatravnovac|epdm|gumen\w* (dlazb|dlazd|rohoz)|liaty gumov|kamienk|piesok|piesk\w* do|kacirk|kurovina|stiepk"),
    ("multifunkčné", r"multifunkcn|viacucelov|mantinel|umel\w* (trav|povrch)|polyuretan|tartan|branky|basketbal\w* kos|volejbal\w* siet|osvetlen\w* (ihrisk|mfi)"),
    ("oplotenie a mobiliár", r"oploten|plot\b|plotov|brana|branka|lavic|odpadkov\w* kos|smetn\w* nadob|stol|pergol|altan|pristres|stojan na bicyk|mobiliar|tienen|slnecn\w* plachtovin"),
    ("prvky a montáž", r"dodani|dodavk|montaz|osaden|instalac|vybudovan|vystavb|zhotoven|realizac|vybaven|revitaliz|rekonstruk|modernizac|kupn\w* zmluv|nakup|hraci\w* prvk|hracie prvky|herne prvky|zostav|workout|fitnes|pieskovisk|smykl|hojdac|preliezk|kolotoc"),
]
KATEG = [(n, re.compile(p)) for n, p in KATEG]

HLAVNA = re.compile(r"hlavn\w* (rocn\w* )?(kontrol|prehliad)|rocn\w* (hlavn\w* )?(kontrol|prehliad|reviz)|kontrol\w* (detsk\w* )?ihrisk|reviz\w* (detsk\w* )?ihrisk|kontrol\w* (bezpecnost|zariaden)\w* (detsk\w* )?ihrisk")

# zjavne nesúvisiace (silné mínusy)
NEG = [
    (r"kosen|mulcovan|zimn\w* udrzb|odhrn|posyp", -6),
    (r"elektrin|elektric\w* energ|plyn|teplo|vod\w* a stoc|vodne|stocne|energi", -6),
    (r"futbalov\w* klub|telovychovn\w* jednot|\btj\b|\bofk\b|\bfk\b|sportov\w* klub|na cinnost|cinnost klubu|na prevadzku klubu|clenske|startovn|rozhodc|sudcov|transfer hrac|registrac\w* hrac", -6),
    (r"parkovisk|parkovac|chodnik(?!.*ihrisk)|komunikac|cest[ay]\b|most\b|kanaliz|vodovod|verejn\w* osvetlen", -5),
    (r"\bjasl|materinsk\w* centr(?!.*ihrisk)", -3),
    (r"\bnajom|prenaj|vypozic|poisten|poistn|vecn\w* bremen|pravn\w* sluz|uver|leasing", -6),
    (r"stadion(?!.*ihrisk)|zabav|maskot|hudb|ozvucen|program (otvoren|slavnost)|lanovk|sedackov|vlek|tribun|stravovan|catering|obcerstv|tombol|cen[ay] do sutaz|pohar\w* (pre|vitaz)|medail|dres|lopt\w* (pre klub)|autobus|doprav[ay] (ziakov|deti)", -5),
    (r"hasiac|komin|bleskozvod|vytah|kotol|tlakov|elektroinstal|revizi\w* elektr|revizi\w* plyn|ochrann\w* pomock|bozp|pozarn", -8),
    (r"skolsk\w* (stravovan|jedalen)|jedalen|kuchyn|uciteln|plat[y]? zamestn", -5),
    (r"dotaci\w* (na|pre) (cinnost|cestovne|sportov\w* klub)|poskytnut\w* dotaci\w* (pre|obcianske|tj|fk)", -5),
]
NEG = [(re.compile(p), w) for p, w in NEG]


def klasif(text):
    n = norm(text)
    sk = 0
    for rx, w in KOTVY:
        if rx.search(n):
            sk = max(sk, w)
    if sk == 0:
        return 0, "", False
    # bonus za pozitívne slová činnosti
    if re.search(r"kontrol|reviz|prehliad|dodani|montaz|doplnen|oprav|vymen|dopadov|oploten", n):
        sk += 2
    for rx, w in NEG:
        if rx.search(n):
            sk += w
    kat = "iné ihrisko"
    for name, rx in KATEG:
        if rx.search(n):
            kat = name
            break
    hl = kat == "kontrola" and not re.search(r"stavebn\w* dozor|kontroln\w* den|kolaudac|technick\w* dozor", n)
    if kat == "kontrola" and not hl and re.search(r"stavebn\w* dozor|technick\w* dozor|kontroln\w* den|kolaudac", n):
        kat = "projekt" if re.search(r"projekt", n) else "prvky a montáž"
    return sk, kat, hl


def ok(text):
    return klasif(text)[0] >= PRAH
