"""Which iPhone a phone is made to be, and the identity that goes with it.

On a PC one chooses the Mac a Hackintosh pretends to be (SMBIOS' SystemProductName). Here it is the iPhone: its product
type (iPhone12,1) names it in PlatformInfo > Generic, and its device tree (from an IPSW one has; nothing of Apple's is in
this repository) is the identity the loader gives Darwin. `models()` lists the iPhones, `nearest()` picks the one whose
screen is nearest a phone's, `choose()` puts one in an EFI folder, with its device tree when one is given.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from . import OcConfigurationLib as C
from . import OcEntryLib

TABLE = Path(__file__).resolve().parents[1] / 'Include' / 'Apple.json'
PRODUCT = re.compile(r'iPhone\d+,\d+')


def models() -> dict[str, dict]:
    """The iPhones HakiOS knows, by product type."""
    table = json.loads(TABLE.read_text())
    return {k: v for k, v in table.items() if not k.startswith('_')}


def nearest(width: int, height: int) -> str:
    """The iPhone whose screen has the shape (then the size) nearest WIDTH x HEIGHT: a phone's, whichever side is longer.
    One HakiOS has seen boot wins a tie."""
    short, long_ = sorted((width, height))
    if short <= 0:
        raise C.ConfigError('the screen has no size')

    def distance(item):
        model, each = item
        s, l = sorted((each['width'], each['height']))
        shape = abs(math.log((l / s) / (long_ / short)))
        size = abs(math.log(s / short)) / 4
        return (shape + size, 0 if each.get('tested') else 1, model)
    return min(models().items(), key=distance)[0]


def entry(model: str) -> dict:
    found = models().get(model)
    if found is None:
        raise C.ConfigError(f'{model}: not an iPhone HakiOS has ({", ".join(models())})'
                            if PRODUCT.fullmatch(model) else f'{model}: an iPhone\'s product type is like iPhone12,1')
    return found


def current(efi: Path) -> dict:
    """The iPhone the folder's config says."""
    generic = C.load(efi)['PlatformInfo']['Generic']
    return {'model': generic.get('SystemProductName', ''), 'name': generic.get('SystemName', '')}


def choose(efi: Path, model: str, file: Path | None = None) -> str:
    """MODEL as the iPhone of the folder; with FILE (an IPSW, a device tree) its device tree as the identity as well.
    Returns what was done, in a line."""
    found = entry(model)
    if file is not None:
        OcEntryLib.replace(efi, 'identity', file, model)    # (first: a file that does not fit changes nothing)
    config = C.load(efi)
    generic = config['PlatformInfo']['Generic']
    generic['SystemProductName'] = model
    generic['SystemName'] = found['name']
    C.save(efi, config)
    return f'{found["name"]} ({model})' + (f', its device tree from {file.name}' if file is not None else
                                           ', without its device tree')
