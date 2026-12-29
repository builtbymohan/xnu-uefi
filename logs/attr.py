#!/usr/bin/env python3
"""attr.py LOG [GAP_S]: attribute where frame time goes, per gesture window.

Windows are cut from the touch stream ("tl: p"/"tl: i") with a GAP_S idle gap. Inside each window:
  frames      "tl: v ID ready US shown US done US" -> ready->shown (waited for the panel beat),
              shown->done (composited), and the interval between successive readys (frame period)
  gpu         "tl: M made US committed US done US gpu US" -> build (committed-made) and
              done-committed (driver+GPU), and the reported gpu time
  submit      "tl: q N took US" (the submit call itself) and "tl: Q ... B buffers" (its size)
  fence       "tl: f fence US at US" (waits over 1 ms, i.e. what held a frame up)
  app         "tl: a main_woke commit_began done" (SpringBoard's own turn: wake->commit, commit itself)
Prints a per-window table, then the worst windows in detail.
"""
import re, sys, statistics as st
from collections import defaultdict

path = sys.argv[1]
gap = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5

RX = {
    'p': re.compile(r'^tl: p (\d+) (\d+) (\d+) (\d+) at (\d+)'),
    'i': re.compile(r'^tl: i (\d+) posted (\d+) read (\d+) sent (\d+)'),
    'v': re.compile(r'^tl: v (\d+) ready (\d+) shown (\d+) done (\d+) composed (\d+) target (\d+) late (\d+) lead (\d+)'),
    'M': re.compile(r'^tl: M made (\d+) committed (\d+) done (\d+) gpu (\d+)'),
    'q': re.compile(r'^tl: q (\d+) took (\d+) from (\d+)'),
    'Q': re.compile(r'^tl: Q (\d+) at (\d+): (\d+) buffers, (\d+) big, (\d+) words'),
    'f': re.compile(r'^tl: f (\w+) (\d+) at (\d+)'),
    'a': re.compile(r'^tl: a (\d+) (\d+) (\d+)'),
    'h': re.compile(r'^tl: h at (\d+) hottest (\d+)'),
}
ev = defaultdict(list)
for line in open(path, errors='replace'):
    if not line.startswith('tl: '):
        continue
    k = line[4]
    rx = RX.get(k)
    if rx:
        m = rx.match(line)
        if m:
            g = m.groups()
            ev[k].append([int(x) for x in g] if k != 'f' else [g[0], int(g[1]), int(g[2])])

touches = sorted(e[4] for e in ev['p']) if ev['p'] else sorted(e[1] for e in ev['i'])
if not touches:
    print('no touch samples in the log (touch_lat=1 and a gesture run are both needed)')
    sys.exit(1)

wins, cur = [], [touches[0]]
for t in touches[1:]:
    if t - cur[-1] > gap * 1e6:
        wins.append((cur[0], cur[-1]))
        cur = []
    cur.append(t)
wins.append((cur[0], cur[-1]))
# a window really ends when the frames it caused have been shown
wins = [(a, b + 300_000) for a, b in wins]

def inside(rows, idx, lo, hi):
    return [r for r in rows if lo <= r[idx] <= hi]

def stats(xs):
    if not xs:
        return (0, 0, 0)
    xs = sorted(xs)
    return (st.median(xs), xs[int(0.90 * (len(xs) - 1))], max(xs))

print(f'{len(touches)} touch samples -> {len(wins)} gesture windows (idle gap > {gap} s)\n')
hdr = (f"{'#':>2} {'window (s)':>17} {'fr':>4} {'period':>7} {'ready->shown':>13} {'shown->done':>12} "
       f"{'late':>4} {'gpu buf':>17} {'submit':>13} {'fence':>13} {'sb wake->commit':>15}")
print(hdr); print('-' * len(hdr))

detail = []
for n, (lo, hi) in enumerate(wins, 1):
    v = sorted(inside(ev['v'], 1, lo, hi), key=lambda r: r[1])
    M = inside(ev['M'], 1, lo, hi)
    q = inside(ev['q'], 2, lo, hi)
    f = inside(ev['f'], 2, lo, hi)
    a = inside(ev['a'], 0, lo, hi)
    Q = inside(ev['Q'], 1, lo, hi)

    periods = [(v[i + 1][1] - v[i][1]) / 1e3 for i in range(len(v) - 1) if v[i + 1][1] - v[i][1] < 500_000]
    r2s = [(r[2] - r[1]) / 1e3 for r in v]
    s2d = [(r[3] - r[2]) / 1e3 for r in v]
    late = sum(r[6] for r in v)
    build = [(r[1] - r[0]) / 1e3 for r in M]
    execw = [(r[2] - r[1]) / 1e3 for r in M]
    gput = [r[3] / 1e3 for r in M]
    sub = [r[1] / 1e3 for r in q]
    fen = [r[1] / 1e3 for r in f]
    wake = [(r[1] - r[0]) / 1e3 for r in a]

    def s(xs):
        m, p, x = stats(xs)
        return f'{m:5.1f}/{p:5.1f}/{x:6.1f}' if xs else f'{0:5.1f}/{0:5.1f}/{0:6.1f}'

    pm = stats(periods)[0]
    print(f'{n:>2} {lo/1e6:8.1f}-{hi/1e6:<8.1f} {len(v):>4} {pm:6.1f}m {s(r2s):>13} {s(s2d):>12} '
          f'{late:>4} {s(gput):>17} {s(sub):>13} {s(fen):>13} {s(wake):>15}')
    detail.append((n, lo, hi, sum(gput), max(gput) if gput else 0, max(fen) if fen else 0,
                   max(execw) if execw else 0, sum(r[2] for r in Q), len(v), pm))

print('\n=== the three windows with the most total GPU time ===')
for n, lo, hi, tot, mx, fmx, exmx, words, nfr, pm in sorted(detail, key=lambda d: -d[3])[:3]:
    print(f'\nwindow #{n} {lo/1e6:.1f}-{hi/1e6:.1f} s: {nfr} frames, {pm:.1f} ms median period, '
          f'{tot:.0f} ms GPU total, {words} command-buffer words submitted')
    M = sorted(inside(ev['M'], 1, lo, hi), key=lambda r: -r[3])[:6]
    print('  slowest command buffers (gpu ms / waited ms after commit / built ms):')
    for r in M:
        print(f'    gpu {r[3]/1e3:7.1f}  wait {(r[2]-r[1])/1e3:7.1f}  build {(r[1]-r[0])/1e3:6.1f}')
    q = sorted(inside(ev['q'], 2, lo, hi), key=lambda r: -r[1])[:4]
    print('  slowest submits:')
    for r in q:
        print(f'    fence {r[0]} took {r[1]/1e3:7.1f} ms')
    Q = sorted(inside(ev['Q'], 1, lo, hi), key=lambda r: -r[2])[:4]
    print('  biggest submits:')
    for r in Q:
        print(f'    fence {r[0]}: {r[2]} buffers, {r[3]} big, {r[4]} words')
    f = sorted(inside(ev['f'], 2, lo, hi), key=lambda r: -r[1])[:4]
    print('  longest fence waits:')
    for r in f:
        print(f'    {r[1]/1e3:7.1f} ms at {r[2]/1e6:.2f} s')
    v = sorted(inside(ev['v'], 1, lo, hi), key=lambda r: -(r[2] - r[1]))[:4]
    print('  frames that waited longest for the panel:')
    for r in v:
        print(f'    frame {r[0]}: ready->shown {(r[2]-r[1])/1e3:7.1f} ms, shown->done {(r[3]-r[2])/1e3:6.1f} ms, late {r[6]}')
    a = sorted(inside(ev['a'], 0, lo, hi), key=lambda r: -(r[2] - r[0]))[:4]
    print('  slowest SpringBoard turns (wake->commit / commit itself):')
    for r in a:
        print(f'    {(r[1]-r[0])/1e3:7.1f} ms / {(r[2]-r[1])/1e3:6.1f} ms')

h = ev['h']
if h:
    hot = max(r[1] for r in h) / 10
    print(f'\nhottest sensor in the whole log: {hot:.1f} C ({len(h)} thermal samples)')
