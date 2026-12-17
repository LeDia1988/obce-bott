"""Pre Žanettu: zaujímavosti o obciach do hlásenia v aute (kontroly, konkurencia, projekty, úradná tabuľa, IPKD).
Výstup: data/okolie_obce.json  {"obec|okres": {...}}"""
import csv, json, glob, os, re, datetime
D = os.path.join(os.path.dirname(__file__), '..', 'data')
def rd(f): return list(csv.DictReader(open(os.path.join(D, f), encoding='utf-8')))
def num(s):
    s = re.sub(r'[^\d,.-]', '', str(s or '')).replace(' ', '')
    if s.count(',') == 1 and s.count('.') == 0: s = s.replace(',', '.')
    else: s = s.replace(',', '')
    try: return float(s)
    except: return 0.0
def rok(s):
    m = re.search(r'(20\d\d)', str(s or '')); return int(m.group(1)) if m else 0
def k(o, ok): return (o or '').strip() + '|' + (ok or '').strip()
O = {}
def g(o, ok):
    key = k(o, ok); return O.setdefault(key, {'kontrola': None, 'konk': {}, 'vvz': 0, 'projekt': None, 'tabula': [], 'ipkd': None})
VVZ = re.compile(r'ver[ií]me v z[aá]bavu', re.I)
KONK = re.compile(r'playsystem|play system|play-system|octago|sport ?play|šport ?& ?play|sport ?& ?play|fun ?& ?play|bonita|sportesa|extreme sport|enjoy the ride|buglo|sukovsk|mmcit', re.I)
def firma(n):
    n = re.sub(r',?\s*(s\.\s*r\.\s*o\.|j\.\s*s\.\s*a\.|a\.\s*s\.).*$', '', n.strip(), flags=re.I)
    n = re.sub(r'\s*&\s*', '&', n)
    return {'SPORT PLAY': 'Sport&Play', 'SPORT&PLAY': 'Sport&Play', 'ŠPORT&PLAY': 'Sport&Play', 'FUN&PLAY': 'Fun&Play', 'OCTAGO CORPORATION': 'Octago', 'PLAYSYSTEM': 'Playsystem', 'SPORT PLAY': 'Sport Play', 'BONITA GROUP SERVICE SK': 'Bonita', 'EXTREME SPORT FABRIK': 'Extreme Sport', 'FUN & PLAY': 'Fun & Play', 'SPORTESA': 'Sportesa'}.get(n.upper(), n)
# kontroly a doklady k ihriskám
for r in rd('ihriska_doklady.csv'):
    if not r['obec']: continue
    x = g(r['obec'], r['okres']); y = rok(r['rok'] or r['datum']); dod = (r['dodavatel'] or '').strip()
    if r['kategoria'] == 'kontrola':
        if not x['kontrola'] or y > x['kontrola']['rok']: x['kontrola'] = {'rok': y, 'firma': firma(dod) if dod and dod != 's.r.o.' else ''}
    elif dod and dod != 's.r.o.':
        if VVZ.search(dod): x['vvz'] += 1
        elif KONK.search(dod):
            f = firma(dod); c = x['konk'].setdefault(f, {'n': 0, 'suma': 0, 'rok': 0}); c['n'] += 1; c['suma'] += num(r['suma']); c['rok'] = max(c['rok'], y)
for r in rd('kontroly_obce.csv'):
    x = g(r['obec'], r['okres']); y = rok(r['rok'])
    if not x['kontrola'] or y > x['kontrola']['rok']: x['kontrola'] = {'rok': y, 'firma': firma(r['dodavatel']) if r['dodavatel'] else ''}
# zmluvy firiem v CRZ (konkurencia, VVZ)
for r in rd('historia_firmy.csv'):
    if not r['obec']: continue
    x = g(r['obec'], r['okres'])
    if VVZ.search(r['firma'] + ' ' + r['dodavatel_v_crz']): x['vvz'] += 1; continue
    if r['typ'] != 'konkurencia': continue
    f = firma(r['firma']); c = x['konk'].setdefault(f, {'n': 0, 'suma': 0, 'rok': 0}); c['n'] += 1; c['suma'] += num(r['suma']); c['rok'] = max(c['rok'], rok(r['datum']))
# rozbehnuté projekty (register príležitostí)
for r in rd('register.csv'):
    if not r['obec'] or r['priorita'] not in ('A', 'B'): continue
    x = g(r['obec'], r['okres'])
    if not x['projekt'] or r['priorita'] < x['projekt']['p']:
        x['projekt'] = {'p': r['priorita'], 'co': r['investor_projekt'].split('–')[-1].strip()[:110], 'stav': r['stav'].split('(')[0].split(';')[0].strip()[:90]}
# schválené IPKD
for r in rd('ipkd_schvalene.csv'):
    x = g(r['nazov'], r['okres'])
    if not x['ipkd'] or rok(r['rok']) > x['ipkd']['rok']: x['ipkd'] = {'rok': rok(r['rok']), 'suma': num(r['suma'])}
# úradná tabuľa za 30 dní: dokumenty s ihriskom / dotáciou
hr = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
for f in sorted(glob.glob(os.path.join(D, 'daily', '*.json'))):
    if os.path.basename(f)[:10] < hr: continue
    try: d = json.load(open(f, encoding='utf-8'))
    except Exception: continue
    for n in d.get('nalezy', []):
        t = [t for t in n.get('temy', []) if re.search(r'ihrisk|workout|šport|dotáci', t, re.I)]
        ti = (n.get('title') or '').strip()
        if not t or not n.get('obec') or re.match(r'^(nový text|aktualit|oznam$|úvod)', ti, re.I): continue
        x = g(n['obec'], n.get('okres', '')); x['tabula'].append({'d': d.get('datum', os.path.basename(f)[:10]), 'title': (n.get('title') or '')[:100], 'temy': t[:2]})
out = {}
for key, x in O.items():
    u = {}; [u.setdefault(t['title'], t) for t in x['tabula']]; x['tabula'] = list(u.values())[-3:]
    x['konk'] = dict(sorted(x['konk'].items(), key=lambda a: -a[1]['n'])[:3])
    if x['kontrola'] or x['konk'] or x['projekt'] or x['tabula'] or x['ipkd'] or x['vvz']: out[key] = x
json.dump(out, open(os.path.join(D, 'okolie_obce.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print(len(out), 'obcí')
