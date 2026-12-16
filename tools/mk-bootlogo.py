#!/usr/bin/env python3
"""Make boot/opencore/Resources/Darwin.png, the boot logo, from the coloured artwork of the mark (the Android's head
over the bitten apple, on a wallpaper): the head is what is green in it, the body what is pale, the eyes what is black.
Drawn light grey on black, SIZE pixels square.
  mk-bootlogo.py ARTWORK.png [OUT.png]
"""
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'boot' / 'opencore'))
from Library.OcBootLogoLib import read_png          # noqa: E402

SIZE = 500


def png(width, height, rows):
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    raw = b''.join(b'\0' + row for row in rows)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def main():
    width, height, bpp, pixels = read_png(Path(sys.argv[1]).read_bytes())
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / 'boot/opencore/Resources/Darwin.png'
    # (the body's colour, from a pixel well inside it)
    p = ((height * 3 // 4) * width + width // 2) * bpp
    body = pixels[p:p + 3]
    rows = []
    for y in range(SIZE):
        row = bytearray()
        for x in range(SIZE):
            # (the mean of the 2 x 2 pixels of the artwork, as the picture is 1000 wide)
            sx, sy = x * width // SIZE, y * height // SIZE
            acc = 0.0
            for dy in range(width // SIZE):
                for dx in range(width // SIZE):
                    q = ((sy + dy) * width + sx + dx) * bpp
                    r, g, b = pixels[q], pixels[q + 1], pixels[q + 2]
                    green = g - max(r, b) > 40
                    pale = abs(r - body[0]) + abs(g - body[1]) + abs(b - body[2]) < 60
                    dark = r + g + b < 120
                    acc += 0.0 if dark else (1.0 if green or pale else 0.0)
            level = int(228 * acc / ((width // SIZE) ** 2))
            row += bytes((level, level, level))
        rows.append(bytes(row))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png(SIZE, SIZE, rows))
    print(f'{out}: {SIZE} x {SIZE}')


main()
