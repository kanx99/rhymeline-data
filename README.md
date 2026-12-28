# rhymeline-data

各國政府與央行公開的數字，每天自動整理成一個檔 `latest.json`（最近約 14 個月）。
Public figures from governments and central banks, collected daily into one file, `latest.json` (about the last 14 months).

- `latest.json`：`taiex` 是加權指數（開、高、低、收），`series` 是各項指標。`d` 是日期，1970-01-01 起第幾天；`v` 是數值。
- `events.tsv`：台股每日重大訊息，每則只留代號、日期、種類（換董事長、併購、停工、新藥核准……），只加不刪。種類由程式看主旨的用字決定，會有分錯的。另有證交所新聞裡的 ETF 分割（來源代號 N）。
  Taiwan-listed companies' daily material announcements, reduced to code, date and type. Types are assigned by keyword rules and can be wrong. ETF splits come from exchange news (source N).
  美股公司每天向證管會申報的 8-K 也在裡面（`filings.py`）：種類由申報項目決定，換執行長、裁員比例由程式讀本文判斷，會有分錯的。來源欄是「公司編號/文件編號」，接在 `https://www.sec.gov/Archives/edgar/data/` 後面就是原文。
  Also US companies' daily 8-K filings to the SEC, typed by item number. The source column completes the EDGAR URL.
- `tw/日期.csv`：台股上市、上櫃每檔當天的開、高、低、收、漲跌、成交股數，2026-12-24 起，沒有還原除權息。`prices.py` 每天存，因為開放資料只給最新一天。
  Daily open, high, low, close, change and volume for every TWSE and TPEx listing since 2026-12-24, not adjusted for dividends.
- `tw.tsv`：App 用的台股最近 90 個交易日收盤（833 檔），股數照最新的配股、分割、減資換算，現金股利不還原。`tw.py` 每天算；2026-12-24 以前的（`tw/seed.tsv`）整理自 [mayfish/Dashboard](https://github.com/mayfish/Dashboard)、[88jiayu/tw-chip-open-data](https://github.com/88jiayu/tw-chip-open-data) 每天存下的同一份開放資料。
  Recent closes for Taiwan listings used by the app, adjusted for stock dividends, splits and capital reductions but not cash dividends. Closes before 2026-12-24 come from public daily snapshots of the same open datasets.
- `us/日期.csv`：美股和美國 ETF 每檔當天的開、高、低、收、成交筆數，2026-12-18 起，沒有還原分割。只算 IEX 一家交易所的成交，不是官方收盤。最後一欄是收盤怎麼來的：t 收盤前一分鐘內的成交、q 報價中間價、o 當天較早的成交、s 證管會檔案（只有收盤）。
  Daily open, high, low, close and trade count per US listing, computed from trades on IEX only; not official closing prices and not split-adjusted.
- `us.tsv`：App 用的最近 90 個交易日收盤，照最新分割換算。`us.py`、`iex/tops.c` 每天算。
  Recent closes used by the app, split-adjusted.
- `sources.py`：每一項的來源、授權和抓法。
- `app.json`：App 的廣告設定，不是資料。App settings, not data.
- `update.py`：抓資料。抓不到或差太多的，留上一次的。

## 來源與授權 / Sources and licences

| 來源 Source | 授權 Licence |
|---|---|
| 臺灣證券交易所、證券櫃檯買賣中心（重大訊息：data.gov.tw [18415](https://data.gov.tw/dataset/18415)、[18418](https://data.gov.tw/dataset/18418)；股價：[11549](https://data.gov.tw/dataset/11549)、[11370](https://data.gov.tw/dataset/11370)；除權預告：證交所、櫃買中心 OpenAPI）、臺灣期貨交易所、中央銀行、國家發展委員會、經濟部、財政部關務署 | [政府資料開放授權條款第 1 版](https://data.gov.tw/license) |
| Investors Exchange (IEX) | Data provided for free by IEX. By accessing or using IEX Historical Data, you agree to the [IEX Historical Data Terms of Use](https://www.iex.io/legal/hist-data-terms). |
| US SEC (EDGAR), US Treasury, OFR, Federal Reserve Board, BLS, CFTC, FHFA, FDIC, NOAA, USGS | [US government works](https://www.usa.gov/government-copyright) |
| Federal Reserve Bank of New York | [Terms of use](https://www.newyorkfed.org/privacy/termsofuse) |
| Ministry of Finance, Japan | [PDL 1.0](https://www.mof.go.jp/english/about_mof/notice/index.html) |
| Bank of England | [Open Government Licence](https://www.bankofengland.co.uk/legal) |
| Deutsche Bundesbank | [Terms of use](https://www.bundesbank.de/en/homepage/user-information/terms-of-use-642972) |
| Economic Policy Uncertainty (Baker, Bloom, Davis) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Wikimedia page views | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |

部分數字經過換算（年增率、移動平均、相減），可能有錯。各機關沒有認可或推薦這份整理，也不是投資建議。
Some figures are derived (growth rates, averages, differences) and may contain errors. None of these agencies endorse this compilation. Not investment advice.
