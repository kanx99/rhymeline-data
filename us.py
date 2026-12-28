"""美股和美國 ETF 每檔每天的開高低收 → us/日期.csv，再整理成 us.tsv 給 App。
Data provided for free by IEX. By accessing or using IEX Historical Data, you agree to the IEX Historical Data Terms of Use.
https://www.iex.io/legal/hist-data-terms

- IEX 每天早上放前一個交易日的成交檔（4～10 GB，只留五天），串流讀完就丟，不存。算的是 IEX 一家的成交，不是官方收盤，差距多半在 0.05% 內。
- 收盤：收盤前一分鐘內的最後成交；沒有就用收盤前十分鐘內的買賣報價中間價；再沒有才用當天最後一筆成交。
- IEX 少放的日子，等證管會的交割失敗檔（晚兩到四週）出來再補收盤價，欄位 how 寫 s。
- us.tsv：App 看得到的那些（us/codes.tsv）最近 90 個交易日的收盤，分割照最新的股數換算。
  看起來像分割、又不能確定的，先停在前一天，寫進 us/splits.tsv 等人看：最後一欄 ? 改成 y 或 n。
用法：python3 us.py <編好的 tops>；SEC_UA 沒設就不抓證管會。"""
import concurrent.futures as C, csv, datetime as dt, io, math, os, pathlib, re, subprocess, sys, time, urllib.error, urllib.request, zipfile
R = pathlib.Path(__file__).parent; OUT = R / 'us'; KEEP = 90; UA = {'User-Agent': 'generic-data-client/1.0'}
E0 = dt.date(1970, 1, 1); NICE = (2, 2.5, 3, 4, 5, 6, 7, 8, 10, 12, 15, 20, 25, 30, 40, 50, 100)
TEST = re.compile(r'Z[A-Z]*ZT|ZTEST|ZTST|ZEXIT|ZIEXT|ZXIET|ZBZX|ZWZZT')
def url(d): return f'https://marketdata.iex.io/equities/pcaps/{d:%Y}/{d:%m}/{d:%Y%m%d}_IEXTP1_TOPS1.6.pcap.gz'
def parsed(p): return dt.date(int(p.stem[:4]), int(p.stem[4:6]), int(p.stem[6:]))

def closing(rows):
    """那天幾點收盤：SPY 最後一筆常規成交，半日市是 13:00。"""
    t = int(rows['SPY'][6]) / 3600
    end = min((13, 16), key=lambda h: abs(h - t))
    if abs(end - t) > .02: raise ValueError(f'SPY 最後成交在 {t:.2f} 點')
    return end * 3600
def day_file(text, d, codes):
    rows = {f[0]: f for f in (l.split('\t') for l in text.splitlines())}
    if {f[9] for f in rows.values()} != {d.isoformat()}: raise ValueError('檔案裡的日期不對')
    end = closing(rows); out = []; fresh = 0
    for c, f in sorted(rows.items()):
        if TEST.match(c) or not re.fullmatch(r'[A-Z][A-Z.\-+=^*#$]*', c): continue
        n = int(f[5]); last = end - int(f[6]) if n else 9e9; quote = end - int(f[8]) if int(f[8]) else 9e9
        if last <= 60: v, how = float(f[4]), 't'
        elif quote <= 600: v, how = float(f[7]), 'q'
        elif n: v, how = float(f[4]), 'o'
        else: continue
        fresh += c in codes and how != 'o'
        o, h, l = (float(x) for x in f[1:4]) if n else (v, v, v)
        out.append(','.join([c, *(f'{x:.6g}' for x in (o, max(h, v), min(l, v), v)), str(n), how]))
    if fresh < len(codes) * .8: raise ValueError(f'只有 {fresh}／{len(codes)} 檔有收盤')
    return '\n'.join(out) + '\n'
def iex(tops, codes):
    """IEX 還留著、我們還沒有的日子。"""
    today = dt.datetime.now(dt.timezone.utc).date(); bad = []; want = []
    for k in range(1, 15):   # 五個交易日遇到長假可以拖到兩週
        d = today - dt.timedelta(k); f = OUT / f'{d:%Y%m%d}.csv'
        if d.weekday() > 4 or f.exists() and not f.read_text().split('\n', 1)[0].endswith(',s'): continue
        try: urllib.request.urlopen(urllib.request.Request(url(d), headers=UA, method='HEAD'), timeout=30); want.append((d, f))
        except urllib.error.HTTPError as e:
            if e.code != 404: bad.append((str(d), f'HTTP {e.code}'))
        except OSError as e: bad.append((str(d), str(e)[:80]))
    def one(x):
        d, f = x; t = time.time()
        p = subprocess.run(['bash', '-o', 'pipefail', '-c', 'curl -fsS --retry 3 --max-time 2400 -A generic-data-client/1.0 "$1" | gzip -dc | "$2"', '_', url(d), tops], capture_output=True, text=True, env={**os.environ, 'TZ': 'America/New_York'})
        if p.returncode: raise ValueError(p.stderr.strip()[-200:])
        f.write_text(day_file(p.stdout, d, codes)); return f'{d} {p.stderr.strip()}，{time.time() - t:.0f} 秒'
    with C.ThreadPoolExecutor(2) as x:
        for (d, _), j in [(w, x.submit(one, w)) for w in want]:
            try: print(j.result())
            except Exception as e: bad.append((str(d), str(e)[:200]))
    return bad

def closed(y):
    """紐約證交所休市日。臨時休市（國喪之類）不在裡面，那天就是沒有檔案。"""
    nth = lambda m, w, n: (lambda f: f + dt.timedelta((w - f.weekday()) % 7 + 7 * (n - 1)))(dt.date(y, m, 1))
    def near(m, d): x = dt.date(y, m, d); return x + dt.timedelta({6: 1, 5: -1}.get(x.weekday(), 0))
    a, b, c = y % 19, y // 100, y % 100; d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30; e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114; good = dt.date(y, f // 31, f % 31 + 1) - dt.timedelta(2)
    s = {nth(1, 0, 3), nth(2, 0, 3), good, nth(6, 0, 1) - dt.timedelta(7), near(6, 19), near(7, 4), nth(9, 0, 1), nth(11, 3, 4), near(12, 25)}
    return s | ({near(1, 1)} if dt.date(y, 1, 1).weekday() != 5 else set())
def before(d):
    """前一個交易日。"""
    d -= dt.timedelta(1)
    while d.weekday() > 4 or d in closed(d.year): d -= dt.timedelta(1)
    return d
def sec(codes):
    """證管會半個月一份的交割失敗檔：PRICE 是前一個交易日的收盤。只補整天都沒有的日子，並且拿來對 IEX 算的準不準。"""
    ua = os.environ.get('SEC_UA', '').strip(); done = OUT / 'sec.txt'; had = {l for l in done.read_text().split('\n') if l} if done.exists() else set(); bad = []; size = f' {len(codes)}'
    if not ua: return [('證管會', '沒設信箱，跳過')]
    today = dt.date.today(); halves = []
    for k in range(3):
        y, m = divmod(today.year * 12 + today.month - 1 - k, 12); halves += [f'{y}{m + 1:02}{h}' for h in 'ba']
    plain = {c.replace('.', ''): c for c in codes}
    for h in reversed(halves):
        if h + size in had: continue   # 名單變長了就重讀一次，把新加的補進去
        try: z = urllib.request.urlopen(urllib.request.Request(f'https://www.sec.gov/files/data/fails-deliver-data/cnsfails{h}.zip', headers={'User-Agent': ua}), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code != 404: bad.append((h, f'HTTP {e.code}'))   # 還沒放上去就是 404
            continue
        except OSError as e: bad.append((h, str(e)[:80])); continue
        time.sleep(.3); z = zipfile.ZipFile(io.BytesIO(z)); by = {}
        for l in z.read(z.namelist()[0]).decode('latin1').splitlines()[1:]:
            f = l.split('|')
            if len(f) >= 6 and re.fullmatch(r'\d{8}', f[0]) and f[2] in plain and re.fullmatch(r'\d*\.?\d+', f[-1]) and float(f[-1]) > .02: by.setdefault(f[0], {})[plain[f[2]]] = float(f[-1])
        diffs = []; days = sorted(by); known = {x.stem for x in OUT.glob('2*.csv')}
        for s in days:
            d = f'{before(dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))):%Y%m%d}'
            f = OUT / f'{d}.csv'
            if d in known:
                a = {x[0]: x for x in csv.reader(f.read_text().splitlines())}
                diffs += [abs(float(a[c][4]) / v - 1) for c, v in by[s].items() if c in a and a[c][6] != 's']
                if all(x[6] == 's' for x in a.values()) and set(by[s]) - set(a):
                    new = {c: f'{c},{v:g},{v:g},{v:g},{v:g},0,s' for c, v in by[s].items()} | {c: ','.join(x) for c, x in a.items()}
                    f.write_text(''.join(new[c] + '\n' for c in sorted(new)))
            elif len(by[s]) > 100: f.write_text(''.join(f'{c},{v:g},{v:g},{v:g},{v:g},0,s\n' for c, v in sorted(by[s].items())))
        if diffs: diffs.sort(); print(f'對證管會 {h}：{len(diffs)} 筆，差距中位 {diffs[len(diffs) // 2]:.3%}，95% 在 {diffs[int(len(diffs) * .95)]:.2%} 以內')
        had = {x for x in had if x.split()[0] != h} | {h + size}; done.write_text('\n'.join(sorted(had)) + '\n')
    return bad

def ratio(old, new, kind, gap):
    """（像不像分割, 能不能確定, 倍數）。倍數是舊價要除以多少。隔了一週以上、或槓桿型 ETF 腰斬，都可能是真的漲跌，不自動認。"""
    r = old / new
    if .62 < r < 1.45: return False, False, 1
    k = min((*NICE, *(1 / n for n in NICE)), key=lambda k: abs(math.log(r / k)))
    off = abs(r / k - 1)
    if off > .12 and .34 < r < 2.5: return False, False, 1   # 漲到三倍以上、剩不到四成，不管像不像都要看過
    big = max(k, 1 / k)
    sure = off < (.1 if big >= 3 else .06) if kind == 'e' else r < 1 and big >= 4 and off < .06 if kind == 'l' else r > 1 and old > 100 and off < .03
    return True, gap <= 6 and sure, k
def build(codes):
    files = sorted(OUT.glob('2*.csv'))[-KEEP:]; days = [(parsed(f) - E0).days for f in files]
    P = [{x[0]: float(x[4]) for x in csv.reader(f.read_text().splitlines())} for f in files]
    S = OUT / 'splits.tsv'; note = {tuple(x[:2]): x for x in (l.split('\t') for l in (S.read_text().splitlines() if S.exists() else [])) if x[3] != '?'}
    at = {f.stem: d for f, d in zip(files, days)}; out = []
    for c, kind in codes.items():
        v = [p.get(c) for p in P]; last = None; stop = len(v)
        for i, x in enumerate(v):
            if x is None: continue
            if last is not None:
                like, sure, k = ratio(v[last], x, kind, days[i] - days[last]); key = (c, files[i].stem)
                if like:
                    if key not in note:
                        # 中間的洞補上之後，跳價的日期會往前移，看過的判斷跟著走
                        moved = [x for x in note.values() if x[0] == c and x[3] != '?' and 0 < at.get(x[1], 0) - days[i] <= 35 and (float(x[2]) > 1) == (k > 1)]
                        # 水餃股不會再一股拆多股，腰斬就是真的跌
                        note[key] = [*key, moved[0][2], moved[0][3]] if moved else [*key, f'{k:.6g}', 'y' if sure else 'n' if kind == 's' and k > 1 and v[last] < 20 else '?']
                        if moved: del note[tuple(moved[0][:2])]
                    if note[key][3] == '?': stop = i; break
                    if note[key][3] == 'y':
                        for j in range(i): v[j] = v[j] / float(note[key][2]) if v[j] else v[j]
            last = i
        v = [x if i < stop else None for i, x in enumerate(v)]
        if any(v): out.append(c + '\t' + ','.join('' if x is None else f'{x:.5g}' for x in v))
    if note: S.write_text(''.join('\t'.join(x) + '\n' for _, x in sorted(note.items())))
    wait = [k for k, x in note.items() if x[3] == '?']
    if wait: print('等人看是不是分割', wait)
    if len(out) > len(codes) * .9: (R / 'us.tsv').write_text('1\t' + ','.join(map(str, days)) + '\n' + '\n'.join(out) + '\n')
    print(f'us.tsv {len(out)} 檔 {len(days)} 天 {(R / "us.tsv").stat().st_size // 1024} KB，最新 {files[-1].stem}')

if __name__ == '__main__':
    OUT.mkdir(exist_ok=True); codes = dict(l.split('\t') for l in (OUT / 'codes.tsv').read_text().splitlines())
    bad = iex(sys.argv[1], codes) + sec(codes); build(codes)
    for b in bad: print('沒抓到', *b)
    sys.exit(any(b[0] != '證管會' for b in bad))
