/* 讀 IEX 的 TOPS 1.6 封包檔（pcap 或 pcapng，從 stdin），印出每檔當天的開、高、低、收。
 * 只看常規時段的成交（銷售條件沒有「延長時段」）。零股不進高、低，照 IEX 規格；收盤用最後一筆成交，零股也算。
 * Reads IEX TOPS 1.6 captures from stdin and prints each symbol's regular-session open, high, low and last trade.
 * 也記常規時段最後一次窄的買賣報價（差距 0.5% 以內），冷門的整天沒成交時用中間價。
 * 輸出：代號 開 高 低 收 筆數 最後成交時間 報價中間價 報價時間 日期（時間是紐約時間，午夜起第幾秒；沒有就是 0） */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { uint64_t key, n, last, quoted, bid, ask; double o, h, l, c; } Sym;
enum { SLOTS = 1 << 16 };
static Sym table[SLOTS];
static uint64_t packets, trades, breaks, skipped;
static char buf[1 << 22];

static uint16_t u16(const uint8_t *p) { uint16_t v; memcpy(&v, p, 2); return v; }
static uint32_t u32(const uint8_t *p) { uint32_t v; memcpy(&v, p, 4); return v; }
static uint64_t u64(const uint8_t *p) { uint64_t v; memcpy(&v, p, 8); return v; }
static void die(const char *why) { fprintf(stderr, "tops: %s\n", why); exit(1); }
static void need(void *p, size_t n) { if (fread(p, 1, n, stdin) != n) die("檔案中途斷掉"); }

static Sym *find(uint64_t key) {
    uint64_t i = (key * 0x9E3779B97F4A7C15ull) >> 48;
    for (int tries = 0; tries < SLOTS; tries++, i = (i + 1) & (SLOTS - 1))
        if (table[i].key == key || !table[i].key) { table[i].key = key; return &table[i]; }
    die("代號太多"); return NULL;
}

static void message(const uint8_t *m, size_t n) {
    if (n == 42 && m[0] == 'Q') {
        uint64_t bid = u64(m + 22), ask = u64(m + 30);
        if (m[1] & 0xC0 || !bid || ask <= bid || (ask - bid) * 200 > bid) return;   /* 暫停、盤前盤後、太寬的不看 */
        Sym *s = find(u64(m + 10));
        s->bid = bid; s->ask = ask; s->quoted = u64(m + 2);
        return;
    }
    if (n < 38 || (m[0] != 'T' && m[0] != 'B')) return;
    /* 取消的成交很少，只計數；多到會影響結果時 main 會報錯。 */
    if (m[0] == 'B') { breaks++; return; }
    if (m[1] & 0x40) return;
    uint64_t t = u64(m + 2), raw = u64(m + 22);
    double price = raw / 1e4;
    if (raw == 0) return;
    Sym *s = find(u64(m + 10));
    trades++;
    if (!s->n++) s->o = price;
    s->c = price; s->last = t;
    if (!(m[1] & 0x20)) { if (price > s->h) s->h = price; if (!s->l || price < s->l) s->l = price; }
}

static void packet(const uint8_t *p, size_t n) {
    packets++;
    if (n < 14) { skipped++; return; }
    size_t at = 12;
    uint16_t type = (uint16_t)(p[at] << 8 | p[at + 1]);
    while (type == 0x8100 && at + 6 <= n) { at += 4; type = (uint16_t)(p[at] << 8 | p[at + 1]); }
    at += 2;
    if (type != 0x0800 || at + 20 > n || p[at + 9] != 17) { skipped++; return; }
    at += (size_t)(p[at] & 15) * 4 + 8;
    if (at + 40 > n || p[at] != 1 || u16(p + at + 2) != 0x8003) { skipped++; return; }
    size_t end = at + 40 + u16(p + at + 12);
    unsigned count = u16(p + at + 14);
    if (end > n) { skipped++; return; }
    at += 40;
    while (count-- && at + 2 <= end) {
        size_t len = u16(p + at);
        at += 2;
        if (at + len > end) { skipped++; return; }
        message(p + at, len);
        at += len;
    }
}

/* 奈秒 → 紐約時間午夜起第幾秒，順便寫日期。0 就不動。 */
static int clock_of(uint64_t t, char *day) {
    if (!t) return 0;
    time_t sec = (time_t)(t / 1000000000ull);
    struct tm ny; localtime_r(&sec, &ny);
    strftime(day, 11, "%Y-%m-%d", &ny);
    return ny.tm_hour * 3600 + ny.tm_min * 60 + ny.tm_sec;
}

int main(void) {
    static uint8_t b[1 << 20];
    setvbuf(stdin, buf, _IOFBF, sizeof buf);
    need(b, 24);
    uint32_t magic = u32(b);
    if (magic == 0xa1b2c3d4 || magic == 0xa1b23c4d) {
        while (fread(b, 1, 16, stdin) == 16) {
            uint32_t n = u32(b + 8);
            if (n > sizeof b) die("封包太大");
            need(b, n); packet(b, n);
        }
    } else if (magic == 0x0a0d0d0a) {
        uint32_t left = u32(b + 4) - 24;
        if (u32(b + 8) != 0x1a2b3c4d || left > sizeof b) die("看不懂的 pcapng");
        need(b, left);
        while (fread(b, 1, 8, stdin) == 8) {
            uint32_t type = u32(b), n = u32(b + 4);
            if (n < 12 || n - 8 > sizeof b) die("區塊大小不對");
            need(b, n - 8);
            if (type == 6) { uint32_t cap = u32(b + 12); if (cap > n - 32) die("封包大小不對"); packet(b + 20, cap); }
        }
    } else die("不是 pcap");
    if (ferror(stdin)) die("讀不下去");
    fprintf(stderr, "封包 %llu，成交 %llu，取消 %llu，略過 %llu\n", (unsigned long long)packets, (unsigned long long)trades, (unsigned long long)breaks, (unsigned long long)skipped);
    if (trades < 100000 || skipped * 100 > packets || breaks * 1000 > trades) die("數量不對，不輸出");
    for (int i = 0; i < SLOTS; i++) {
        Sym *s = &table[i];
        if (!s->n && !s->quoted) continue;
        char name[9]; memcpy(name, &s->key, 8); name[8] = 0;
        for (int k = 7; k >= 0 && name[k] == ' '; k--) name[k] = 0;
        double lo = s->o < s->c ? s->o : s->c, hi = s->o < s->c ? s->c : s->o;
        if (!s->l || s->l > lo) s->l = lo;
        if (s->h < hi) s->h = hi;
        char day[11];
        int traded = clock_of(s->last, day), quoted = clock_of(s->quoted, day);
        printf("%s\t%.4f\t%.4f\t%.4f\t%.4f\t%llu\t%d\t%.4f\t%d\t%s\n", name, s->o, s->h, s->l, s->c, (unsigned long long)s->n, traded, (s->bid + s->ask) / 2e4, quoted, day);
    }
    return 0;
}
