#!/usr/bin/env python3
"""Makes arch/arm64/boot/src/picker_mark.h: HakiOS's mark (boot/opencore/Resources/HakiOS.png), box-filtered to 64 x 64
levels of grey, for the picker to draw above its entries. Run it when the logo changes; the header is tracked."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'boot' / 'opencore'))
from Library.OcBootLogoLib import read_png  # noqa: E402

SIZE = 64


def main() -> None:
    width, height, bpp, pixels = read_png((ROOT / 'boot/opencore/Resources/HakiOS.png').read_bytes())
    grey = [pixels[(y * width + x) * bpp] for y in range(height) for x in range(width)]
    rows = []
    for ty in range(SIZE):
        y0, y1 = ty * height // SIZE, (ty + 1) * height // SIZE
        row = []
        for tx in range(SIZE):
            x0, x1 = tx * width // SIZE, (tx + 1) * width // SIZE
            cell = [grey[y * width + x] for y in range(y0, y1) for x in range(x0, x1)]
            row.append(sum(cell) // len(cell))
        rows.append(row)
    out = ['/* made by tools/mk-pickermark.py from boot/opencore/Resources/HakiOS.png: do not edit */',
           f'#define PICKER_MARK {SIZE}', 'static const unsigned char picker_mark[PICKER_MARK * PICKER_MARK] = {']
    out += ['\t' + ','.join(str(v) for v in row) + ',' for row in rows]
    out.append('};')
    (ROOT / 'arch/arm64/boot/src/picker_mark.h').write_text('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
