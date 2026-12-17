"""LK phones' boot images, made and read back (Library/OcLkLib.py). No phone and no compiler: OpenDuet is a stand-in.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from Library import OcBootImageLib as bootimg  # noqa: E402
from Library import OcConfigurationLib as C  # noqa: E402
from Library import OcDeviceTreeLib as fdt  # noqa: E402
from Library import OcDuetLib, OcLkLib, OcProfileLib  # noqa: E402
from Platform.OpenCore import OpenCoreBoot, OpenCoreBuild  # noqa: E402

PAGE = 4096
SCREEN = (0x03401000, 1080, 1920, 1080)
# the OnePlus 2's: mkbootimg's base 0, and its page
STOCK = OcLkLib.Addresses(0x00008000, 0x02000000, 0x01E00000)


def cells(*values: int) -> bytes:
    return struct.pack(f'>{len(values)}I', *values)


def tree(name: str, memory: tuple[int, ...] = (), **nodes: dict[str, bytes]) -> bytes:
    """A small DTB: its model, /memory of MEMORY's cells (2 and 2), and NODES with their properties."""
    root = fdt.Node()
    root.props = {'#address-cells': cells(2), '#size-cells': cells(2), 'model': name.encode() + b'\0'}
    if memory:
        root.child('memory', create=True).props = {'device_type': b'memory\0', 'reg': cells(*memory)}
    for node, props in nodes.items():
        root.child(node, create=True).props = dict(props)
    return fdt.to_dtb(root)


def table(version: int, *trees: bytes) -> bytes:
    """dtbTool's dt.img: the first tree serves two boards."""
    words = {1: 5, 2: 6, 3: 10}[version]
    entries = [0, *range(len(trees))]
    at = [PAGE]
    for blob in trees:
        at.append(at[-1] + len(blob) + -len(blob) % PAGE)
    head = b'QCDT' + struct.pack('<2I', version, len(entries))
    for board, i in enumerate(entries):
        fields = [207, board, *([0] * (words - 4)), at[i], len(trees[i])]
        if version == 1:
            fields = [207, board, 0x20001, at[i], len(trees[i])]
        head += struct.pack(f'<{words}I', *fields)
    out = bytearray(head + b'\0' * (PAGE - len(head)))
    for blob in trees:
        out += blob + b'\0' * (-len(blob) % PAGE)
    return bytes(out)


def stand_in() -> bytes:
    """What lk_image asks of an OpenDuet: an arm64 Linux image with a config block."""
    image = bytearray(0x180000)
    image[56:60], image[0x40:0x44] = b'ARMd', b'ODCF'
    return bytes(image)


def stock_image(dt: bytes, mediatek: bool = False, cmdline: str = 'androidboot.hardware=qcom') -> bytes:
    kernel, ramdisk = zlib.compress(bytes(9000)), b'\x1f\x8b' + bytes(5000)
    if mediatek:
        kernel, ramdisk = OcLkLib.mtk_wrap(kernel, 'KERNEL'), OcLkLib.mtk_wrap(ramdisk, 'ROOTFS')
    return bootimg.android_image(kernel, 0, b'', 0, cmdline, PAGE, ramdisk, dt, STOCK)


PAYLOAD = bootimg.payload([('loader.efi', b'MZ' + bytes(510)), ('kernel', bytes(4096))], '-v')


class Table(unittest.TestCase):
    def test_every_version(self):
        trees = [tree('one'), tree('two')]
        for version in (1, 2, 3):
            blob = table(version, *trees)
            self.assertEqual(len(OcLkLib.qcdt_entries(blob)), 3)
            self.assertEqual(OcLkLib.trees_of(blob), trees)            # (the shared one once)

    def test_damaged(self):
        blob = table(3, tree('one'))
        for bad in (blob[:40], blob[:PAGE], b'QCDT' + struct.pack('<2I', 9, 1) + blob[12:],
                    b'QCDT' + struct.pack('<2I', 3, 1 << 30) + blob[12:]):
            with self.assertRaises(OcLkLib.LkError):
                OcLkLib.qcdt_entries(bad)
        self.assertEqual(OcLkLib.trees_of(b'nothing'), [])


class StockImage(unittest.TestCase):
    def test_table_size_is_not_a_version(self):
        dt = table(3, tree('one'))
        image = stock_image(dt)
        self.assertEqual(struct.unpack_from('<I', image, 40)[0], len(dt))
        self.assertEqual(bootimg.header_version(image), 0)
        self.assertEqual(bootimg.stock_page(image), PAGE)
        self.assertEqual(bootimg.stock_dtbs(image), dt)
        self.assertEqual(OcLkLib.addresses_of(image), STOCK)
        self.assertIn('a QCDT table of 2 boards', '\n'.join(OpenCoreBoot.describe(image)))

    def test_later_headers_as_before(self):
        dtb = tree('one')
        for version in range(5):
            image = bootimg.android_image(b'kernel', version, dtb if version == 2 else b'')
            self.assertEqual(bootimg.header_version(image), version)
            self.assertEqual(OcLkLib.dt_size_of(image), 0)
        self.assertEqual(OcLkLib.addresses_of(bootimg.android_image(b'kernel', 3)), OcLkLib.Addresses())


class Image(unittest.TestCase):
    def parts(self, image: bytes) -> tuple[bytes, bytes, bytes]:
        """As LK takes an image apart: the kernel, what follows its gzip stream, the RAM disk."""
        kernel_size, _, ramdisk_size = struct.unpack_from('<3I', image, 8)
        page = struct.unpack_from('<I', image, 36)[0]
        kernel = OcLkLib.mtk_unwrap(image[page:page + kernel_size])
        at = page - -kernel_size // page * page
        inflate = zlib.decompressobj(31)
        out = inflate.decompress(kernel)
        return out, inflate.unused_data, OcLkLib.mtk_unwrap(image[at:at + ramdisk_size])

    def test_qcdt(self):
        dt = table(3, tree('one'), tree('two'))
        image = OcDuetLib.lk_image(stand_in(), PAYLOAD, dt, SCREEN, page=PAGE, addresses=STOCK)
        kernel, rest, ramdisk = self.parts(image)
        config = OcDuetLib.CONFIG.unpack_from(kernel, OcDuetLib.CONFIG_AT)
        self.assertEqual(kernel[56:60], b'ARMd')
        self.assertEqual((config[2], config[11]), (0, OcDuetLib.IN_RAMDISK))
        self.assertEqual(struct.unpack_from('<Q', kernel, 16)[0], len(stand_in()))
        self.assertEqual(rest, b'')
        self.assertEqual(ramdisk[:len(PAYLOAD)], PAYLOAD)
        self.assertEqual(bootimg.stock_dtbs(image), dt)
        self.assertEqual(OcLkLib.addresses_of(image), STOCK)
        said = '\n'.join(OpenCoreBoot.describe(image))
        self.assertIn('payload in the RAM disk', said)
        self.assertIn('loader.efi', said)

    def test_appended_trees(self):
        trees = tree('one') + tree('two')
        image = OcDuetLib.lk_image(stand_in(), PAYLOAD, trees, None)
        self.assertEqual(self.parts(image)[1], trees)
        self.assertEqual(bootimg.stock_dtbs(image), trees)
        self.assertEqual(struct.unpack_from('<I', image, 40)[0], 0)

    def test_mediatek(self):
        at = OcLkLib.Addresses(0x40080000, 0x45000000, 0x44000000)
        image = OcDuetLib.lk_image(stand_in(), PAYLOAD, tree('one'), None, addresses=at, mediatek_header=True)
        self.assertEqual(image[2048:2052], OcLkLib.MTK_MAGIC)
        self.assertEqual(self.parts(image)[2][:len(PAYLOAD)], PAYLOAD)
        self.assertIn('MediaTek\'s header', '\n'.join(OpenCoreBoot.describe(image)))

    def test_refused(self):
        dt, dtb = table(3, tree('one')), tree('one')
        for trees, version, at in ((dt, 1, STOCK), (b'', 0, STOCK), (dtb, 3, STOCK), (dt[:PAGE], 0, STOCK),
                                   (dtb, 0, OcLkLib.Addresses(0x80000, 0x100000, 0)),          # RAM disk in OpenDuet
                                   (dtb, 0, OcLkLib.Addresses(0x80000, 0x2000000, 0x100000)),  # the tree in OpenDuet
                                   (dtb, 0, OcLkLib.Addresses(0x80000, 0x2000000, 0x1F00000))):  # the RAM disk in the tree
            with self.assertRaises(OcDuetLib.DuetError):
                OcDuetLib.lk_image(stand_in(), PAYLOAD, trees, None, version, addresses=at)


class Phone(unittest.TestCase):
    """A Snapdragon 810 with LK, after the OnePlus 2 (device/oneplus/oneplus2/README.md)."""

    def dump(self, folder: Path, dt: bytes) -> dict:
        (folder / 'dtb').mkdir()
        (folder / 'boot').mkdir()
        (folder / 'proc').mkdir()
        live = tree('OnePlus2', (0, 0, 0, 0x06300000, 0, 0x10200000, 0, 0xE7E00000),
                    hole={'compatible': b'qcom,msm-mem-hole\0', 'qcom,memblock-remove': cells(0x06300000, 0x09F00000)},
                    gic={'compatible': b'qcom,msm-qgic2\0', 'reg': cells(0, 0xF9000000, 0, 0x1000)})
        (folder / 'props.json').write_text(json.dumps({'ro.product.device': 'OnePlus2', 'ro.board.platform': 'msm8994',
                                                       'ro.hardware': 'qcom'}))
        (folder / 'partitions.json').write_text('{"aboot": {}, "boot": {}}')
        (folder / 'proc/cpuinfo').write_text('Features\t: fp asimd evtstrm aes pmull sha1 sha2 crc32\n')
        (folder / 'dtb/android.dtb').write_bytes(live)
        (folder / 'dtb/stock.dtb').write_bytes(dt)
        (folder / 'boot/header.bin').write_bytes(stock_image(dt)[:4096])
        return OcProfileLib.profile(folder)

    def test_profile_and_config(self):
        dt = table(3, tree('one'))
        with tempfile.TemporaryDirectory() as folder:
            p = self.dump(Path(folder), dt)
        self.assertEqual((p['soc'], p['boot']['bootloader'], p['boot']['header_version']), ('msm8994', 'LK', 0))
        self.assertTrue(p['payload_free'])
        missing = [what for state, what, _ in OcProfileLib.checklist(p) if state == 'MISSING']
        self.assertTrue(any('ARMv8.2' in what for what in missing), missing)
        self.assertTrue(any('GICv3' in what for what in missing), missing)
        config = OpenCoreBuild.make_config(p, ['-v'], 'the stock boot image', [])
        fastboot = config['Booter']['Fastboot']
        self.assertEqual((fastboot['Bootloader'], fastboot['HeaderVersion']), ('LK', 0))
        self.assertEqual(fastboot['Addresses'], {'Kernel': 0x8000, 'RamDisk': 0x2000000, 'Tags': 0x1E00000})
        self.assertTrue(C.is_lk(config))
        self.assertEqual([e for e in C.check_config(config)[0] if 'Fastboot' in e], [])
        fastboot['HeaderVersion'] = 3
        self.assertTrue(any('LK takes 0 to 2' in e for e in C.check_config(config)[0]))

    def test_old_reservations(self):
        dtb = tree('one', hole={'qcom,memblock-remove': cells(0xF1000000, 0x100000)})
        self.assertIn('hole', C.payload_clash(table(2, dtb), C.PAYLOAD_BASE))
        root = fdt.parse_dtb(tree('small', (0, 0x80000000, 0, 0x40000000)))
        self.assertIn('no RAM there', OcProfileLib.payload_room(root, OcProfileLib.regs_by_path(root)))

    def test_which_bootloader(self):
        for given, wanted in ((('qualcomm', 'msm8996', ['abl_a', 'abl_b']), 'ABL'), (('qualcomm', 'sm8550', []), 'ABL'),
                              (('qualcomm', 'msm8998', []), 'ABL'), (('qualcomm', 'msm8953', []), 'LK'),
                              (('qualcomm', None, ['aboot_a']), 'LK'), (('mediatek', 'mt6785', []), 'LK'),
                              (('samsung', 's5e9840', []), 'ABL'), (('qualcomm', 'sm6115', [], 4096), 'LK')):
            self.assertEqual(OcLkLib.bootloader_of(*given)[0], wanted, given)


if __name__ == '__main__':
    unittest.main()
