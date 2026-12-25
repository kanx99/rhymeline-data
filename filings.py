"""美股公司每天的重大事件申報（8-K）→ events.tsv：代號、日期、種類、參數、來源（公司編號/文件編號）。
種類由申報的項目決定，換執行長那類再看本文。查詢要附聯絡信箱，從環境變數 SEC_UA 讀，沒有就跳過。
用法：python3 filings.py [從哪天 YYYY-MM-DD]，不寫就是最近五天。"""
import concurrent.futures as C, datetime as dt, html, json, os, pathlib, re, sys, threading, time, urllib.request
OUT = pathlib.Path(__file__).parent / 'events.tsv'; UA = os.environ.get('SEC_UA', '').strip()
lock = threading.Lock(); last = [0.0]
def get(u):
    for n in range(3):
        with lock:   # 規定每秒 10 次以內，這裡 5 次
            time.sleep(max(0, last[0] + .2 - time.time())); last[0] = time.time()
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=40).read()
        except Exception:
            if n == 2: raise
            time.sleep(3 * (n + 1))
SIMPLE = {'1.05': 'hack', '3.01': 'delist', '4.02': 'restate', '5.01': 'control'}
READ = {'1.03': r'Bankruptcy or Receivership', '2.01': r'Completion of Acquisition or Disposition of Assets', '2.05': r'Costs Associated with Exit or Disposal Activities', '2.06': r'Material Impairments?', '5.02': r'Departure of Directors[^.]{0,220}(?:Officers?|Arrangements? of Certain Officers)'}
GAP = dict(delist=120, restate=200, control=60, exit=60, cut=45, impair=60, bankrupt=200, gm=60)
def text(b):
    b = re.sub(r'(?is)<(script|style|ix:header).*?</\1>', ' ', b.decode('utf8', 'replace'))
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', b)))
def body(t, title):
    for m in re.finditer(title + r'\W*', t, re.I):
        s = re.split(r'\bItem\s+\d\.\d\d|\bSIGNATURES?\b', t[m.end():m.end() + 6000])[0][:3500]
        if len(s) > 120: return s
    return ''
PEOPLE = r'(?:workforce|employees|headcount|personnel|staff|work force|positions)'
def cut(b):
    """裁員比例或人數；同一份寫了好幾個不同的比例就不寫。"""
    p = {m[1] for m in re.finditer(r'(\d{1,2}(?:\.\d)?)\s?%\s+of\s+(?:the\s+|its\s+|our\s+)?(?:[\w’\']+\s+){0,5}?' + PEOPLE, b, re.I)}
    if len(p) == 1: return p.pop() + '%'
    m = None if p else re.search(r'(?:approximately|about|up to|roughly|of)\s+([\d,]{2,7})\s+(?:\w+\s+){0,3}(?:employees|positions|jobs|roles|associates|team members)', b, re.I)
    return m[1].replace(',', '') if m and not re.fullmatch(r'(19|20)\d\d', m[1]) else ''
def money(b):
    v = [float(m[1].replace(',', '')) * {'million': 1e6, 'billion': 1e9}[m[2].lower()] for m in re.finditer(r'\$\s?(\d[\d,]*(?:\.\d+)?)\s*(million|billion)', b, re.I)]
    return f'{max(v):.0f}' if v else ''
CEO = r'(?<!Vice )(?:Chief Executive Officer|\bCEO\b)'
def boss(b):
    """本文真的在說執行長上任或離開，不是薪酬或別的主管向執行長報告。"""
    up = r'(?:appointed|elected|named|promoted|succeed(?:s|ed)?)'; out = r'(?:resign(?:ed|ation|s)?|step(?:ped|ping)? down|retire(?:d|ment|s)?|terminated|ceased? to serve|departure|transition(?:ed)?(?: from)?)'
    other = r'report(?:s|ing)? to|Chief (?:Financial|Operating|Accounting|Legal|Medical|Technology|Commercial|Scientific|Revenue|Marketing|People|Product)|Principal (?:Financial|Accounting)|Vice President|subsidiary|division|assistant|advis[eo]r|by the|with the'
    for s in re.split(r'(?<=[a-z\)”"])\.\s+(?=[A-Z])', b):
        for v in (up, out):
            for m in re.finditer(v + r'([^.;]{0,140}?)' + CEO, s):
                if re.search(other, m[1], re.I): continue
                # 「任命現任執行長某某去做別的」不是換執行長
                if v == up and re.search(r'(?<!as )(?<!as the )(?:Company[’\']s|\bits|\bour|current)\b(?:(?!\bas\b).)*$', m[1]): continue
                return True
        for m in re.finditer(CEO + r'([^.;]{0,60}?)\b(?:resigned|will resign|notified|informed|will retire|will step down|stepped down|has retired)\b', s):
            if not re.search(other, m[1], re.I): return True
    return False
def events(hit):
    s = hit['_source']; I = set(s['items']); cik = s['ciks'][0].lstrip('0'); acc, doc = hit['_id'].split(':', 1)
    d = s.get('period_ending') or s['file_date']; f = s['file_date']
    if not (0 <= (dt.date.fromisoformat(f) - dt.date.fromisoformat(d)).days <= 60): d = f
    o = [(k, '') for i, k in SIMPLE.items() if i in I]
    if I & set(READ):
        t = text(get(f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-", "")}/{doc}'))
        for i in sorted(I & set(READ)):
            b = body(t, READ[i])
            if i == '1.03':
                m = re.search(r'chapter\s+(7|11|15)\b', b or t, re.I); o.append(('bankrupt', m[1] if m else ''))
            elif i == '2.05': a = cut(b); o.append(('cut' if a else 'exit', a))
            elif i == '2.06': o.append(('impair', money(b)))
            elif i == '2.01':
                x = re.search(r'\b(?:completed|consummated|closed)\b[^.]{0,80}\b(sale|divestiture|disposition|spin-?off|acquisition|merger|purchase|combination)\b', b, re.I)
                if x: o.append(('sold' if re.match('sale|div|disp|spin', x[1], re.I) else 'bought', ''))
            elif boss(b): o.append(('gm', ''))
    return d.replace('-', ''), o, f'{cik}/{acc.replace("-", "")}'
def day(x):
    H = []; n = 0
    while True:
        j = json.loads(get(f'https://efts.sec.gov/LATEST/search-index?forms=8-K&dateRange=custom&startdt={x}&enddt={x}&from={n}'))['hits']
        H += j['hits']; n += 100
        if n >= j['total']['value'] or not j['hits']: return H
def collect(first=None):
    if not UA: return 0, [('美股申報', '沒有設定聯絡信箱，跳過')]
    old = OUT.read_text().splitlines(); bad = []; new = []
    try:
        T = {}
        for c, _, t, e in json.loads(get('https://www.sec.gov/files/company_tickers_exchange.json'))['data']:
            if e and e != 'OTC': T.setdefault(str(c), []).append(t.replace('-', '.'))
        today = dt.datetime.now(dt.timezone.utc).date(); a = dt.date.fromisoformat(first) if first else today - dt.timedelta(5)
        days = [a + dt.timedelta(i) for i in range((today - a).days + 1)]; days = [x for x in days if x.weekday() < 5]
        with C.ThreadPoolExecutor(6) as X:
            hits = {h['_source']['adsh']: h for H in X.map(day, days) for h in H if h['_source']['form'] == '8-K' and h['_source']['file_type'] == '8-K'}
            hits = [h for h in hits.values() if h['_source']['ciks'][0].lstrip('0') in T and set(h['_source']['items']) & (set(SIMPLE) | set(READ))]
            done = {l.split('\t')[4] for l in old}; near = {}
            for l in old:
                c, d, k, *_ = l.split('\t'); near.setdefault((c, k), []).append(d)
            hits = [h for h in hits if f"{h['_source']['ciks'][0].lstrip('0')}/{h['_source']['adsh'].replace('-', '')}" not in done]
            jobs = {X.submit(events, h): h['_source']['adsh'] for h in hits}
            got = []
            for j in C.as_completed(jobs):
                try: got.append(j.result())
                except Exception as e: bad.append(('美股申報 ' + jobs[j], type(e).__name__))
        num = lambda d: dt.date(int(d[:4]), int(d[4:6]), int(d[6:])).toordinal()
        for d, o, src in sorted(got):
            for k, v in o:
                for t in T[src.split('/')[0]]:
                    if len(t) == 5 and t[-1] in 'WURZGHLMNOPI' and any(x != t and t.startswith(x) for x in T[src.split('/')[0]]): continue   # 權證、單位、公司債
                    if '.' in t and t not in ('BRK.A', 'BRK.B', 'BF.A', 'BF.B') and re.search(r'\.(P|W|U|R)', t): continue
                    if any(abs(num(d) - num(x)) < GAP.get(k, 12) for x in near.get((t, k), [])): continue
                    near.setdefault((t, k), []).append(d); new.append('\t'.join((t, d, k, v, src)))
    except Exception as e: bad.append(('美股申報', f'{type(e).__name__}: {str(e)[:120]}'))
    if new: OUT.write_text('\n'.join(sorted(old + new, key=lambda l: (l.split('\t')[1], l))) + '\n')
    return len(new), bad
if __name__ == '__main__':
    n, bad = collect(*sys.argv[1:2]); print('新申報', n); [print('沒更新', *b) for b in bad[:20]]
