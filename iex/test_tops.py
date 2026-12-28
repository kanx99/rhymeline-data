"""用自己做的小封包檔測 tops.c：pcap、pcapng 各一次。跑法：python3 iex/test_tops.py <編好的 tops>"""
import struct, subprocess, sys, datetime, zoneinfo
NY = zoneinfo.ZoneInfo('America/New_York')
def t(h, m): return int(datetime.datetime(2026, 12, 24, h, m, tzinfo=NY).timestamp()) * 10**9
def trade(sym, price, when, flags=0): return b'T' + bytes([flags]) + struct.pack('<Q', when) + sym.ljust(8).encode() + struct.pack('<IQQ', 100, round(price * 1e4), 1)
def quote(sym, bid, ask, when, flags=0): return b'Q' + bytes([flags]) + struct.pack('<Q', when) + sym.ljust(8).encode() + struct.pack('<IQQI', 100, round(bid * 1e4), round(ask * 1e4), 100)
def packet(msgs):
    body = b''.join(struct.pack('<H', len(m)) + m for m in msgs)
    tp = struct.pack('<BBHIIHHQQQ', 1, 0, 0x8003, 1, 1, len(body), len(msgs), 0, 1, 0) + body
    ip = bytes([0x45, 0]) + struct.pack('>HHHBBH', 28 + len(tp), 0, 0, 64, 17, 0) + bytes(8)
    return bytes(12) + b'\x08\x00' + ip + struct.pack('>HHHH', 1, 2, 8 + len(tp), 0) + tp
def pcap(ps): return struct.pack('<IHHiIII', 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1) + b''.join(struct.pack('<IIII', 0, 0, len(p), len(p)) + p for p in ps)
def ng(ps):
    out = struct.pack('<IIIHHqI', 0x0a0d0d0a, 28, 0x1a2b3c4d, 1, 0, -1, 28) + struct.pack('<IIHHII', 1, 20, 1, 0, 0, 20)
    for p in ps:
        pad = -len(p) % 4; n = 32 + len(p) + pad
        out += struct.pack('<IIIIIII', 6, n, 0, 0, 0, len(p), len(p)) + p + bytes(pad) + struct.pack('<I', n)
    return out
msgs = [trade('AAA', 9, t(8, 0), 0x40), trade('AAA', 10, t(9, 30)), trade('AAA', 12, t(10, 0)), trade('AAA', 99, t(10, 1), 0x20), trade('AAA', 8, t(11, 0)), trade('AAA', 11, t(12, 59), 0x20), trade('AAA', 50, t(14, 0), 0x40), quote('BBB', 20, 20.02, t(12, 58)), quote('BBB', 10, 30, t(12, 59)), quote('BBB', 40, 40.02, t(14, 0), 0x40), quote('BBB', 0, 0, t(12, 59))]
fill = [packet([trade('ZZZ', 5, t(10, 0))] * 200)] * 600
for name, make in (('pcap', pcap), ('pcapng', ng)):
    r = subprocess.run([sys.argv[1]], input=make([packet(msgs[:3]), packet(msgs[3:])] + fill), capture_output=True, env={'TZ': 'America/New_York'})
    assert r.returncode == 0, r.stderr.decode()
    got = dict((x.split('\t')[0], x.split('\t')[1:]) for x in r.stdout.decode().splitlines())
    assert got['AAA'] == ['10.0000', '12.0000', '8.0000', '11.0000', '5', str(12 * 3600 + 59 * 60), '0.0000', '0', '2026-12-24'], got['AAA']
    assert got['BBB'] == ['0.0000'] * 4 + ['0', '0', '20.0100', str(12 * 3600 + 58 * 60), '2026-12-24'], got['BBB']
    print(name, '對')
r = subprocess.run([sys.argv[1]], input=pcap(fill)[:-7], capture_output=True)
assert r.returncode != 0 and not r.stdout; print('斷掉的檔案會拒絕')
