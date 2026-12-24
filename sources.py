"""指標清單：只收授權寫明可以重用的來源。加一個指標＝加一行 add(...)；fn 回傳 [(YYYYMMDD, 數值), ...]。

fear=True：市場恐慌時這個指標通常在高點（大盤底對照它的高點）。
lag：資料日期之後大約幾天才公布（月資料的日期一律用該月最後一天）。
"""
import calendar, csv, datetime as dt, functools, hashlib, html, io, json, math, re, threading, time
import pathlib, urllib.error, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

UA = {'User-Agent': 'generic-data-client/1.0'}
_locks, _guard, _wiki = {}, threading.Lock(), threading.Lock()
START = '20000101'

CACHE = pathlib.Path(__file__).parent / '.cache'

def _get(url, body=None):
    """同一天重跑直接用快取，不重複打擾對方網站。"""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"{dt.date.today()}-{hashlib.sha1(url.encode() + (body or b'')).hexdigest()[:16]}"
    if f.exists(): return f.read_bytes()
    b = _fetch(url, body); f.write_bytes(b); return b

def _fetch(url, body=None, tries=3, timeout=20):
    url = urllib.parse.quote(url, safe=":/?&=%$,()'")
    if 'wikimedia' in url:  # 維基一次只問一個
        with _wiki: time.sleep(.5); return _open(url, body, tries, timeout)
    return _open(url, body, tries, timeout)

_slow = {}  # 網站 → 連不上幾次；三次就當天不再試

def _open(url, body, tries, timeout):
    host = urllib.parse.urlsplit(url).netloc
    for i in range(tries):
        if _slow.get(host, 0) >= 3: raise ConnectionError(f'{host} 連不上')
        try:
            h = dict(UA, **({'content-type': 'application/json'} if body else {}))
            return urllib.request.urlopen(urllib.request.Request(url, body, h), timeout=timeout).read()
        except Exception as e:
            if not isinstance(e, urllib.error.HTTPError): _slow[host] = _slow.get(host, 0) + 1
            if i == tries - 1: raise
            time.sleep((8 if getattr(e, 'code', 0) == 429 else 1.5) * (i + 1))

def once(fn):
    """同一份檔案很多指標共用，只抓一次。"""
    c = {}
    @functools.wraps(fn)
    def w(*a):
        k = (fn.__name__, a)
        with _guard: lock = _locks.setdefault(k, threading.Lock())
        with lock:
            if a not in c:
                try: c[a] = fn(*a)
                except Exception as e: c[a] = e  # 失敗也記住，不讓每張圖各等一次
            if isinstance(c[a], Exception): raise c[a]
            return c[a]
    return w

@once
def raw(url): return _get(url)
def text(url):
    b = raw(url)
    try: return b.decode('utf-8-sig')
    except UnicodeDecodeError: return b.decode('big5', 'ignore')
def rows(url): return list(csv.DictReader(io.StringIO(text(url))))
def js(url): return json.loads(text(url))
def num(x):
    try: v = float(str(x).replace(',', '').strip())
    except ValueError: return None
    return v if math.isfinite(v) else None
def eom(y, m): return f'{int(y):04}{int(m):02}{calendar.monthrange(int(y), int(m))[1]:02}'
def d8(s): return re.sub(r'\D', '', s)[:8]
def roc(s): s = s.zfill(5); return eom(int(s[:-2]) + 1911, s[-2:])

@once
def govlink(i, pat):
    s = text(f'https://data.gov.tw/dataset/{i}').replace('\\u002F', '/').replace('\\u0026', '&')
    for u in re.findall(r'https?://[^"\\<> ]+', html.unescape(s)):
        if re.search(pat, u): return u
    raise LookupError(f'data.gov.tw {i} 找不到下載網址')

# ---- 序列運算 ----
def ago(d, m):
    """d 往前 m 個月的年月（YYYYMM）。"""
    k = int(d[:4]) * 12 + int(d[4:6]) - 1 - m; return f'{k // 12:04}{k % 12 + 1:02}'
def yoy(p):
    """月資料年增率：對去年同月，缺月就跳過，不能用「往前數 12 筆」。"""
    p = sorted(p); m = {d[:6]: v for d, v in p}
    return [(d, (v / m[ago(d, 12)] - 1) * 100) for d, v in p if m.get(ago(d, 12), 0) > 0]
def diff(p):
    p = sorted(p); m = {d[:6]: v for d, v in p}
    return [(d, v - m[ago(d, 1)]) for d, v in p if ago(d, 1) in m]
def ma(p, n): p = sorted(p); return [(p[i][0], sum(v for _, v in p[i - n + 1:i + 1]) / n) for i in range(n - 1, len(p))]
def join(a, b, f): m = dict(b); return [(d, f(v, m[d])) for d, v in a if d in m]
def scale(p, k): return [(d, v * k) for d, v in p]

# ---- 各來源 ----
def treasury(col):
    now = dt.date.today().year
    out = []
    U = [f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv' for y in range(2000, now + 1)]
    with ThreadPoolExecutor(6) as x: T = list(x.map(rows, U))
    for t in T:
        for r in t:
            v = num(r.get(col, '')); m, d, yy = r['Date'].split('/')
            if v is not None: out.append((yy + m + d, v))
    return out
def spread(a, b): return join(treasury(a), treasury(b), lambda x, y: x - y)
def ofr(col): return [(d8(r['Date']), num(r[col])) for r in rows('https://www.financialresearch.gov/financial-stress-index/data/fsi.csv')]
def h10(code):
    s = text(f'https://www.federalreserve.gov/releases/h10/hist/dat00_{code}.htm'); out = []
    mon = {m.upper(): i for i, m in enumerate(calendar.month_abbr) if m}
    for a, b in re.findall(r'>\s*(\d{1,2}-[A-Za-z]{3}-\d{2,4})\s*</t[hd]>\s*<td[^>]*>\s*([\d.]+)', s):
        d, m, y = a.split('-'); out.append((f'{int(y) % 100 + 2000}{mon[m.upper()]:02}{int(d):02}', float(b)))
    return out
def nyfed_rate(t, key='percentRate', since='2000-07-03'):
    sec = 'secured' if t in ('sofr',) else 'unsecured'
    return [(d8(r['effectiveDate']), num(r.get(key))) for r in js(f'https://markets.newyorkfed.org/api/rates/{sec}/{t}/search.json?startDate={since}&endDate={dt.date.today()}')['refRates']]
def rrp():
    m = {}
    for r in js('https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate=2013-09-23')['repo']['operations']:
        d = d8(r['operationDate']); m[d] = m.get(d, 0) + (num(r.get('totalAmtAccepted')) or 0) / 1e9
    return list(m.items())
def soma(): return [(d8(r['asOfDate']), num(r['total']) / 1e12) for r in js('https://markets.newyorkfed.org/api/soma/summary.json')['soma']['summary'] if num(r.get('total'))]
@once
def fiscal(path, fields, flt=''):
    out, page = [], 1
    while True:
        j = json.loads(_get(f'https://api.fiscaldata.treasury.gov/services/api/fiscal_service/{path}?fields={fields}{flt}&page[size]=10000&page[number]={page}&sort=record_date'.replace('[', '%5B').replace(']', '%5D')))
        out += j['data']
        if page >= j['meta']['total-pages']: return out
        page += 1
def tga():
    m = {}
    for r in fiscal('v1/accounting/dts/operating_cash_balance', 'record_date,account_type,close_today_bal,open_today_bal'):
        t = r['account_type']; v = num(r['close_today_bal'])
        if 'Closing Balance' in t: v = num(r['open_today_bal']) if v is None else v
        elif t not in ('Federal Reserve Account', 'Treasury General Account (TGA)'): continue
        if v: m[d8(r['record_date'])] = v / 1000
    return list(m.items())
def debt(): return [(d8(r['record_date']), num(r['tot_pub_debt_out_amt']) / 1e12) for r in fiscal('v2/accounting/od/debt_to_penny', 'record_date,tot_pub_debt_out_amt') if num(r['tot_pub_debt_out_amt'])]

BLS = ['CUUR0000SA0', 'CUUR0000SA0L1E', 'LNS14000000', 'CES0000000001', 'CES0500000003', 'WPUFD4', 'APU000074714', 'APU0000708111', 'JTS000000000000000JOL', 'JTS000000000000000QUR', 'LNS11300000', 'CES0500000002', 'APU0000703112', 'CUUR0000SEHA', 'CUUR0000SETB01', 'LNS13327709']
@once
def bls_all():
    m, y1 = {}, dt.date.today().year
    for a in range(1998, y1 + 1, 10):
        j = json.loads(_get('https://api.bls.gov/publicAPI/v1/timeseries/data/', json.dumps({'seriesid': BLS, 'startyear': str(a), 'endyear': str(min(a + 9, y1))}).encode()))
        if j['status'] != 'REQUEST_SUCCEEDED': raise RuntimeError(j['message'])
        for s in j['Results']['series']:
            for r in s['data']:
                if r['period'] <= 'M12' and num(r['value']) is not None: m.setdefault(s['seriesID'], []).append((eom(r['year'], r['period'][1:]), num(r['value'])))
    return {k: sorted(set(v)) for k, v in m.items()}
def bls(k): return bls_all()[k]

@once
def cftc(ds, code):
    return js(f"https://publicreporting.cftc.gov/resource/{ds}.json?$limit=5000&cftc_contract_market_code={code}&$order=report_date_as_yyyy_mm_dd")
def cot(code, who='lev_money'):
    out = []
    for r in cftc('gpe5-46if', code):
        l, s, o = (num(r.get(k)) for k in (f'{who}_positions_long', f'{who}_positions_short', 'open_interest_all'))
        if None not in (l, s) and o: out.append((d8(r['report_date_as_yyyy_mm_dd']), (l - s) / o * 100))
    return out
def pcr():
    """期交所臺指選擇權買賣權未平倉量比率。一次給一個月；抓過的月份留在 .cache/pcr/，只重抓最近兩個月。"""
    d = CACHE / 'pcr'; d.mkdir(parents=True, exist_ok=True); t = dt.date.today(); out = []
    for k in range(t.year * 12 + t.month - 1, 2002 * 12 - 1, -1):
        y, m = k // 12, k % 12 + 1; f = d / f'{y}{m:02}.csv'
        if not f.exists() or t.year * 12 + t.month - 1 - k < 2:
            last = t if (y, m) == (t.year, t.month) else dt.date(y, m, calendar.monthrange(y, m)[1])
            q = urllib.parse.urlencode(dict(queryStartDate=f'{y}/{m:02}/01', queryEndDate=last.strftime('%Y/%m/%d'), down_type='')).encode()
            b = urllib.request.urlopen(urllib.request.Request('https://www.taifex.com.tw/cht/3/pcRatioDown', q, UA), timeout=30).read()
            if '買賣權未平倉量比率' not in b.decode('cp950', 'ignore'): raise ValueError(f'期交所 {y}-{m} 格式不對')
            f.write_bytes(b); time.sleep(1.2)
        for r in csv.reader(io.StringIO(f.read_bytes().decode('cp950', 'ignore'))):
            if len(r) > 6 and r[0][:2] == '20' and num(r[6]) is not None: out.append((''.join(x.zfill(2) for x in r[0].split('/')), num(r[6])))
    return out
def cotl(code):
    out = []
    for r in cftc('6dca-aqww', code):
        l, s, o = (num(r.get(k)) for k in ('noncomm_positions_long_all', 'noncomm_positions_short_all', 'open_interest_all'))
        if None not in (l, s) and o: out.append((d8(r['report_date_as_yyyy_mm_dd']), (l - s) / o * 100))
    return out

def wiki(page, lang='en'):
    j = js(f'https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/{lang}.wikipedia/all-access/user/{urllib.parse.quote(page, safe="")}/daily/20150701/{dt.date.today():%Y%m%d}')
    return ma([(r['timestamp'][:8], r['views']) for r in j['items']], 7)
def fdic():
    m = {}
    for r in js('https://api.fdic.gov/banks/failures?fields=FAILDATE,QBFASSET&limit=10000&sort_by=FAILDATE&sort_order=DESC')['data']:
        a, _, y = r['data']['FAILDATE'].split('/'); k = eom(y, a); m[k] = m.get(k, 0) + 1
    t = dt.date.today(); P = [eom(y, x) for y in range(1999, t.year + 1) for x in range(1, 13) if (y, x) < (t.year, t.month)]
    p = [(k, m.get(k, 0)) for k in P]; return [(p[i][0], sum(v for _, v in p[i - 11:i + 1])) for i in range(11, len(p))]
@once
def quakes(box):
    out = {}
    for a in range(2000, dt.date.today().year + 1, 7):
        for r in csv.DictReader(io.StringIO(_get(f'https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&starttime={a}-01-01&endtime={a + 7}-01-01{box}').decode())):
            k = eom(r['time'][:4], r['time'][5:7]); out[k] = out.get(k, 0) + 1
    t = dt.date.today(); return [(k, out.get(k, 0)) for k in (eom(y, x) for y in range(2000, t.year + 1) for x in range(1, 13) if (y, x) < (t.year, t.month))]
def sun(): return [(eom(*r['time-tag'].split('-')), r['observed_swpc_ssn']) for r in js('https://services.swpc.noaa.gov/json/solar-cycle/observed-solar-cycle-indices.json') if r['observed_swpc_ssn'] >= 0]
def epu(): return ma([(r['year'] + r['month'].zfill(2) + r['day'].zfill(2), num(r['daily_policy_index'])) for r in rows('https://www.policyuncertainty.com/media/All_Daily_Policy_Data.csv') if num(r['daily_policy_index']) is not None], 30)
def fhfa(place): return yoy([(eom(r['yr'], r['period']), num(r['index_nsa'])) for r in rows('https://www.fhfa.gov/hpi/download/monthly/hpi_master.csv') if r['frequency'] == 'monthly' and r['hpi_type'] == 'traditional' and r['hpi_flavor'] == 'purchase-only' and r['place_name'] == place])
@once
def moea():
    m = {}
    for r in rows('https://service.moea.gov.tw/EE520/opendata/d.csv'):
        if num(r['統計值(指數)']) is not None: m.setdefault((r['統計項目'], r['行業別'].strip()), []).append((roc(r['資料期(民國年)']), num(r['統計值(指數)'])))
    return {k: sorted(v) for k, v in m.items()}
def ip(name):
    if ('生產指數', name) not in moea(): raise LookupError(name + ' 沒有；有 ' + '、'.join(sorted({k[1] for k in moea() if '電' in k[1] or '半導' in k[1] or '製造' in k[1] or '總' in k[1]})[:40]))
    return yoy(moea()['生產指數', name])
def oni():
    s = 'DJF JFM FMA MAM AMJ MJJ JJA JAS ASO SON OND NDJ'.split()
    return [(eom(y, s.index(q) + 1), float(v)) for q, y, _, v in (l.split() for l in text('https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt').splitlines()[1:])]
def moon():
    out, d = [], dt.date(2000, 1, 1)
    while d <= dt.date.today():
        ph = ((d - dt.date(2000, 1, 6)).days - .76) / 29.530588 % 1
        out.append((f'{d:%Y%m%d}', (1 - math.cos(2 * math.pi * ph)) * 50)); d += dt.timedelta(1)
    return out

CB = 'https://www.cbc.gov.tw/public/data/OpenData/經研處/'
def cbc(f, col): return [(eom(*re.split('M', next(iter(r.values())))), num(r[col])) for r in rows(CB + f + '.csv') if num(r[col]) is not None]
def ntd(): return [(r['日期'], num(r['NTD_USD'])) for r in js('https://cpx.cbc.gov.tw/api/OpenData/FTDOpenData_Day')]
def reserves(): return [(eom(*r['日期'].split('.')), num(r['金額'])) for r in rows('https://www.cbc.gov.tw/public/data/OpenData/WebF3.csv')]
def discount():
    p = sorted((''.join(x.zfill(2) for x in r['調整日期'].split('/')), num(r['重貼現率'])) for r in rows('https://www.cbc.gov.tw/Public/Data/opendata/webF1.csv')); t = dt.date.today(); out = []
    for k in (eom(y, m) for y in range(2001, t.year + 1) for m in range(1, 13) if (y, m) < (t.year, t.month)):
        v = [x for d, x in p if d <= k]
        if v: out.append((k, v[-1]))
    return out
def pmi(c): return [(eom(r['Date'][:4], r['Date'][4:]), num(r[c])) for r in rows(govlink(6100, r'ws\.ndc\.gov\.tw/Download')) if num(r[c]) is not None]
@once
def ndc_files():
    z = zipfile.ZipFile(io.BytesIO(raw(govlink(6099, r'ws\.ndc\.gov\.tw/Download')))); return {n: list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig', 'ignore')))) for n in z.namelist() if n.endswith('.csv')}
def ndc(col):
    for t in ndc_files().values():
        if t and col in t[0]: return [(eom(r['Date'][:4], r['Date'][4:6]), num(r[col])) for r in t if num(r[col]) is not None]
    raise LookupError(col + ' 不在 ' + str({k: list(v[0])[:30] for k, v in ndc_files().items() if v}))
def orders(): return [(roc(r['資料期(民國年)']), num(r['統計值(美元)']) / 10) for r in rows('https://service.moea.gov.tw/EE520/opendata/b.csv')]
def customs(c): return [(eom(int(r['年度']) + 1911, r['月份']), num(r[c]) / 1e5) for r in rows('https://opendata.customs.gov.tw/data/6053/csv.csv') if r['月份'].strip().isdigit() and num(r[c]) is not None]

# ---- 授權：key → (名稱, 網址, 條件) ----
LICENSE = {
 'tw': ('政府資料開放授權條款第 1 版', 'https://data.gov.tw/license', '可商用，要標出處'),
 'us': ('美國聯邦政府資料', 'https://www.usa.gov/government-copyright', '一般不受著作權保護，標出處'),
 'ccby4': ('CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/', '可商用，要標出處'),
 'cc0': ('CC0', 'https://creativecommons.org/publicdomain/zero/1.0/', '沒有限制'),
 'nyfed': ('紐約聯準銀行', 'https://www.newyorkfed.org/privacy/termsofuse', '可商用，要標出處，並聲明與紐約聯準銀行無關'),
 'own': ('自己計算', '', '沒有限制'),
}
CAT = []
LICENSE |= {
 'mofj': ('日本 PDL 1.0', 'https://www.mof.go.jp/english/about_mof/notice/index.html', '可商用，要標出處'),
 'ogl': ('英國 Open Government Licence', 'https://www.bankofengland.co.uk/legal', '可商用，要標出處；部分匯率與序列不包含在內，公債殖利率沒有被點名排除'),
 'buba': ('德國聯邦銀行', 'https://www.bundesbank.de/en/homepage/user-information/terms-of-use-642972', '可免費重用，要標出處、不能改數字'),
}
# ---- 2026-12-23 新增的來源 ----
def steps(p):
    """利率很少變：只留變動當天、前一筆，和每 7 天一筆，檔案小很多，日期照樣精確。"""
    p = sorted(x for x in p if x[1] is not None); out = []
    for i, (d, v) in enumerate(p):
        far = not out or (dt.datetime.strptime(d, '%Y%m%d') - dt.datetime.strptime(out[-1][0], '%Y%m%d')).days >= 7
        if far or i == len(p) - 1 or v != p[i - 1][1] or v != p[i + 1][1]: out.append((d, v))
    return out
def boe_rate():
    out = []
    for r in rows('https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Jan/2000&Dateto=now&SeriesCodes=IUDBEDR&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N'):
        d, m, y = r['DATE'].split(); out.append((f'{y}{MON[m]:02}{int(d):02}', num(r['IUDBEDR'])))
    return steps(out)
MON = {m: i for i, m in enumerate(calendar.month_abbr) if m}
@once
def jgb():
    J = 'https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/'; out = []
    for f in ('historical/jgbcme_all.csv', 'jgbcme.csv'):
        L = list(csv.reader(io.StringIO(text(J + f)))); h = L[1]
        for r in L[2:]:
            if len(r) == len(h) and re.fullmatch(r'\d{4}/\d+/\d+', r[0]): y, m, d = r[0].split('/'); out.append((f'{y}{int(m):02}{int(d):02}', dict(zip(h, r))))
    return out
def jgbs(c): return [(d, num(r[c])) for d, r in jgb()]
def gilt():
    out = []
    for r in rows('https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Jan/2000&Dateto=now&SeriesCodes=IUDMNPY&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N'):
        d, m, y = r['DATE'].split(); out.append((f'{y}{MON[m]:02}{int(d):02}', num(r['IUDMNPY'])))
    return out
def bund(): return [(d8(r[0]), num(r[1])) for r in csv.reader(io.StringIO(text('https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A?format=csv&lang=en'))) if len(r) > 1 and re.fullmatch(r'\d{4}-\d\d-\d\d', r[0])]
def dealer(k): return [(d8(r['asofdate']), num(r['value']) / 1000) for r in js(f'https://markets.newyorkfed.org/api/pd/get/{k}.json')['pd']['timeseries'] if num(r['value']) is not None]
def repo(k): return [(d8(d), v and v / 1e12) for d, v in js(f'https://data.financialresearch.gov/v1/series/timeseries?mnemonic={k}')]
def auction():
    m = {}
    for r in fiscal('v1/accounting/od/auctions_query', 'record_date,auction_date,bid_to_cover_ratio', '&filter=security_type:eq:Note,original_security_term:eq:10-Year,inflation_index_security:eq:No'):
        if num(r['bid_to_cover_ratio']) and d8(r['auction_date']) <= f'{dt.date.today():%Y%m%d}': m[d8(r['auction_date'])] = num(r['bid_to_cover_ratio'])
    return list(m.items())
def avgrate(): return [(d8(r['record_date']), num(r['avg_interest_rate_amt'])) for r in fiscal('v2/accounting/od/avg_interest_rates', 'record_date,avg_interest_rate_amt', '&filter=security_desc:eq:Total%20Interest-bearing%20Debt')]
def g17(f, code):
    out = []
    for l in text(f'https://www.federalreserve.gov/releases/g17/ipdisk/{f}_sa.txt').splitlines():
        r = l.split()
        if len(r) > 2 and r[0] == f'"{code}"': out += [(eom(r[1], i + 1), num(v)) for i, v in enumerate(r[2:])]
    if not out: raise LookupError(code)
    return out
def add(id, zh, en, group, fn, src, lic, *, u=('', ''), k=1, pct=False, fear=False, freq='D', lag=1, note=('', '')):
    CAT.append(dict(id=id, zh=zh, en=en, group=group, fn=fn, src=src, lic=lic, u=u, k=k, pct=pct, low='high' if fear else 'low', freq=freq, lag=lag, note=note))
P, BN, TN = ('%', '%'), (' 十億美元', ' bn USD'), (' 兆美元', ' tn USD')

g = 'rates'; T = '美國財政部'
for c, z in (('3 Mo', '3 個月'), ('2 Yr', '2 年'), ('5 Yr', '5 年'), ('10 Yr', '10 年'), ('30 Yr', '30 年')):
    add('ust' + c.split()[0] + c.split()[1][0].lower(), f'美債 {z}殖利率', f'US {c.replace(" Yr", "y").replace(" Mo", "m")} yield', g, lambda c=c: treasury(c), T, 'us', u=P, k=2)
add('t10y2y', '美債 10 年減 2 年', 'US 10y−2y yield', g, lambda: spread('10 Yr', '2 Yr'), T, 'us', u=P, k=2)
add('t10y3m', '美債 10 年減 3 個月', 'US 10y−3m yield', g, lambda: spread('10 Yr', '3 Mo'), T, 'us', u=P, k=2)
add('t30y5y', '美債 30 年減 5 年', 'US 30y−5y yield', g, lambda: spread('30 Yr', '5 Yr'), T, 'us', u=P, k=2)
add('effr', '美國聯邦資金利率', 'Fed funds rate', g, lambda: nyfed_rate('effr'), '紐約聯準銀行', 'nyfed', u=P, k=2)
add('sofr', '美國 SOFR 利率', 'SOFR', g, lambda: nyfed_rate('sofr', since='2018-04-02'), '紐約聯準銀行', 'nyfed', u=P, k=2)
add('twdisc', '台灣重貼現率', 'Taiwan discount rate', g, discount, '中央銀行', 'tw', u=P, k=3, freq='M', lag=1)

J = '日本財務省'
add('jgb10', '日本 10 年公債', 'Japan 10y yield', g, lambda: jgbs('10Y'), J, 'mofj', u=P, k=2)
add('jgb30', '日本 30 年公債', 'Japan 30y yield', g, lambda: jgbs('30Y'), J, 'mofj', u=P, k=2)
add('usjp10', '美日 10 年利差', 'US−Japan 10y gap', g, lambda: join(CATF('ust10y'), jgbs('10Y'), lambda a, b: a - b), '美國財政部、日本財務省', 'mofj', u=P, k=2, note=('利差縮小時，借日圓的交易壓力變大', 'a shrinking gap pressures yen-funded trades'))
add('gilt10', '英國 10 年公債', 'UK 10y yield', g, gilt, '英格蘭銀行', 'ogl', u=P, k=2, lag=2)
add('bund10', '德國 10 年公債', 'Germany 10y yield', g, bund, '德國聯邦銀行', 'buba', u=P, k=2)
add('cb_uk', '英國央行利率', 'Bank of England rate', g, boe_rate, '英格蘭銀行', 'ogl', u=P, k=2)
add('auc10', '美債 10 年標售倍數', 'US 10y auction demand', g, auction, T, 'us', u=(' 倍', '×'), k=2, freq='M', lag=0, note=('投標金額是發行額的幾倍，越低越沒人買', 'bids per dollar sold; lower is weaker'))
add('usint', '美國國債平均利率', 'US debt average rate', g, avgrate, T, 'us', u=P, k=2, freq='M', lag=6)

g = 'stress'; F = '美國財政部金融研究辦公室'
for c, z, e in (('OFR FSI', '金融壓力指數', 'Financial stress'), ('Credit', '信用壓力', 'Credit stress'), ('Equity valuation', '股市估值壓力', 'Equity valuation stress'), ('Safe assets', '避險資產壓力', 'Safe-asset stress'), ('Funding', '資金壓力', 'Funding stress'), ('Volatility', '波動壓力', 'Volatility stress'), ('Emerging markets', '新興市場壓力', 'Emerging-market stress')):
    add('ofr_' + c.split()[0].lower(), z, e, g, lambda c=c: ofr(c), F, 'us', k=2, fear=True, lag=2, note=('越高越緊張', 'higher is more stressed'))
add('fdic', '美國銀行倒閉數', 'US bank failures', g, fdic, '美國聯邦存款保險公司', 'us', u=(' 家', ''), k=0, fear=True, freq='M', lag=7, note=('近 12 個月合計', 'past 12 months'))

add('epu', '美國政策不確定性', 'US policy uncertainty', g, epu, 'Baker、Bloom、Davis', 'ccby4', k=0, pct=True, fear=True, note=('由報紙文章算出，30 日平均', 'from newspapers, 30-day average'))
g = 'money'
add('rrp', '聯準會逆回購', 'Fed reverse repo', g, rrp, '紐約聯準銀行', 'nyfed', u=BN, k=0, lag=0, note=('市場停在聯準會的閒錢', 'idle cash parked at the Fed'))
add('soma', '聯準會持有債券', 'Fed bond holdings', g, soma, '紐約聯準銀行', 'nyfed', u=TN, k=2, pct=True, freq='W', lag=1)
add('tga', '美國國庫現金', 'US Treasury cash', g, tga, T, 'us', u=BN, k=0, pct=True, note=('國庫存在聯準會的錢', 'balance held at the Fed'))
add('debt', '美國國債總額', 'US national debt', g, debt, T, 'us', u=TN, k=2, pct=True)
M = '中央銀行'
add('m1b', '台灣 M1B 年增率', 'Taiwan M1B growth', g, lambda: cbc('EF15M01', next(c for c in rows(CB + 'EF15M01.csv')[0] if 'Ｍ１Ｂ' in c and '年增率' in c)), M, 'tw', u=P, freq='M', lag=25)
add('m2', '台灣 M2 年增率', 'Taiwan M2 growth', g, lambda: cbc('EF15M01', next(c for c in rows(CB + 'EF15M01.csv')[0] if 'Ｍ２' in c and '年增率' in c)), M, 'tw', u=P, freq='M', lag=25)
add('m1bm2', '台灣 M1B 減 M2 年增率', 'Taiwan M1B−M2 growth', g, lambda: join(CATF('m1b'), CATF('m2'), lambda a, b: a - b), M, 'tw', u=P, freq='M', lag=25, note=('由負轉正俗稱黃金交叉', 'liquidity gauge'))
add('twres', '台灣外匯存底', 'Taiwan FX reserves', g, reserves, M, 'tw', u=BN, k=0, pct=True, freq='M', lag=6)

add('repo3', '美國附買回交易量', 'US repo volume', g, lambda: repo('REPO-TRIV1_TV_TOT-P'), F, 'us', u=TN, k=2, pct=True, lag=2, note=('三方市場，不含聯準會，2014 年起', 'tri-party, excluding the Fed, from 2014'))

g = 'chips'
add('pcr', '台指選擇權買賣權比', 'TAIEX put/call ratio', g, pcr, '臺灣期貨交易所', 'tw', u=P, k=0, pct=True, lag=0, note=('還沒平倉的賣權是買權的幾成，2002 年起', 'open puts as a share of open calls, from 2002'))
add('pd_ust', '主要交易商的美債部位', 'Dealer Treasury holdings', g, lambda: dealer('PDPOSGST-TOT'), '紐約聯準銀行', 'nyfed', u=BN, k=0, freq='W', lag=8, note=('大型券商手上的淨部位，2013 年起', 'net position, from 2013'))
add('pd_corp', '主要交易商的公司債部位', 'Dealer corporate bonds', g, lambda: dealer('PDPOSCS-TOT'), '紐約聯準銀行', 'nyfed', u=BN, k=1, freq='W', lag=8, note=('大型券商手上的淨部位，2013 年起', 'net position, from 2013'))
add('twmargin', '台灣融資餘額（月）', 'Taiwan margin loans', g, lambda: scale(cbc('EG25M01', '融資-餘額-金額-原始值'), .01), M, 'tw', u=(' 億', ' x100m NTD'), k=0, pct=True, freq='M', lag=25, note=('央行統計，比只算上市的高約三成', 'central bank data, about 30% above listed-only'))
add('twshort', '台灣融券餘額（月）', 'Taiwan short balance', g, lambda: cbc('EG25M01', '融券-餘額-股數-原始值'), M, 'tw', k=0, pct=True, freq='M', lag=25)
add('twturn', '台股日均成交值（月）', 'Taiwan daily turnover', g, lambda: scale(cbc('EG27M01', '上市股票-日平均成交值-原始值'), .01), M, 'tw', u=(' 億', ' x100m NTD'), k=0, pct=True, freq='M', lag=25)
add('twcap', '台股總市值', 'Taiwan market value', g, lambda: scale(cbc('EG27M01', '上市股票-總市值-原始值'), 1e-6), M, 'tw', u=(' 兆元', ' tn NTD'), k=1, pct=True, freq='M', lag=25)
add('twvel', '台股成交值占市值', 'Taiwan turnover ratio', g, lambda: join(cbc('EG27M01', '上市股票-總成交值-原始值'), cbc('EG27M01', '上市股票-總市值-原始值'), lambda a, b: a / b * 100), M, 'tw', u=P, freq='M', lag=25, note=('越高越熱', 'higher is hotter'))
W = '美國商品期貨交易委員會'
for c, i, z, e in (('13874A', 'spx', 'S&P 500 期貨', 'S&P 500 futures'), ('209742', 'ndx', 'Nasdaq 100 期貨', 'Nasdaq 100 futures'), ('1170E1', 'vix', 'VIX 期貨', 'VIX futures'), ('043602', 'ust', '美債 10 年期貨', 'US 10y futures'), ('097741', 'jpy', '日圓期貨', 'Yen futures'), ('133741', 'btc', '比特幣期貨', 'Bitcoin futures'), ('099741', 'eur', '歐元期貨', 'Euro futures'), ('042601', 'ust2', '美債 2 年期貨', 'US 2y futures'), ('239742', 'rty', 'Russell 2000 期貨', 'Russell 2000 futures')):
    add('cot_' + i, f'{z}：避險基金', f'{e}: hedge funds', g, lambda c=c: cot(c), W, 'us', u=P, freq='W', lag=3, fear=i == 'vix', note=('淨部位占未平倉量，負的是淨空', 'net share of open interest'))
for c, i, z, e in (('13874A', 'spxam', 'S&P 500 期貨', 'S&P 500 futures'),):
    add('cot_' + i, f'{z}：資產管理', f'{e}: asset managers', g, lambda c=c: cot(c, 'asset_mgr'), W, 'us', u=P, freq='W', lag=3, note=('淨部位占未平倉量', 'net share of open interest'))
for c, i, z, e in (('088691', 'gold', '黃金期貨', 'Gold futures'), ('067651', 'oil', '原油期貨', 'Crude futures'), ('085692', 'cu', '銅期貨', 'Copper futures'), ('084691', 'ag', '白銀期貨', 'Silver futures'), ('023651', 'ng', '天然氣期貨', 'Natural gas futures'), ('002602', 'corn', '玉米期貨', 'Corn futures'), ('005602', 'soy', '黃豆期貨', 'Soybean futures'), ('001602', 'wheat', '小麥期貨', 'Wheat futures')):
    add('cot_' + i, f'{z}：投機客', f'{e}: speculators', g, lambda c=c: cotl(c), W, 'us', u=P, freq='W', lag=3, note=('淨部位占未平倉量', 'net share of open interest'))

g = 'fx'
add('usdtwd', '美元兌台幣', 'USD/TWD', g, ntd, M, 'tw', k=2, pct=True, fear=True, note=('2008 年起', 'from 2008'))
add('usdtwd_fed', '美元兌台幣（聯準會）', 'USD/TWD (Fed)', g, lambda: h10('ta'), '美國聯準會', 'us', k=2, pct=True, fear=True, lag=5)
for c, i, z, e, f in (('ja', 'jpy', '美元兌日圓', 'USD/JPY', False), ('ko', 'krw', '美元兌韓元', 'USD/KRW', True), ('ch', 'cny', '美元兌人民幣', 'USD/CNY', True), ('eu', 'eur', '歐元兌美元', 'EUR/USD', False), ('in', 'inr', '美元兌印度盧比', 'USD/INR', True), ('sz', 'chf', '美元兌瑞士法郎', 'USD/CHF', False)):
    add('fx_' + i, z, e, g, lambda c=c: h10(c), '美國聯準會', 'us', k=0 if i == 'krw' else 2, pct=True, fear=f, lag=5)

g = 'macro_tw'; N = '國家發展委員會'
for c, i, z, e in (('景氣對策信號綜合分數', 'light', '景氣燈號分數', 'Business-cycle score'), ('領先指標不含趨勢指數', 'lead', '台灣領先指標', 'Taiwan leading index'), ('同時指標不含趨勢指數', 'coin', '台灣同時指標', 'Taiwan coincident index'), ('落後指標不含趨勢指數', 'lagi', '台灣落後指標', 'Taiwan lagging index')):
    add('tw_' + i, z, e, g, lambda c=c: ndc(c), N, 'tw', u=(' 分', '') if i == 'light' else ('', ''), k=0 if i == 'light' else 1, freq='M', lag=27, note=('9 到 45 分，越高越熱', '9 to 45, higher is hotter') if i == 'light' else ('', ''))
add('tw_pmi', '台灣製造業 PMI', 'Taiwan manufacturing PMI', g, lambda: pmi('PMI'), N, 'tw', freq='M', lag=2, note=('50 以上是擴張', 'above 50 is growth'))
add('tw_nmi', '台灣服務業 NMI', 'Taiwan services NMI', g, lambda: pmi('NMI'), N, 'tw', freq='M', lag=2, note=('50 以上是擴張', 'above 50 is growth'))
add('tw_ord', '外銷訂單年增率', 'Taiwan export orders', g, lambda: yoy(orders()), '經濟部', 'tw', u=P, freq='M', lag=20, note=('和去年同月比', 'versus a year earlier'))
add('tw_exp', '台灣出口年增率', 'Taiwan exports', g, lambda: yoy(customs('出口總值(新臺幣千元)')), '財政部關務署', 'tw', u=P, freq='M', lag=9, note=('台幣計價，2015 年起', 'in NTD, from 2015'))
add('tw_imp', '台灣進口年增率', 'Taiwan imports', g, lambda: yoy(customs('進口總值(新臺幣千元)')), '財政部關務署', 'tw', u=P, freq='M', lag=9, note=('台幣計價，2015 年起', 'in NTD, from 2015'))

for c, i, z, e in (('製造業', 'mfg', '台灣製造業生產年增率', 'Taiwan factory output'), ('電子零組件製造業', 'elec', '台灣電子零組件生產年增率', 'Taiwan electronics output'), ('積體電路製造業', 'semi', '台灣晶片生產年增率', 'Taiwan chip output'), ('半導體封裝及測試業', 'osat', '台灣封測生產年增率', 'Taiwan chip packaging output')):
    add('tw_' + i, z, e, g, lambda c=c: ip(c), '經濟部', 'tw', u=P, freq='M', lag=23)
g = 'macro_us'; L = '美國勞工統計局'
for s, i, z, e, f, u, k, fear, nt in (
 ('CUUR0000SA0', 'cpi', '美國通膨年增率', 'US inflation', yoy, P, 1, False, ''), ('CUUR0000SA0L1E', 'core', '美國核心通膨年增率', 'US core inflation', yoy, P, 1, False, '不含食物與能源'),
 ('CUUR0000SEHA', 'rent', '美國房租年增率', 'US rent inflation', yoy, P, 1, False, ''), ('WPUFD4', 'ppi', '美國生產者物價年增率', 'US producer prices', yoy, P, 1, False, '2010 年起'),
 ('LNS14000000', 'unemp', '美國失業率', 'US unemployment', None, P, 1, True, ''), ('LNS13327709', 'u6', '美國廣義失業率', 'US U-6 unemployment', None, P, 1, True, '含不得已兼職的人'),
 ('LNS11300000', 'part', '美國勞動參與率', 'US participation rate', None, P, 1, False, ''), ('CES0000000001', 'nfp', '美國非農就業月增', 'US payroll change', diff, (' 千人', 'k'), 0, False, ''),
 ('CES0500000003', 'wage', '美國時薪年增率', 'US wage growth', yoy, P, 1, False, '2007 年起'), ('CES0500000002', 'hours', '美國每週工時', 'US weekly hours', None, (' 小時', 'h'), 1, False, '2006 年起'),
 ('JTS000000000000000JOL', 'jolts', '美國職缺數', 'US job openings', None, (' 千個', 'k'), 0, False, '2000 年底起'), ('JTS000000000000000QUR', 'quit', '美國離職率', 'US quits rate', None, P, 1, False, '高代表敢換工作'),
 ('APU000074714', 'gas', '美國汽油價格', 'US gasoline price', None, (' 美元/加侖', ' USD/gal'), 2, False, ''), ('APU0000708111', 'egg', '美國雞蛋價格', 'US egg price', None, (' 美元/打', ' USD/doz'), 2, False, ''),
 ('APU0000703112', 'beef', '美國牛絞肉價格', 'US ground beef price', None, (' 美元/磅', ' USD/lb'), 2, False, '')):
    add('us_' + i, z, e, g if i not in ('egg', 'beef') else 'fun', lambda s=s, f=f: f(bls(s)) if f else bls(s), L, 'us', u=u, k=k, fear=fear, pct=i in ('jolts', 'gas', 'egg', 'beef'), freq='M', lag=35 if i in ('jolts', 'quit') else 12, note=(nt, {'不含食物與能源': 'excludes food and energy', '2010 年起': 'from 2010', '含不得已兼職的人': 'includes involuntary part-time', '2007 年起': 'from 2007', '2006 年起': 'from 2006', '2000 年底起': 'from late 2000', '高代表敢換工作': 'high means people dare to switch jobs'}.get(nt, '')))

add('us_hpi', '美國房價年增率', 'US home prices', g, lambda: fhfa('United States'), '美國聯邦住房金融局', 'us', u=P, freq='M', lag=60)
g = 'commod'; X = '世界銀行'

g = 'attention'; Y = '維基百科瀏覽量'
for p, lang, i, z, e, f in (('Stock_market_crash', 'en', 'crash', '「股市崩盤」', '“Stock market crash”', True), ('Recession', 'en', 'rec', '「經濟衰退」', '“Recession”', True), ('Bear_market', 'en', 'bear', '「熊市」', '“Market trend” page', True), ('Inflation', 'en', 'infl', '「通貨膨脹」', '“Inflation”', True), ('Margin_call', 'en', 'mcall', '「追繳保證金」', '“Margin call”', True), ('Short_(finance)', 'en', 'short', '「放空」', '“Short selling”', True), ('Bitcoin', 'en', 'btc', '「比特幣」', '“Bitcoin”', False), ('Nvidia', 'en', 'nvda', '「輝達」', '“Nvidia”', False), ('TSMC', 'en', 'tsmc', '「台積電」（英文）', '“TSMC”', False), ('台積電', 'zh', 'tsmczh', '「台積電」（中文）', '“TSMC” in Chinese', False), ('VIX', 'en', 'vix', '「VIX」', '“VIX”', True), ('Federal_Reserve', 'en', 'fed', '「聯準會」', '“Federal Reserve”', True), ('Dot-com_bubble', 'en', 'dotcom', '「網路泡沫」', '“Dot-com bubble”', True), ('Gold_as_an_investment', 'en', 'goldi', '「黃金投資」', '“Gold as an investment”', True)):
    add('wiki_' + i, f'{z}維基查詢', f'Wikipedia: {e}', g, lambda p=p, lang=lang: wiki(p, lang), Y, 'cc0', u=(' 次', ''), k=0, pct=True, fear=f, note=('每天瀏覽數，7 日平均，2015 年起', 'daily views, 7-day average, from 2015'))

g = 'fun'
add('sunspot', '太陽黑子', 'Sunspots', g, sun, '美國海洋暨大氣總署', 'us', k=0, freq='M', lag=1, note=('純屬好玩', 'just for fun'))
add('moon', '月亮圓缺', 'Moon phase', g, moon, '自己計算', 'own', u=P, k=0, note=('100% 是滿月，純屬好玩', '100% is full moon, just for fun'))
add('oni', '聖嬰指數', 'El Niño index', g, oni, '美國海洋暨大氣總署', 'us', k=2, freq='M', lag=5, note=('正的偏聖嬰，負的偏反聖嬰', 'positive is El Niño'))
add('quake', '全球規模 6 以上地震', 'M6+ earthquakes', g, lambda: quakes('&minmagnitude=6'), '美國地質調查所', 'us', u=(' 次', ''), k=0, freq='M', lag=1, note=('每月次數', 'per month'))
add('quaketw', '台灣附近規模 5 以上地震', 'M5+ quakes near Taiwan', g, lambda: quakes('&minmagnitude=5&minlatitude=21.5&maxlatitude=25.7&minlongitude=119.3&maxlongitude=123'), '美國地質調查所', 'us', u=(' 次', ''), k=0, freq='M', lag=1, note=('每月次數', 'per month'))


g = 'macro_us'; B = '美國聯準會'
add('us_ip', '美國工業生產年增率', 'US industrial output growth', g, lambda: yoy(g17('ip', 'B50001')), B, 'us', u=P, freq='M', lag=17)
add('us_cap', '美國產能利用率', 'US capacity use', g, lambda: g17('utl', 'B50001'), B, 'us', u=P, freq='M', lag=17)
add('us_semi', '美國晶片生產年增率', 'US chip output growth', g, lambda: yoy(g17('ip', 'G3344')), B, 'us', u=P, freq='M', lag=17, note=('半導體與電子零組件', 'semiconductors and components'))

GROUPS = [('us_stock', '美股與 ETF', 'US stocks and ETFs'), ('rates', '利率', 'Interest rates'), ('stress', '壓力與恐慌', 'Stress'), ('money', '資金', 'Liquidity'), ('chips', '大家在下注什麼', 'What people bet on'), ('fx', '匯率', 'Currencies'), ('macro_tw', '台灣景氣', 'Taiwan economy'), ('macro_us', '美國景氣', 'US economy'), ('commod', '原物料', 'Commodities'), ('attention', '大家在查什麼', 'What people look up'), ('fun', '趣味對照', 'Just for fun')]
_memo = {}
def CATF(i):
    if i not in _memo: _memo[i] = sorted(x for x in next(c for c in CAT if c['id'] == i)['fn']() if x[1] is not None)
    return _memo[i]
