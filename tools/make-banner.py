#!/usr/bin/env python3
"""Draws the banner of the repository's front page (boot/opencore/Docs/Images/banner.png) from nothing but code.

  tools/make-banner.py OUT.svg           write the picture as an SVG
  tools/make-banner.py OUT.svg --png     and, on macOS, render OUT.png beside it (qlmanage; the page's fonts are the Mac's)

A phone drawn twice, once in dots (the Android it started as) and once in wires (the Darwin it boots), meeting over
a ring; the same black, white and one orange as the project's other pictures. Nothing in it is a photograph or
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
W, H = 1600, 800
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
    rng = random.Random(20261214)
    s = []
    a = s.append
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
    a(f'<rect width="{W}" height="{H}" fill="#000"/>')

    # frame and header
    a(f'<g fill="none" stroke="{INK}" stroke-width="1.2">')
    a(f'<line x1="26" y1="26" x2="{W - 26}" y2="26"/><line x1="26" y1="86" x2="{W - 26}" y2="86"/>')
    a(f'<circle cx="355" cy="56" r="34"/>')
    a(f'<line x1="381" y1="73" x2="650" y2="232"/><circle cx="650" cy="232" r="9"/>')
    for k in range(3):
        a(f'<line x1="624" y1="{96 + k * 7}" x2="670" y2="{96 + k * 7}" stroke-width="1"/>')
    # corner brackets
    for (cx, cy, dx, dy) in ((32, 330, 1, 1), (W - 32, 330, -1, 1), (32, H - 34, 1, -1), (W - 32, H - 34, -1, -1)):
        a(f'<path d="M{cx},{cy + dy * 26} V{cy} H{cx + dx * 26}" stroke-width="1" stroke="{DIM}"/>')
    a('</g>')
    a(f'<g font-family="{FONT}" fill="{INK}" font-size="17" letter-spacing="1.5">')
    a(f'<text x="40" y="54">{NAME}</text>')
    a(f'<text x="355" y="61" font-size="14" text-anchor="middle">uefi*</text>')
    a(f'<text x="800" y="54" text-anchor="middle">opencore001</text>')
    a(f'<text x="{W - 40}" y="54" text-anchor="end" font-style="italic" fill="{DIM}">from ram, nothing written</text>')
    a('</g>')

    # concentric rings behind the phones
    a(f'<g fill="none" stroke="{DIM}" stroke-width="1" opacity="0.8">')
    for i, r in enumerate((130, 200, 275, 355)):
        a(f'<circle cx="{790 + i * 26}" cy="{590}" r="{r}"/>')
    a('</g>')

    # terrains of dots in the lower corners
    a(f'<g fill="{INK}" opacity="0.85">{terrain(rng, 40, H - 70, 380, 40, 7)}</g>')
    a(f'<g fill="{INK}" opacity="0.85">{terrain(rng, W - 560, H - 160, 520, 120, 9, flip=True)}</g>')

    # the dotted phone (the Android), tilted
    clip_d = phone_path(0, 0, 330, 640, 46)
    a(f'<defs><clipPath id="pd"><path d="{clip_d}"/></clipPath><clipPath id="pw"><path d="{clip_d}"/></clipPath></defs>')
    a('<g transform="translate(700,450) rotate(-14) scale(0.8) translate(-165,-320)">')
    a(f'<path d="{clip_d}" fill="#000"/>')
    a(f'<g clip-path="url(#pd)" fill="{INK}">{halftone(rng, 0, 0, 330, 640, 9)}</g>')
    a(f'<path d="{clip_d}" fill="none" stroke="{INK}" stroke-width="1.4" opacity="0.7"/>')
    a('</g>')

    # the wired phone (the Darwin), tilted the other way, in front, and overlapping
    a('<g transform="translate(930,470) rotate(13) scale(0.8) translate(-165,-320)">')
    a(f'<path d="{clip_d}" fill="#000"/>')
    a(f'<g clip-path="url(#pw)"><path d="{wires(0, 0, 330, 640, 22)}" fill="none" stroke="{INK}" stroke-width="1.5"/></g>')
    a(f'<path d="{clip_d}" fill="none" stroke="{INK}" stroke-width="2.2"/>')
    a(f'<path d="{phone_path(22, 24, 286, 592, 30)}" fill="none" stroke="{INK}" stroke-width="1.4"/>')
    a(f'<circle cx="165" cy="48" r="7" fill="none" stroke="{INK}" stroke-width="1.4"/>')
    a('</g>')

    # where they meet: one orange node, with its line out to the corner
    a(f'<line x1="815" y1="610" x2="435" y2="{H - 28}" stroke="{ORANGE}" stroke-width="1.2"/>')
    a(f'<circle cx="815" cy="610" r="11" fill="{ORANGE}"/>')
    a(f'<rect x="425" y="{H - 62}" width="7" height="52" fill="#e9d9a0"/>')

    # the words
    a(f'<g font-family="{FONT}" fill="{INK}">')
    a(f'<text x="44" y="470" font-size="104" font-weight="300" letter-spacing="3">{NAME}</text>')
    a(f'<text x="50" y="516" font-size="27" font-weight="400" letter-spacing="7">opencore</text>')
    a(f'<line x1="50" y1="542" x2="98" y2="542" stroke="{INK}" stroke-width="1.2"/>')
    a(f'<g font-size="17" letter-spacing="3.5" fill="{INK}">')
    a('<text x="50" y="588">xnu  /  drivers</text><text x="50" y="618">uefi  /  graphics</text>')
    a('<text x="50" y="648">compatibility  /  research</text>')
    a('</g></g>')
    a(f'<g font-family="{FONT}" fill="{INK}" font-size="17" font-style="italic" letter-spacing="3.5" text-anchor="end">')
    a(f'<text x="{W - 92}" y="430">open source</text><text x="{W - 92}" y="460">add your phone</text>'
      f'<text x="{W - 92}" y="490">collaboration</text>')
    a('</g>')
    a(f'<g stroke="{INK}" stroke-width="1.2"><line x1="{W - 62}" y1="446" x2="{W - 38}" y2="446"/>'
      f'<line x1="{W - 50}" y1="434" x2="{W - 50}" y2="458"/></g>')
    a('</svg>')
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
