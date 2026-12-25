"""抓各國政府公開的數字，寫 latest.json：每張圖最近一年多，還有加權指數。
哪一張抓不到、或數字看起來不對，就留上一次的。用法：python3 update.py [id ...]"""
import concurrent.futures as C, datetime as dt, json, math, pathlib, sys, time, urllib.request
import events as N, filings as F, sources as S
OUT = pathlib.Path(__file__).parent / 'latest.json'; E0 = dt.date(1970, 1, 1); KEEP = 420
day = lambda s: (dt.date(int(s[:4]), int(s[4:6]), int(s[6:8])) - E0).days
TODAY = (dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date() - E0).days

def series(c):
    p = {day(d): float(f'{v:.6g}') for d, v in S.CATF(c['id']) if d >= S.START and v is not None and math.isfinite(v)}
    if len(p) < 40: raise ValueError(f'只有 {len(p)} 筆')
    d = sorted(p)
    if c['id'].startswith('ofr'):  # 偶爾有一天跳開、隔天回到原位的壞點
        for a, x, b in zip(d, d[1:], d[2:]):
            if a in p and abs(p[x] - p[a]) > .2 and abs(p[b] - p[a]) < .1 * abs(p[x] - p[a]): del p[x]
        d = sorted(p)
    if d[-1] > TODAY: raise ValueError('日期在未來')
    a = [x for x in d if x >= TODAY - KEEP]
    if len(a) < 3: raise ValueError('太久沒更新')
    return {'d': a, 'v': [p[x] for x in a]}, max(p.values()) - min(p.values())

def same(old, new, span):
    """和上一次重疊的日子要大致一樣，差太多可能是單位或欄位換了。月資料會修正，所以放寬。"""
    b = dict(zip(old['d'], old['v'])); g = sorted(abs(b[x] - y) for x, y in zip(new['d'], new['v']) if x in b)
    return not g or not span or g[len(g) // 2] < .05 * span

def taiex(old):
    r = urllib.request.Request('https://openapi.twse.com.tw/v1/indicesReport/MI_5MINS_HIST', headers=S.UA)
    rows = {x[0]: x[1:] for x in zip(*(old[k] for k in 'dohlc'))} if old else {}
    for x in json.load(urllib.request.urlopen(r, timeout=30)):
        s = x['Date']; d = day(f'{int(s[:-4]) + 1911}{s[-4:]}'); v = [float(x[k + 'Index'].replace(',', '')) for k in ('Opening', 'Highest', 'Lowest', 'Closing')]
        if not (0 < v[2] <= min(v) and v[1] >= max(v) and d <= TODAY): raise ValueError(s)
        rows[d] = v
    k = sorted(x for x in rows if x >= TODAY - KEEP)
    return dict(d=k, **{n: [rows[x][i] for x in k] for i, n in enumerate('ohlc')})

if __name__ == '__main__':
    old = json.loads(OUT.read_text()) if OUT.exists() else dict(v=1, series={}, taiex=None)
    want = set(sys.argv[1:]); L = [c for c in S.CAT if not want or c['id'] in want]; new = dict(old['series']); bad = []; t = time.time()
    x = C.ThreadPoolExecutor(12); jobs = {x.submit(series, c): c['id'] for c in L}
    try:
        for j in C.as_completed(jobs, timeout=300):
            i = jobs[j]
            try:
                s, span = j.result()
                if i in new and not same(new[i], s, span): raise ValueError('和上次差太多')
                if i not in new or s['d'][-1] >= new[i]['d'][-1]: new[i] = s
            except Exception as e: bad.append((i, f'{type(e).__name__}: {str(e)[:120]}'))
    except C.TimeoutError: bad += [(i, '太慢') for j, i in jobs.items() if not j.done()]
    try: tw = taiex(old.get('taiex'))
    except Exception as e: tw = old.get('taiex'); bad.append(('taiex', f'{type(e).__name__}: {str(e)[:120]}'))
    added, miss = N.collect() if not want else (0, []); bad += miss
    if not want: n, miss2 = F.collect(); added += n; miss += miss2; bad += miss2
    ev = N.recent(TODAY - KEEP)
    ids = {c['id'] for c in S.CAT}; new = {k: new[k] for k in sorted(new) if k in ids}
    if new != old['series'] or tw != old.get('taiex') or ev != old.get('events'):
        OUT.write_text(json.dumps(dict(v=1, made=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), taiex=tw, series=new, events=ev), separators=(',', ':'), ensure_ascii=False))
    for b in sorted(bad): print('沒更新', *b)
    print(f'{len(L) - len([b for b in bad if b not in miss and b[0] != "taiex"])}／{len(L)} 張，新大事 {added} 則，{OUT.stat().st_size // 1024} KB，{time.time() - t:.0f} 秒', flush=True)
    import os; os._exit(0 if new and len(bad) < len(L) * .7 else 1)
