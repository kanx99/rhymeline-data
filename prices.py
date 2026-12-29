"""台股每檔的開高低收：上市（data.gov.tw 11549）、上櫃（11370），每個交易日一檔 tw/日期.csv。
開放資料只給最新一天，所以每天存。欄位：代號,開,高,低,收,漲跌,成交股數。當天沒成交的不寫。
tw/latest.csv 是最新一天的副本，第一行是日期，給 App 抓。同一天再抓，筆數沒有變少才換掉。用法：python3 prices.py"""
import csv, io, json, pathlib, re, urllib.request
OUT = pathlib.Path(__file__).parent / 'tw'
SRC = {   # 上市有兩份，內容一樣：JSON 隔天清晨才換，平臺登記的 CSV 網址也抓，哪份先有新的一天就用哪份
    'L2': ('https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data', '日期 證券代號 開盤價 最高價 最低價 收盤價 漲跌價差 成交股數'.split(), 900),
    'L': ('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL', 'Date Code OpeningPrice HighestPrice LowestPrice ClosingPrice Change TradeVolume'.split(), 900),
    'O': ('https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes', 'Date SecuritiesCompanyCode Open High Low Close Change TradingShares'.split(), 600),
}
CODE = re.compile(r'\d{4}[A-Z]?|00\d{2,4}[A-Z]?')  # 股票、特別股、ETF；權證是六碼數字
def num(s):
    try: return float(str(s).replace(',', '').replace('+', '').strip())
    except ValueError: return None
def parse(raw, keys, least):
    """{日期: {代號: 那一行}}。高低收順序不對的整筆不要；筆數太少當成沒抓到。"""
    o = {}
    for x in raw:
        d, c = re.sub(r'\D', '', x[keys[0]]), x[keys[1]].strip(); v = [num(x[k]) for k in keys[2:]]
        if not re.fullmatch(r'1\d{6}', d) or not CODE.fullmatch(c) or None in v[:4] or v[2] <= 0: continue
        if not (v[2] <= min(v[0], v[3]) and v[1] >= max(v[0], v[3])): continue
        o.setdefault(str(int(d[:3]) + 1911) + d[3:], {})[c] = ','.join([c] + [f'{a:g}' for a in v[:4]] + ['' if v[4] is None else f'{v[4]:g}', str(int(v[5] or 0))])
    if len(o) != 1 or len(next(iter(o.values()))) < least: raise ValueError(f'{[(d, len(r)) for d, r in o.items()]}')
    return o
def collect():
    """回傳（這次寫了幾檔、沒抓到的）。上市和上櫃可能不同時更新，各寫各的，合在同一個日期檔。"""
    OUT.mkdir(exist_ok=True); wrote, bad = 0, []
    for m, (url, keys, least) in SRC.items():
        try:
            r = urllib.request.Request(url, headers={'User-Agent': 'generic-data-client/1.0'})
            raw = urllib.request.urlopen(r, timeout=60).read().decode('utf-8-sig')
            for d, new in parse(csv.DictReader(io.StringIO(raw)) if 'open_data' in url else json.loads(raw), keys, least).items():
                f = OUT / f'{d}.csv'; old = {l.split(',')[0]: l for l in f.read_text().splitlines()} if f.exists() else {}
                both = old | new
                if both != old: f.write_text('\n'.join(both[k] for k in sorted(both)) + '\n'); wrote += len(new)
        except Exception as e: bad.append((f'股價 {m}', f'{type(e).__name__}: {str(e)[:120]}'))
    if fs := sorted(OUT.glob('2*.csv')):   # App 只抓這一份：第一行是日期
        t = fs[-1].stem + '\n' + fs[-1].read_text(); f = OUT / 'latest.csv'
        if not f.exists() or f.read_text() != t: f.write_text(t)
    return wrote, bad
if __name__ == '__main__': print(*collect())
