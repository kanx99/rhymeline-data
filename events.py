"""台股每日重大訊息（data.gov.tw 18415、18418）→ events.tsv：代號、日期、種類、參數，只加不刪。
種類由主旨的用字決定；分不出來、子公司的、澄清和更正的、例行的（法說會、股利、背書保證……）都不收。"""
import json, pathlib, re, urllib.request
OUT = pathlib.Path(__file__).parent / 'events.tsv'
URL = {'L': 'https://openapi.twse.com.tw/v1/opendata/t187ap04_L', 'O': 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O'}
SKIP = re.compile(r'澄清|更正|補充|更新|說明媒體|媒體報導|報導|注意交易資訊|股價異常|股量異常|法人說明會|法說會|背書保證|資金貸與|競業|使用權資產|理財商品|結構性存款|更換會計師|薪(資|酬)|委員會|稽核|會計主管|財務主管|發言人|公司治理主管|自結|代行股東會|股利|除息|註銷|限制員工|認股權|進度|執行情形|達公告標準|達一定標準|不繼續|不辦理|資安主管|數量累積|累計取得|累積取得')
SUB = re.compile(r'代\s*(本公司之?)?(海外|重要|主要)*(子|孫|轉投資)公司')
# 由上往下，第一個對到的算數。
RULES = [
    ('fire', r'火災|火警|失火|氣爆|爆炸'),
    ('hack', r'資安(?!主管|長|人員)|資通安全(?!主管|長)|資訊安全事件|網路攻擊|駭客|勒索|個資外洩|未經授權存取'),
    ('bankrupt', r'(聲請|裁定|進入|准予).{0,6}(重整|破產)(?!.*客戶)'),
    ('stop', r'停工|停產|停止.{0,10}(生產|營運)|歇業'),
    ('delisting', r'終止(上市|上櫃)|停止買賣|下市|下櫃'),
    ('rename', r'(更名|變更).{0,12}為|公司名稱(變更|更名)|更改公司名稱'),
    ('par', r'面額.{0,30}(變更|為)|變更.{0,10}面額'),
    ('merge', r'合併(?!(財務|營收|營業|損益|報表|報告|稅前|稅後|綜合|自結|財報|增資))|公開收購|股份轉換|股權轉換|收購|分割(?!.{0,6}(作業|減資))'),
    ('medicine', r'(FDA|食藥署|衛生福利部|藥品監督|EMA|厚生勞動省).{0,50}(核准|許可|藥證|上市)|(取得|獲得?).{0,30}(藥證|藥品許可證|醫療器材許可證)'),
    ('trial', r'臨床(試驗)?|解盲|人體試驗'),
    ('chair', r'董事長.{0,12}(異動|變動|選任|推選|改選|新任|辭任|解任|辭職|逝世|就任|接任)|(推選|選任|推舉|選舉).{0,10}董事長'),
    ('gm', r'(總經理|執行長).{0,12}(異動|變動|任命|新任|辭任|解任|退休|辭職|真除|就任|接任|委任|聘任)|(任命|委任|聘任).{0,12}(總經理|執行長)'),
    ('buyback', r'買回.{0,16}(庫藏股|股份)|買回庫藏股|庫藏股.{0,8}買回'),
    ('fined', r'裁罰|罰鍰|裁處|處分書'),
    ('probe', r'搜索|檢調|約談|起訴|羈押|調查局'),
    ('suit', r'訴訟|仲裁|判決|提告'),
    ('order', r'得標|決標|(簽訂|簽署|簽定).{0,40}(合約|契約|協議|合作|備忘錄)|承攬|授權(案|合約|契約|協議)|統包'),
    ('expand', r'(興建|新建|擴建|建置|購置|取得).{0,24}(廠房|新廠|廠區|工廠|土地|船舶|客機|貨機|不動產)|購買.{0,20}(客機|貨機|船)|資本支出|擴產'),
    ('capcut', r'(現金|彌補虧損).{0,6}減資|減資.{0,10}(彌補虧損|退還股款|決議)|辦理減資'),
    ('impair', r'資產減損|認列.{0,8}減損'),
    ('sell', r'(處分|出售).{0,30}(股權|不動產|土地|廠房|事業部?)(?!.*(理財|使用權))'),
    ('raise', r'(私募|現金增資).{0,30}(決議|通過|發行|定價|案|基準日)|決議.{0,20}(現金增資|私募|轉換公司債|可轉債|存託憑證)'),
]
def kind(s):
    s = re.sub(r'\s+', '', s)
    if SUB.search(s) and not re.search(r'火災|火警|資安(?!主管)|資通安全(?!主管)|資訊安全事件|停工|停產|停止.{0,10}生產', s): return None
    if SKIP.search(s): return None
    for k, p in RULES:
        if re.search(p, s):
            if k == 'rename':
                m = re.search(r'由[「『]?(.+?)[」』]?(?:更名|變更|改)?為[「『]?(.+?)(?:[」』]|，|$)', s)
                if not m or '公司' not in m[1]: return None
                old = re.sub(r'股份有限公司$|有限公司$', '', m[1].strip('「」『』'))
                return (k, old) if 1 < len(old) < 24 else None
            return k, ''
    return None
def rows(b):
    r = urllib.request.Request(URL[b], headers={'User-Agent': 'generic-data-client/1.0'}); r = json.load(urllib.request.urlopen(r, timeout=40))
    g = lambda x, *k: next((x[i] for i in k if x.get(i)), '').strip()
    for x in r:
        c, d, s = g(x, '公司代號', 'SecuritiesCompanyCode'), re.sub(r'\D', '', g(x, '發言日期')), g(x, '主旨 ', '主旨')
        if not (c and s and re.fullmatch(r'1\d{6}', d)): continue
        k = kind(s)
        yield c, str(int(d[:3]) + 1911) + d[3:], k, b, s
WEIGHT = dict(etfsplit=2, fire=2, bankrupt=3, delisting=2, rename=2, merge=2, medicine=2, stop=2, hack=2, chair=2, probe=2, restate=2, control=2, bought=2, sold=2, cut=2, delist=2)
src = lambda b: b if '/' in b else 'M' + b   # 美股是「公司編號/文件編號」，台股是公告的代碼
def recent(first):
    """App 用的：每檔一段，欄位和打包的大事一樣（1970 起第幾天、分量、種類、參數、來源）。"""
    import datetime as dt
    o = {}
    for l in OUT.read_text().splitlines() if OUT.exists() else []:
        c, d, k, v, b = l.split('\t'); n = (dt.date(int(d[:4]), int(d[4:6]), int(d[6:])) - dt.date(1970, 1, 1)).days
        if n >= first: o.setdefault(c, []).append(f'{n}\t{WEIGHT.get(k, 1)}\t{k}\t{v}\t{src(b)}')
    return {c: '\n'.join(L) for c, L in sorted(o.items())}
def splits():
    """證交所新聞裡的 ETF 分割與反分割。日期用新受益憑證開始買賣那天。"""
    r = urllib.request.Request('https://openapi.twse.com.tw/v1/news/newsList', headers={'User-Agent': 'generic-data-client/1.0'})
    for x in json.load(urllib.request.urlopen(r, timeout=40)):
        m = re.search(r'[（(]\s*(\d{4,6}[A-Z]?)\s*[)）][^反分]{0,8}(反?分割)作業.*?(\d{3})年(\d{1,2})月(\d{1,2})日為新受益憑證', x.get('Title', ''))
        if m: yield m[1], f'{int(m[3]) + 1911}{int(m[4]):02}{int(m[5]):02}', ('etfsplit', 'reverse' if m[2][0] == '反' else 'split'), 'N', x['Title']
def collect():
    old = OUT.read_text().splitlines() if OUT.exists() else []
    seen = {tuple(l.split('\t')[:3]) for l in old}; new = []; bad = []
    for b in [*URL, 'N']:
        try:
            for c, d, k, b_, _ in (splits() if b == 'N' else rows(b)):
                if k and (c, d, k[0]) not in seen: seen.add((c, d, k[0])); new.append('\t'.join((c, d, k[0], k[1], b_)))
        except Exception as e: bad.append(('重大訊息 ' + b, f'{type(e).__name__}: {str(e)[:120]}'))
    if new: OUT.write_text('\n'.join(sorted(old + new, key=lambda l: (l.split('\t')[1], l))) + '\n')
    return len(new), bad
if __name__ == '__main__':
    for b in URL:
        for c, d, k, _, s in rows(b): print(f'{k[0] if k else "-":9}{k[1] if k else ""} {c} {re.sub(chr(13)+"|"+chr(10),"",s)[:80]}')
