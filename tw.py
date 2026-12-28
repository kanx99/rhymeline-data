"""台股最近 90 個交易日的收盤 → tw.tsv 給 App（格式和 us.tsv 一樣），股數照最新的配股、分割、減資換算，現金股利不還原。
- tw/codes.txt：App 看得到歷史的那些。tw/seed.tsv：2026-12-24 以前的收盤，整理自別人每天存下的同一份開放資料，已經換算過。
- tw/splits.tsv：代號、日期、倍數（舊價除以多少）、哪來的（o 證交所或櫃買的除權預告、p 由價錢判斷、x 看過不是）。只加不刪，可以手動改。
台股一天最多漲跌一成，隔一天跳超過兩成一定是股數變了，不必猜。用法：python3 tw.py [不上網就加 local]"""
import csv, datetime as dt, json, math, pathlib, re, sys, urllib.request
R = pathlib.Path(__file__).parent; T = R / 'tw'; S = T / 'splits.tsv'; E0 = dt.date(1970, 1, 1); KEEP = 90
SRC = (('https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL', 'Date', 'Code'), ('https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost', 'ExRrightsExDividendDate', 'SecuritiesCompanyCode'))
day = lambda s: (dt.date(int(s[:4]), int(s[4:6]), int(s[6:])) - E0).days
def notes(): return {tuple(x[:2]): x for x in (l.split('\t') for l in (S.read_text().splitlines() if S.exists() else []))}
def forecast(note):
    """除權預告只列最近的，看到就先記下來，等那天到了才用。"""
    bad = []
    for url, d, c in SRC:
        try:
            q = urllib.request.Request(url, headers={'User-Agent': 'generic-data-client/1.0'})
            for x in json.load(urllib.request.urlopen(q, timeout=60)):
                t = re.sub(r'\D', '', x[d]); r = float(x['StockDividendRatio'] or 0)
                if re.fullmatch(r'1\d{6}', t) and .001 < r < 5:
                    k = (x[c].strip(), str(int(t[:3]) + 1911) + t[3:])
                    if note.get(k, 'o')[-1] != 'x': note[k] = [*k, f'{1 + r:.6g}', 'o']
        except Exception as e: bad.append((url.split('/')[-1], f'{type(e).__name__}: {str(e)[:100]}'))
    return bad
def adjust(c, v, stamp, note):
    """v：照日期排的收盤，沒有的是 None。股數變了的那天，之前的一起換算。"""
    last = None
    for i, x in enumerate(v):
        if x is None: continue
        if last is not None:
            r = v[last] / x; k = (c, stamp[i]); due = [n for (a, d), n in note.items() if a == c and n[3] == 'o' and stamp[last] < d <= stamp[i]]
            f = math.prod(float(n[2]) for n in due)
            if k in note and note[k][3] in 'px': f = float(note[k][2]) if note[k][3] == 'p' else 1
            elif f > 1 and abs(math.log(r / f)) > .25: f = 1   # 預告的倍數和價錢對不起來，不用
            if f == 1 and k not in note:
                gap = i - last
                if gap <= 2 and not .78 < r < 1.6 or gap >= 4 and r < .87 or r > 2.2:
                    n = min(range(2, 41), key=lambda n: abs(math.log(r / n))); f = float(n) if r > 1.6 and abs(math.log(r / n)) < .12 else r
                    note[k] = [*k, f'{f:.6g}', 'p']; print('由價錢判斷的股數變動', note[k])
            if f != 1: v[:i] = [y and y / f for y in v[:i]]
        last = i
    return v
def build(note):
    codes = (T / 'codes.txt').read_text().split(); head, *rows = (T / 'seed.tsv').read_text().splitlines(); old = head.split('\t')[1].split(',')
    seed = {l.split('\t')[0]: l.split('\t')[1].split(',') for l in rows}
    files = [f for f in sorted(T.glob('2*.csv')) if f.stem > old[-1]]; stamp = old + [f.stem for f in files]
    P = [{x[0]: float(x[4]) for x in csv.reader(f.read_text().splitlines())} for f in files]; out = []
    for c in codes:
        v = [float(x) if x else None for x in seed.get(c, [''] * len(old))] + [p.get(c) for p in P]
        v = adjust(c, v, stamp, note)[-KEEP:]
        if any(v): out.append(c + '\t' + ','.join('' if x is None else f'{x:.5g}' for x in v))
    if len(out) < len(codes) * .9: raise ValueError(f'只有 {len(out)} 檔')
    if note: S.write_text(''.join('\t'.join(x) + '\n' for _, x in sorted(note.items())))
    (R / 'tw.tsv').write_text('1\t' + ','.join(str(day(d)) for d in stamp[-KEEP:]) + '\n' + '\n'.join(out) + '\n')
    print(f'tw.tsv {len(out)} 檔 {min(KEEP, len(stamp))} 天 {(R / "tw.tsv").stat().st_size // 1024} KB，最新 {stamp[-1]}')
if __name__ == '__main__':
    n = notes(); bad = [] if 'local' in sys.argv else forecast(n); build(n)
    if bad: print('沒抓到', bad)
