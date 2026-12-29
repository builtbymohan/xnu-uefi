#!/usr/bin/env python3
"""Join GPUCALL submissions to the kernel clock and show who renders during each second of touch.

A GPUCALL line carries no timestamp, only a monotonic fence; the kernel prints `tl: Q <fence> at
<us>` for the same submit. Joining the two puts every process's GPU work on the same clock as the
touch samples (`tl: p ... at <us>`) and the frame-rate lines (`fps: <sec>: ...`), which is what
separates "the renderer was never asked" from "it rendered and the content did not reach the screen".

usage: wrtime.py LOG [SECONDS-WIDE-BUCKET=1]
"""
import re
import sys
from collections import defaultdict

log = sys.argv[1]
bucket = int(sys.argv[2]) if len(sys.argv) > 2 else 1

fence_proc = {}
subs = []          # (us, proc, words, bos)
touch = []         # us
fps = {}           # sec -> (frames, rate, longest)

re_call = re.compile(r'GPUCALL \{(.*)\}')
re_q = re.compile(r'^tl: Q (\d+) at (\d+):')
re_p = re.compile(r'^tl: p \S+ \S+ \S+ \S+ at (\d+)')
re_fps = re.compile(r'^fps: ([\d.]+): (\d+) frames, ([\d.]+) a second.*longest (\d+) ms')

for raw in open(log, errors='replace'):
    m = re_q.match(raw)
    if m:
        f, us = int(m.group(1)), int(m.group(2))
        proc, words, bos = fence_proc.get(f, ('?', 0, 0))
        subs.append((us, proc, words, bos))
        continue
    if raw.startswith('GPUCALL'):
        c = re_call.search(raw)
        if not c:
            continue
        body = c.group(1)
        def field(name):
            mm = re.search(r'"%s":("?[^,"]*"?)' % name, body)
            return mm.group(1).strip('"') if mm else ''
        f = field('fence')
        if f.isdigit():
            fence_proc[int(f)] = (field('proc'), int(field('words') or 0), int(field('bos') or 0))
        continue
    m = re_p.match(raw)
    if m:
        touch.append(int(m.group(1)))
        continue
    m = re_fps.match(raw)
    if m:
        fps[float(m.group(1))] = (int(m.group(2)), float(m.group(3)), int(m.group(4)))

if not subs:
    print('no submissions joined (no tl: Q lines?)')
    sys.exit(1)

t0 = min(s[0] for s in subs)
t1 = max(s[0] for s in subs)
print('clock %.1f .. %.1f s, %d submissions, %d touch samples' % (t0 / 1e6, t1 / 1e6, len(subs), len(touch)))

per = defaultdict(lambda: defaultdict(int))
words_per = defaultdict(int)
touch_per = defaultdict(int)
for us, proc, words, bos in subs:
    b = int((us - t0) / 1e6 / bucket) * bucket
    per[b][proc] += 1
    words_per[b] += words
for us in touch:
    touch_per[int((us - t0) / 1e6 / bucket) * bucket] += 1

watch = {'WidgetRenderer_D', 'WidgetRenderer_Default', 'SpringBoard', 'chronod', 'backboardd'}
print('\n  t(s)  touch  submits/proc (watched only)                              words   fps  longest')
for b in sorted(per):
    sec = b
    row = '  %5d  %5d  ' % (sec, touch_per.get(b, 0))
    items = sorted(per[b].items(), key=lambda kv: -kv[1])
    watched = ['%s=%d' % (p, n) for p, n in items if p in watch]
    others = sum(n for p, n in items if p not in watch)
    row += (' '.join(watched) if watched else '-').ljust(44)
    if others:
        row += ' +%d other' % others
    row = row.ljust(78) + '%8d' % words_per[b]
    f = [v for k, v in fps.items() if sec <= k / 1.0 < sec + bucket] if fps else []
    if not f:
        for k, v in fps.items():
            if abs(k - t0 / 1e6 - sec) < bucket:
                f.append(v)
    if f:
        fr, rate, longest = max(f, key=lambda v: v[0])
        row += '  %5.1f  %4d ms' % (rate, longest)
    print(row)

print('\ntotal submits by process:')
tot = defaultdict(int)
for us, proc, words, bos in subs:
    tot[proc] += 1
for p, n in sorted(tot.items(), key=lambda kv: -kv[1])[:14]:
    print('  %-28s %d' % (p, n))
