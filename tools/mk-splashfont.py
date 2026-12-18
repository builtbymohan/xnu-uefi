#!/usr/bin/env python3
"""The letters of the UEFI's screen, as distance fields: boot/opencore/Platform/OpenDuet/Banner.h (the two words) and Font.h
(what is written where it stops). Needs Pillow and numpy, and Lato Regular (latofonts.com, SIL OFL 1.1):

  tools/mk-splashfont.py Lato-Regular.ttf

A byte is how far that place is from a letter's edge (128: on it, more: inside), so that one small table is sharp at any
size (Splash.h draws it)."""
import sys
from pathlib import Path

import numpy
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / 'boot/opencore/Platform/OpenDuet'
FINE = 8                        # places a cell, each way, the letters are drawn with to be measured
WORD, WORD_EM, WORD_STEP = 'HackiOS', 96, 24
KIND, KIND_EM, KIND_APART = 'UEFI', 48, 6.0      # under it: what it is, its letters a little apart, as capitals are set
TEXT_EM, TEXT_STEP = 26, 48


def field(mask, step: int):
    """MASK (FINE places a cell) as the distances of its cells, a byte each."""
    reach = int(128 / step * FINE) + FINE
    padded = numpy.pad(mask, reach)
    grid = numpy.arange(-reach, reach) + .5
    far = numpy.hypot(*numpy.meshgrid(grid, grid))
    rows, cols = mask.shape[0] // FINE, mask.shape[1] // FINE
    out = numpy.zeros((rows, cols), int)
    for row in range(rows):
        for col in range(cols):
            y, x = row * FINE + FINE // 2, col * FINE + FINE // 2
            near = padded[y:y + 2 * reach, x:x + 2 * reach]
            lit, dark = far[near], far[~near]
            inside, outside = (lit.min() if lit.size else 1e9), (dark.min() if dark.size else 1e9)
            signed = (outside if inside < outside else -inside) / FINE
            out[row, col] = max(0, min(255, round(128 + signed * step)))
    return out


def drawn(letter: str, font, width: int, height: int, left: int, top: int):
    image = Image.new('L', (width * FINE, height * FINE))
    ImageDraw.Draw(image).text((left * FINE, top * FINE), letter, font=font, fill=255)
    return numpy.asarray(image) > 127


def table(values) -> str:
    return ''.join('\t' + ','.join(map(str, values[i:i + 32])) + ',\n' for i in range(0, len(values), 32))


NOTE = ('/* made by tools/mk-splashfont.py from {font}: do not edit.\n'
        ' * Copyright (c) 2010-2013 tyPoland Lukasz Dziedzic, SIL Open Font License 1.1 (LICENSES/other/OFL-1.1).\n'
        ' * A byte: 128 is a letter\'s edge, more is inside, {step} a cell */\n')


def word(file: str, text: str, name: str, em: int, apart: float) -> str:
    """TEXT as one picture, set as the font sets it (its kerning), APART cells more between the letters."""
    font = ImageFont.truetype(file, em * FINE)
    edge, at, whole = 4, 8.0, numpy.zeros((2 * em * FINE, round(font.getlength(text)) + (2 * em + len(text) * 8) * FINE), bool)
    for i, letter in enumerate(text):
        image = Image.new('L', whole.shape[::-1])
        ImageDraw.Draw(image).text((at * FINE, 8 * FINE), letter, font=font, fill=255)
        whole |= numpy.asarray(image) > 127
        # (how far the pen goes on: the pair's width less the second letter's, which has their kerning in it)
        pair = text[i:i + 2]
        at += (font.getlength(pair) - (font.getlength(pair[1]) if len(pair) > 1 else 0)) / FINE + apart
    rows, cols = numpy.flatnonzero(whole.any(1)), numpy.flatnonzero(whole.any(0))
    y0, y1 = rows[0] // FINE - edge, rows[-1] // FINE + edge + 1
    x0, x1 = cols[0] // FINE - edge, cols[-1] // FINE + edge + 1
    values = field(whole[y0 * FINE:y1 * FINE, x0 * FINE:x1 * FINE], WORD_STEP)
    return (f'\n#define {name}_WIDTH {x1 - x0}\n#define {name}_HEIGHT {y1 - y0}\n'
            f'static const unsigned char {name.lower()}[{name}_WIDTH * {name}_HEIGHT] = {{\n' + table(values.flatten().tolist())
            + '};\n')


def words(file: str):
    (OUT / 'Banner.h').write_text(
        NOTE.format(step=WORD_STEP, font='Lato Regular') + '#define BANNER_EDGE 4          /* cells round the letters */\n'
        f'#define BANNER_STEP {WORD_STEP}\n' + word(file, WORD, 'BANNER', WORD_EM, 0) + word(file, KIND, 'KIND', KIND_EM, KIND_APART))


def text(file: str):
    font = ImageFont.truetype(file, TEXT_EM * FINE)
    edge, size = 3, TEXT_EM + 20
    base = 10 + font.getmetrics()[0] / FINE
    glyphs, data = [], []
    for code in range(32, 127):
        letter = chr(code)
        advance = round(font.getlength(letter) / FINE * 16)
        mask = drawn(letter, font, size + 20, size, 10, 10)
        if not mask.any():
            glyphs.append((0, 0, 0, 0, 0, advance, letter))
            continue
        rows, cols = numpy.flatnonzero(mask.any(1)), numpy.flatnonzero(mask.any(0))
        y0, y1, x0, x1 = rows[0] // FINE - edge, rows[-1] // FINE + edge + 1, cols[0] // FINE - edge, cols[-1] // FINE + edge + 1
        values = field(mask[y0 * FINE:y1 * FINE, x0 * FINE:x1 * FINE], TEXT_STEP)
        glyphs.append((len(data), x1 - x0, y1 - y0, x0 - 10, y0 - round(base - .72 * TEXT_EM), advance, letter))
        data += values.flatten().tolist()
    lines = [f"\t{{ {', '.join(map(str, g[:6]))} }},\t/* {'backslash' if g[6] == chr(92) else 'slash' if g[6] == '/' else 'star' if g[6] == '*' else g[6]} */\n"
             for g in glyphs]
    (OUT / 'Font.h').write_text(
        NOTE.format(step=TEXT_STEP, font='Lato Regular') + f'#define FONT_EM {TEXT_EM}\n#define FONT_STEP {TEXT_STEP}\n'
        '/* \' \' to \'~\': where its bytes start, cells across, cells down, from the pen to its left, from a capital\'s top to its\n'
        ' * top, and how far the pen goes on (sixteenths of a cell) */\n'
        'static const struct { uint16_t at; uint8_t width, height; int8_t left, top; uint16_t advance; } font_glyphs[95] = {\n'
        + ''.join(lines) + f'}};\nstatic const uint8_t font_data[{len(data)}] = {{\n' + table(data) + '};\n')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    words(sys.argv[1])
    text(sys.argv[1])
