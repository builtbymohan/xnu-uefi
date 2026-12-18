"""Phones of many kinds, each as a recovery's dump of it would be: what OpenCore takes it for and the image it makes. Made up
after the public data of such phones; no file of theirs is here.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from Library import OcBootImageLib as bootimg  # noqa: E402
from Library import OcDeviceTreeLib as fdt  # noqa: E402
from Library import OcDuetLib, OcLkLib, OcProfileLib  # noqa: E402
from Platform.OpenCore import OpenCoreBoot, OpenCoreBuild  # noqa: E402

GIB = 1 << 30
LOADERS = (0xF0000000, 0xB0000000, 0x70000000)           # what a kit has a loader for (tools/opencore-kit.py)


class Phone(NamedTuple):
    name: str
    platform: str
    ram: tuple[tuple[int, int], ...]                # (base, end)
    header: int                                     # its boot image's
    size: tuple[int, int]
    screen: int
    partitions: tuple[str, ...]
    vendor: str
    bootloader: str
    made: int                                       # the header of the image for it
    line: int                                       # pixels a line
    payload: int                                    # where its RAM is free for it
    newer: bool = False                             # MediaTek: a property for each thing LK says of the screen


QCOM, MTK = 'qualcomm', 'mediatek'
HIGH = 0x80000000
PHONES = (
    Phone('polaris', 'sdm845', ((HIGH, HIGH + 6 * GIB),), 1, (1080, 2160), 0x9D400000, ('abl_a', 'boot_a'), QCOM, 'ABL', 1, 1080, LOADERS[0]),
    Phone('davinci', 'sm6150', ((HIGH, HIGH + 6 * GIB),), 2, (1080, 2340), 0x9C000000, ('abl', 'boot', 'recovery'), QCOM, 'ABL', 2, 1080, LOADERS[0]),
    Phone('fuxi', 'kalama', ((HIGH, 0xBA000000), (3 * GIB, 6 * GIB)), 4, (1080, 2400), 0xB8000000, ('abl_a', 'init_boot_a'), QCOM, 'ABL', 1, 1080, LOADERS[0]),
    Phone('gts8', 'taro', ((HIGH, HIGH + 8 * GIB),), 4, (1600, 2560), 0xB8000000, ('abl', 'boot', 'recovery'), QCOM, 'ABL', 1, 1600, LOADERS[0]),
    Phone('tiny', 'sdm439', ((HIGH, HIGH + 2 * GIB),), 1, (720, 1440), 0x90000000, ('abl', 'boot', 'recovery'), QCOM, 'ABL', 1, 720, LOADERS[0]),
    Phone('old2g', 'msm8996', ((HIGH, HIGH + GIB),), 0, (1440, 2560), 0x83400000, ('aboot', 'boot', 'recovery'), QCOM, 'LK', 0, 1440, LOADERS[1]),
    Phone('mtsmall', 'mt6739', ((GIB, 0x7E000000),), 0, (480, 960), 0x7C000000, ('lk', 'boot', 'recovery'), MTK, 'LK', 0, 480, LOADERS[2]),
    Phone('rmx1811', 'mt6771', ((GIB, 0xBC000000),), 1, (720, 1520), 0xBA000000, ('lk', 'boot', 'recovery'), MTK, 'LK', 1, 736, LOADERS[1]),
    Phone('begonia', 'mt6785', ((GIB, 7 * GIB),), 2, (1080, 2340), 0x7DC80000, ('lk', 'boot', 'recovery'), MTK, 'LK', 2, 1088, LOADERS[0], True),
    Phone('ares', 'mt6893', ((GIB, 9 * GIB),), 3, (1080, 2400), 0x23C000000, ('lk_a', 'boot_a', 'vendor_boot_a'), MTK, 'LK', 3, 1088, LOADERS[0], True),
    Phone('camellia', 'mt6833', ((GIB, 5 * GIB),), 4, (1080, 2400), 0x7D000000, ('lk_a', 'boot_a', 'vendor_boot_a'), MTK, 'LK', 4, 1088, LOADERS[0], True),
    Phone('mttab', 'mt8183', ((GIB, 5 * GIB),), 2, (1200, 1920), 0x7C000000, ('lk', 'boot', 'recovery'), MTK, 'LK', 2, 1216, LOADERS[0]),
    Phone('oriole', 'gs101', ((HIGH, 4 * GIB), (0x880000000, 0xA00000000)), 4, (1080, 2400), 0xFAC00000, ('boot_a', 'vendor_boot_a'), 'google', 'ABL', 1, 1080, LOADERS[0]),
    Phone('beyond1lte', 'exynos9820', ((HIGH, 4 * GIB),), 1, (1440, 3040), 0xCA000000, ('BOOT', 'RECOVERY'), 'samsung', 'ABL', 1, 1440, LOADERS[0]),
)


def cells(*values: int) -> bytes:
    return struct.pack(f'>{len(values)}I', *values)


def wide(*values: int) -> bytes:
    return struct.pack(f'>{len(values)}Q', *values)


def tree(phone: Phone) -> fdt.Node:
    root = fdt.Node()
    root.props = {'#address-cells': cells(2), '#size-cells': cells(2), 'model': phone.name.encode() + b'\0'}
    root.child('memory', create=True).props = {'device_type': b'memory\0',
                                               'reg': wide(*(v for base, end in phone.ram for v in (base, end - base)))}
    if phone.vendor == MTK:
        root.child('chosen', create=True).props = {
            'atag,videolfb-fb_base_h': cells(phone.screen >> 32), 'atag,videolfb-fb_base_l': cells(phone.screen & 0xFFFFFFFF),
            'atag,videolfb-vramSize': cells(0x1800000)} if phone.newer else {
            'atag,videolfb': struct.pack('<Q3I', phone.screen, 1, 6000, 0x1800000) + b'panel\0'}
    else:
        kept = root.child('reserved-memory', create=True)
        kept.props = {'#address-cells': cells(2), '#size-cells': cells(2), 'ranges': b''}
        kept.child(f'splash_region@{phone.screen:x}', create=True).props = {'reg': wide(phone.screen, 0x2400000)}
    return root


def dump(folder: Path, phone: Phone) -> dict:
    for name in ('dtb', 'boot'):
        (folder / name).mkdir()
    (folder / 'dtb/android.dtb').write_bytes(fdt.to_dtb(tree(phone)))
    dtb = fdt.to_dtb(tree(phone)) if phone.header == 2 else b''
    (folder / 'boot/header.bin').write_bytes(bootimg.android_image(b'kernel', phone.header, dtb)[:4096])
    (folder / 'display.json').write_text(json.dumps(dict(zip(('width', 'height'), phone.size))))
    (folder / 'partitions.json').write_text(json.dumps({name: {} for name in phone.partitions}))
    hardware = {QCOM: 'qcom'}.get(phone.vendor, phone.platform)
    maker = {'google': 'Google', 'samsung': 'samsung'}.get(phone.vendor, 'Somebody')
    (folder / 'props.json').write_text(json.dumps({
        'ro.product.device': phone.name, 'ro.board.platform': phone.platform, 'ro.hardware': hardware,
        'ro.product.manufacturer': maker, 'ro.soc.manufacturer': maker if phone.vendor == 'google' else ''}))
    return OcProfileLib.profile(folder)


class Phones(unittest.TestCase):
    def each(self, check):
        """CHECK(phone, its profile) for every phone; one that fails is named and the others go on."""
        for phone in PHONES:
            with self.subTest(phone.name), tempfile.TemporaryDirectory() as work:
                check(phone, dump(Path(work), phone))

    def test_what_it_is_taken_for(self):
        def check(phone, p):
            self.assertEqual((p['vendor'], p['boot']['bootloader']), (phone.vendor, phone.bootloader))
            self.assertEqual((p['display']['framebuffer'], p['display'].get('stride', phone.size[0])), (phone.screen, phone.line))
            self.assertEqual(OpenCoreBuild.header_version(p), phone.made)
        self.each(check)

    def test_where_the_payload_goes(self):
        def check(phone, _):
            root = tree(phone)
            regs = OcProfileLib.regs_by_path(root)
            free = [base for base in LOADERS if not OcProfileLib.payload_room(root, regs, base)]
            self.assertEqual(free[:1], [phone.payload])
        self.each(check)

    def test_the_image(self):
        """Made as for the phone, then taken apart: the screen in OpenDuet's config, and the payload where it looks."""
        head = bytearray(0x1000)
        head[56:60] = b'ARMd'
        head[OcDuetLib.CONFIG_AT:OcDuetLib.CONFIG_AT + 4] = b'ODCF'
        payload = bootimg.payload([('loader.efi', b'MZ' + bytes(100))])
        def check(phone, p):
            config = OpenCoreBuild.make_config(p, [], 'stock', [])
            fb = OpenCoreBoot.screen_of(config)
            self.assertEqual(fb, (phone.screen, *phone.size, phone.line))
            trees = fdt.to_dtb(tree(phone))
            in_ramdisk = phone.bootloader == OcLkLib.LK and OcLkLib.payload_in_ramdisk(phone.made)
            make = OcDuetLib.lk_image if in_ramdisk else OcDuetLib.boot_image
            image = make(bytes(head), payload, trees, fb, phone.made, phone.payload)
            parts = bootimg.parts_of(image)
            self.assertEqual(bootimg.header_of(image)['version'], phone.made)
            kernel = bootimg.unpack_kernel(parts.kernel)[1]
            block = OcDuetLib.CONFIG.unpack_from(kernel, OcDuetLib.CONFIG_AT)
            self.assertEqual((block[3], *block[5:9]), (phone.payload, phone.screen, *phone.size, phone.line))
            self.assertEqual(block[11], OcDuetLib.IN_RAMDISK if in_ramdisk else 0)
            found = parts.ramdisk if in_ramdisk else kernel[block[2]:]
            self.assertEqual(found[:len(payload)], payload)
        self.each(check)


if __name__ == '__main__':
    unittest.main()
