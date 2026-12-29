#!/usr/bin/env python3
"""bursts.py LOG: group the display driver's per-second "fps:" lines into gesture bursts and
characterise each: window, frames, fps while moving, longest frame, frames over 20/34 ms, and the
thermal lines ("tl: h") and CPU-governor lines ("tl: k") inside the same window."""
import re, sys, statistics as st

path = sys.argv[1]
gap = float(sys.argv[2]) if len(sys.argv) > 2 else 2.5

fps = re.compile(r'^fps: (\d+\.\d+): (\d+) frames, ([\d.]+) a second while moving \((\d+) in (\d+) ms\), longest (\d+) ms, (\d+) over 20 ms, (\d+) over 34')
heat = re.compile(r'tl: h at (\d+) hottest (\d+) sensor (\d+) limit ([\d,]+) asked ([\d,]+) gpu (\d+)')

frames, heats = [], []
for line in open(path, errors='replace'):
    m = fps.match(line)
    if m:
        g = [float(x) for x in m.groups()]
        frames.append(dict(t=g[0], n=int(g[1]), fps=g[2], moved=int(g[3]), span=g[4],
                           longest=int(g[5]), over20=int(g[6]), over34=int(g[7])))
        continue
    for m in heat.finditer(line):
        heats.append(dict(t=int(m.group(1)) / 1e6, hot=int(m.group(2)) / 10,
                          limit=[int(x) for x in m.group(4).split(',')],
                          asked=[int(x) for x in m.group(5).split(',')]))

bursts, cur = [], []
for f in frames:
    if cur and f['t'] - cur[-1]['t'] > gap:
        bursts.append(cur); cur = []
    cur.append(f)
if cur:
    bursts.append(cur)

print(f"{len(frames)} fps lines, {len(bursts)} bursts (gap > {gap} s)\n")
hdr = f"{'#':>2} {'window (s)':>15} {'secs':>4} {'frames':>6} {'fps':>6} {'p10':>5} {'longest':>7} {'>20ms':>5} {'>34ms':>5} {'hottest':>7} {'throttled clusters':>18}"
print(hdr); print('-' * len(hdr))
for i, b in enumerate(bursts, 1):
    t0, t1 = b[0]['t'], b[-1]['t']
    fpss = sorted(x['fps'] for x in b)
    p10 = fpss[max(0, int(0.10 * len(fpss)))]
    h = [x for x in heats if t0 - 1 <= x['t'] <= t1 + 2]
    hot = max((x['hot'] for x in h), default=float('nan'))
    thr = []
    for x in h:
        for c, (lim, ask) in enumerate(zip(x['limit'], x['asked'])):
            if ask > lim:
                thr.append(f"c{c} {ask}->{lim}")
    thr_s = ', '.join(dict.fromkeys(thr)) or '-'
    print(f"{i:>2} {t0:7.1f}-{t1:<7.1f} {len(b):>4} {sum(x['n'] for x in b):>6} "
          f"{st.median(fpss):>6.1f} {p10:>5.1f} {max(x['longest'] for x in b):>6} ms "
          f"{sum(x['over20'] for x in b):>5} {sum(x['over34'] for x in b):>5} "
          f"{hot:>6.1f}C {thr_s:>18}")

print("\nworst single seconds (lowest fps while moving):")
for f in sorted(frames, key=lambda x: x['fps'])[:10]:
    print(f"  t={f['t']:7.1f} {f['fps']:5.1f} fps ({f['moved']} in {f['span']:.0f} ms) longest {f['longest']} ms, {f['over34']} over 34")
