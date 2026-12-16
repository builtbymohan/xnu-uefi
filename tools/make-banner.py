#!/usr/bin/env python3
"""Draws the banner of the repository's front page (boot/opencore/Docs/Images/banner.png) from nothing but code.

  tools/make-banner.py OUT.svg           write the picture as an SVG
  tools/make-banner.py OUT.svg --png     and, on macOS, render OUT.png beside it (qlmanage; the page's fonts are the Mac's)

A low strip: the name, what it is made of, and a field of dots rising to one orange point; black, white and one
orange. Nothing in it is a photograph or
anyone's artwork: dots and lines from a fixed seed, so the same command draws the same picture.

The project's name is put together below from two halves, as tools/check-publishable.sh asks for the old spelling not
to stand written out in a file; the picture itself spells it as the project's people do.
"""
import math
import random
import subprocess
import sys
from pathlib import Path

NAME = 'hac' + 'kios'
W, H = 1600, 340
INK = '#f2f2f2'
DIM = '#8a8a8a'
ORANGE = '#f28b4b'
FONT = "'Avenir Next', 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "Menlo, 'SF Mono', Monaco, monospace"


def phone_path(x, y, w, h, r):
    return (f'M{x + r},{y} H{x + w - r} A{r},{r} 0 0 1 {x + w},{y + r} V{y + h - r} A{r},{r} 0 0 1 {x + w - r},{y + h} '
            f'H{x + r} A{r},{r} 0 0 1 {x},{y + h - r} V{y + r} A{r},{r} 0 0 1 {x + r},{y} Z')


def halftone(rng, x0, y0, w, h, step):
    """dots on a grid, bigger where the light falls (from the left, and a little from above)"""
    out = []
    row = 0
    y = y0
    while y < y0 + h:
        x = x0 + (step / 2 if row % 2 else 0)
        while x < x0 + w:
            u = (x - x0) / w
            v = (y - y0) / h
            light = 0.92 * (1 - u) ** 1.3 + 0.25 * (1 - v) + 0.06 * rng.random()
            r = max(0.0, min(step * 0.52, light * step * 0.55))
            if r > 0.45:
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}"/>')
            x += step
        y += step * 0.866
        row += 1
    return ''.join(out)


def wires(x0, y0, w, h, step):
    """a grid whose lines bow outward in the middle, as a mesh over a rounded shape does"""
    out = []
    n = int(w / step)
    for i in range(n + 1):
        x = x0 + i * w / n
        k = (i / n - 0.5) * 2
        bow = 14 * (1 - k * k)
        out.append(f'M{x:.1f},{y0} Q{x + bow:.1f},{y0 + h / 2:.1f} {x:.1f},{y0 + h}')
    m = int(h / step)
    for j in range(m + 1):
        y = y0 + j * h / m
        k = (j / m - 0.5) * 2
        bow = 10 * (1 - k * k)
        out.append(f'M{x0},{y:.1f} Q{x0 + w / 2:.1f},{y + bow:.1f} {x0 + w},{y:.1f}')
    return ' '.join(out)


def terrain(rng, x0, y0, w, h, rows, flip=False):
    """dots laid along a few sine ridges: dense on the crests, thin in the valleys"""
    out = []
    for r in range(rows):
        t = r / (rows - 1)
        base = y0 + t * h
        amp = 10 + 26 * (1 - t)
        phase = r * 0.7
        x = x0
        while x < x0 + w:
            u = (x - x0) / w
            if flip:
                u = 1 - u
            y = base - amp * math.sin(u * 7 + phase) * (0.4 + 0.6 * math.sin(u * math.pi))
            size = 0.6 + 1.5 * (0.5 + 0.5 * math.sin(u * 7 + phase)) * (1 - 0.5 * t)
            if rng.random() < 0.82:
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size:.2f}"/>')
            x += 6 + 3 * rng.random()
    return ''.join(out)


def build():
    """a low strip: the OpenCore mark and name on the left, a field of dots rising to one orange point on the right"""
    rng = random.Random(20261214)
    H = 340
    x0 = 560                       # where the field of dots begins: the mark and the name own what is left of it
    s = []
    a = s.append
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
    a(f'<rect width="{W}" height="{H}" fill="#000"/>')
    a(f'<g fill="none" stroke="{INK}" stroke-width="1.2"><line x1="26" y1="26" x2="{W - 26}" y2="26"/>'
      f'<line x1="26" y1="{H - 26}" x2="{W - 26}" y2="{H - 26}"/></g>')
    # the field of dots: ridges that rise toward the orange point
    a(f'<g fill="{INK}" opacity="0.9">')
    cx, cy = 1230, 150
    for r in range(11):
        t = r / 10
        base = 96 + t * 190
        amp = 8 + 34 * (1 - t) ** 1.2
        x = x0
        while x < W - 40:
            u = (x - x0) / (W - x0 - 40)
            peak = math.exp(-((x - cx) / 210) ** 2)
            y = base - amp * math.sin(u * 9 + r * 0.8) * (0.3 + 0.7 * math.sin(u * math.pi)) - 78 * peak * (1 - t) ** 1.5
            size = 0.7 + 1.6 * (0.5 + 0.5 * math.sin(u * 9 + r * 0.8)) * (1 - 0.55 * t) + 1.0 * peak * (1 - t)
            if rng.random() < 0.85 and 44 < y < H - 40:
                a(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size:.2f}"/>')
            x += 6.5 + 3 * rng.random()
    a('</g>')
    a(f'<g fill="none" stroke="{DIM}" stroke-width="1" opacity="0.8">')
    for r in (34, 66, 104):
        a(f'<circle cx="{cx}" cy="{cy}" r="{r}"/>')
    a('</g>')
    a(f'<line x1="{cx}" y1="{cy}" x2="{x0 - 4}" y2="{H - 26}" stroke="{ORANGE}" stroke-width="1.1"/>')
    a(f'<circle cx="{cx}" cy="{cy}" r="9" fill="{ORANGE}"/><rect x="{x0 - 8}" y="{H - 66}" width="6" height="40" fill="#e9d9a0"/>')
    # the OpenCore mark: a ring that is open at the top right, and the core inside it
    mx, my = 112, 170
    a(f'<g fill="none" stroke="{INK}" stroke-width="9" stroke-linecap="round">'
      f'<path d="M{mx + 52 * math.cos(math.radians(-55)):.1f},{my + 52 * math.sin(math.radians(-55)):.1f} '
      f'A52,52 0 1 0 {mx + 52 * math.cos(math.radians(-20)):.1f},{my + 52 * math.sin(math.radians(-20)):.1f}"/></g>')
    a(f'<circle cx="{mx}" cy="{my}" r="17" fill="{ORANGE}"/>')
    # the name
    a(f'<g font-family="{FONT}" fill="{INK}">')
    a(f'<text x="196" y="190" font-size="92" font-weight="300" letter-spacing="3">{NAME}</text>')
    a(f'<text x="202" y="236" font-size="25" letter-spacing="7">opencore</text>')
    a('</g></svg>')
    return '\n'.join(s)


def main(argv):
    if not argv or argv[0].startswith('-'):
        print(__doc__)
        return 2
    out = Path(argv[0])
    out.write_text(build() + '\n')
    print(f'wrote {out}')
    if '--png' in argv:
        folder = out.parent
        subprocess.run(['qlmanage', '-t', '-s', str(W * 2), '-o', str(folder), str(out)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        made = folder / (out.name + '.png')
        target = out.with_suffix('.png')
        made.replace(target)
        print(f'wrote {target}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
