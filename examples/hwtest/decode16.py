#!/usr/bin/env python3
"""Decode a hwtest16 sigrok capture: D0=GPIO5 sync, D1=GPIO4 signal, D2=flash CS, D4..D6 flash MISO/MOSI/SCLK."""
import sys, zipfile, re
import numpy as np

path = sys.argv[1]
z = zipfile.ZipFile(path)
meta = z.read('metadata').decode()
rate = float(re.search(r'samplerate=([\d.]+) MHz', meta).group(1)) * 1e6
chunks = sorted((n for n in z.namelist() if n.startswith('logic-1-')), key=lambda n: int(n.rsplit('-', 1)[1]))
d = np.frombuffer(b''.join(z.read(n) for n in chunks), dtype=np.uint8)
us = 1e6 / rate

def ch(c): return (d >> c) & 1
def edges(b): return np.flatnonzero(np.diff(b)) + 1

sync, sig, cs, sclk = ch(0), ch(1), ch(2), ch(6)
se = edges(sync)
# low pulses on sync: (start, width_us)
lows = []
for i, e in enumerate(se):
    if sync[e] == 0 and i + 1 < len(se):
        lows.append((e, (se[i + 1] - e) * us, se[i + 1]))
highs = [(e, (se[i + 1] - e) * us) for i, e in enumerate(se) if sync[e] == 1 and i + 1 < len(se)]
cal = [h for h in highs if 900 < h[1] < 1100]
print(f"capture {len(d)/rate*1e3:.2f} ms at {rate/1e6:g} MS/s; calibration pulses (us): {[round(float(h[1]), 2) for h in cal]}")
if cal:
    print(f"  -> CPU clock ~ {80000/cal[0][1]:.2f} MHz")

# Walk the sync lows into events
events = []
i = 0
while i < len(lows):
    s, w, rise = lows[i]
    if 25 < w < 35 and i + 1 < len(lows) and 25 < lows[i + 1][1] < 35:
        events.append(('word', lows[i + 1][2])); i += 2; continue
    if 45 < w < 55:
        p = 0; j = i + 1; last = rise
        while j < len(lows) and 15 < lows[j][1] < 25 and (lows[j][0] - last) * us < 30:
            p += 1; last = lows[j][2]; j += 1
        events.append(('phase', p, s, last)); i = j; continue
    i += 1

def decode_word(rise):
    # 32 bits MSB first, ~100 us after the second dip rises; the bit period is 10 us + loop overhead, so fit (T, t0) to the edges
    e = edges(sig[rise:rise + int(600 / us)]) * us
    best = (1e9, 10.0, 100.0)
    for T in np.arange(10.0, 10.7, 0.005):
        for t0 in np.arange(99.0, 103.0, 0.05):
            k = (e - t0) / T
            r = np.abs(k - np.round(k)).max() if len(e) else 0
            if r < best[0]: best = (r, T, t0)
    _, T, t0 = best
    bits = [int(sig[rise + int((t0 + T * (k + 0.5)) / us)]) for k in range(32)]
    return int(''.join(map(str, bits)), 2)

names = {1: 'original', 2: 'CLOCK=0x80000000 (sysclk)', 3: 'CLOCK /2', 4: 'CLOCK /4', 5: 'CLOCK /8', 6: 'CLOCK /16',
         7: 'CLOCK pre=1,N=1 (/4)', 8: 'CLOCK=0, CTRL|0x1000', 9: 'CLOCK=0, CTRL div=3', 10: 'CLOCK=0, CTRL orig'}
cse = edges(cs)
words = []
frame = 0
phases = [e for e in events if e[0] == 'phase']
for k, ev in enumerate(events):
    if ev[0] == 'word':
        w = decode_word(ev[1]); words.append(w)
        print(f"word: 0x{w:08X}  ({'SPI_CTRL' if len(words) % 2 else 'SPI_CLOCK'})")
        continue
    _, p, s, end = ev
    nxt = events[k + 1][2] if k + 1 < len(events) and events[k + 1][0] == 'phase' else (events[k + 1][1] if k + 1 < len(events) else len(d))
    if p == 1: frame += 1; print(f"--- frame {frame}")
    lowcs = []
    for idx, e in enumerate(cse):
        if e <= end or e >= nxt: continue
        if cs[e] == 0 and idx + 1 < len(cse):
            f = cse[idx + 1]
            nclk = int(np.count_nonzero(np.diff(sclk[e:f]) == 1))
            lowcs.append(((f - e) * us, nclk))
    desc = ', '.join(f"{w:.2f} us/{n} clk" for w, n in lowcs)
    print(f"phase {p:2d} {names.get(p, '?'):28s} CS lows: {len(lowcs)}  [{desc}]")
