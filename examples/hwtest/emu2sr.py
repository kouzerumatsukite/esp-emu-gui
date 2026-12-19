#!/usr/bin/env python3
"""Turn an esp8266emu --gpio-csv file into a sigrok-style .sr zip (D0=GPIO5, D1=GPIO4, D2=GPIO11 CS, D6=GPIO6 SCLK) so dec16.py can read it."""
import sys, zipfile, csv
import numpy as np
src, dst = sys.argv[1], sys.argv[2]
rate = 48e6
pinbit = {5: 0, 4: 1, 11: 2, 6: 6}
ev = []
with open(src) as f:
    for r in csv.DictReader(f):
        p = int(r['pin'])
        if p in pinbit: ev.append((float(r['time_ns']), pinbit[p], int(r['level'])))
end = ev[-1][0] + 1e6
n = int(end * 1e-9 * rate)
d = np.zeros(n, dtype=np.uint8)
state = 0b100  # CS idles high
d[:] = state
for t, b, lv in ev:
    i = int(t * 1e-9 * rate)
    state = (state | (1 << b)) if lv else (state & ~(1 << b))
    d[i:] = state
with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr('version', '2')
    z.writestr('metadata', '[device 1]\ncapturefile=logic-1\ntotal probes=8\nsamplerate=48 MHz\nunitsize=1\n')
    z.writestr('logic-1-1', d.tobytes())
print(dst, n, 'samples')
