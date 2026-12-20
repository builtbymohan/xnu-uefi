"""What OpenDuet reads in the bootloader's device tree (Platform/OpenDuet/Swift/Board.swift), and what OpenCore reads of the
same in a dump. The Swift is run where there is a swiftc that makes programs for this computer (a Mac's); that Board.S was
made from it is checked everywhere.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import json
import platform
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2]))

from Library import OcBootImageLib as bootimg  # noqa: E402
from Library import OcDeviceTreeLib as fdt  # noqa: E402
from Library import OcConfigurationLib as C  # noqa: E402
from Library import OcDuetLib, OcLkLib, OcProfileLib  # noqa: E402
from Platform.OpenCore import OpenCoreBoot, OpenCoreBuild  # noqa: E402

TOOL = HERE.parents[4] / 'tools/mk-duetboard.py'
KEYS = ('screen', 'width', 'height', 'stride', 'size', 'watchdog', 'pshold', 'uart8250', 'pl011')


def cells(*values: int) -> bytes:
    return struct.pack(f'>{len(values)}I', *values)


def node(name: str, props: dict[str, bytes], *children: fdt.Node) -> fdt.Node:
    out = fdt.Node(name)
    out.props, out.children = dict(props), list(children)
    return out


TWO = {'#address-cells': cells(2), '#size-cells': cells(2)}


def videolfb(base: int, size: int) -> bytes:
    return struct.pack('<Q3I', base, 1, 6000, size) + b'nt36672_fhdp\0'


def mediatek(**chosen: bytes) -> fdt.Node:
    """As an MT6785's tree is: a bus with its own cells, the watchdog on it."""
    return node('', {**TWO, 'compatible': b'mediatek,MT6785\0'},
                node('chosen', {'bootargs': b'console=tty0 root=/dev/ram\0', **chosen}),
                node('memory', {'device_type': b'memory\0', 'reg': cells(0, 0x40000000, 1, 0x3E605000)}),
                node('toprgu@10007000', {'compatible': b'mediatek,mt6785-toprgu\0mediatek,toprgu\0',
                                         'reg': cells(0, 0x10007000, 0, 0x1000)}))


class Dumped(unittest.TestCase):
    def test_screen(self):
        for chosen in ({'atag,videolfb': videolfb(0x7DC80000, 0x1800000)},
                       {'atag,videolfb-fb_base_h': cells(0), 'atag,videolfb-fb_base_l': cells(0x7DC80000),
                        'atag,videolfb-vramSize': cells(0x1800000)}):
            self.assertEqual(OcProfileLib.mediatek_screen(mediatek(**chosen)), (0x7DC80000, 0x1800000))
        self.assertIsNone(OcProfileLib.mediatek_screen(mediatek()))
        self.assertIsNone(OcProfileLib.mediatek_screen(mediatek(**{'atag,videolfb': b'\1\2'})))

    def test_line(self):
        self.assertEqual([OcLkLib.mtk_line(w) for w in (720, 1080, 1088)], [736, 1088, 1088])


class Newer(unittest.TestCase):
    """A MediaTek of Android 11 or newer: header 3 or 4, LK putting vendor_boot's RAM disk before the image's."""

    def dump(self, folder: Path, version: int) -> dict:
        for name in ('dtb', 'boot'):
            (folder / name).mkdir()
        root = mediatek(**{'atag,videolfb': videolfb(0x7DC80000, 0x1800000)})
        (folder / 'dtb/android.dtb').write_bytes(fdt.to_dtb(root))
        (folder / 'boot/header.bin').write_bytes(bootimg.android_image(b'kernel', version)[:4096])
        (folder / 'display.json').write_text('{"width": 1080, "height": 2340}')
        (folder / 'partitions.json').write_text('{"lk_a": {}, "boot_a": {}}')
        (folder / 'props.json').write_text(json.dumps({'ro.product.device': 'camellia', 'ro.board.platform': 'mt6833',
                                                       'ro.hardware': 'mt6833'}))
        return OcProfileLib.profile(folder)

    def test_config(self):
        for version in (3, 4):
            with tempfile.TemporaryDirectory() as work:
                p = self.dump(Path(work), version)
            self.assertEqual((p['vendor'], p['boot']['bootloader']), ('mediatek', OcLkLib.LK))
            self.assertEqual(OpenCoreBuild.header_version(p), version)
            config = OpenCoreBuild.make_config(p, [], 'stock', [])
            self.assertEqual(OpenCoreBoot.screen_of(config), (0x7DC80000, 1080, 2340, 1088))

    def test_others_as_before(self):
        self.assertEqual(OpenCoreBuild.header_version({'vendor': 'qualcomm', 'boot': {'header_version': 4}}), 1)

    def test_in_the_recoverys_place(self):
        """The payload: the RAM disk up to header 2, behind OpenDuet from 3 on."""
        head = bytearray(0x1000)
        head[56:60] = b'ARMd'
        head[OcDuetLib.CONFIG_AT:OcDuetLib.CONFIG_AT + 4] = b'ODCF'
        payload = bootimg.payload([('loader.efi', b'MZ' + bytes(100))])
        for version in (2, 3, 4):
            stock = bootimg.android_image(bytes(head), version, fdt.to_dtb(mediatek()) if version == 2 else b'', ramdisk=b'theirs')
            image = OcDuetLib.in_place_of(stock, bytes(head), payload, (0x7DC80000, 1080, 2340, 1088), lk=True)
            parts = bootimg.parts_of(image)
            kernel = bootimg.unpack_kernel(parts.kernel)[1]
            flags = OcDuetLib.CONFIG.unpack_from(kernel, OcDuetLib.CONFIG_AT)[11]
            self.assertEqual(parts.ramdisk.startswith(payload), version == 2)
            self.assertEqual(payload in kernel, version != 2)
            self.assertEqual(flags, OcDuetLib.IN_RAMDISK if version == 2 else 0)


class Made(unittest.TestCase):
    def test_board_is_of_these_sources(self):
        if not TOOL.is_file():
            self.skipTest('no tools/ here (a kit)')
        done = subprocess.run([sys.executable, str(TOOL), '--check'], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_same_list(self):
        """OpenDuet.c and Board.swift name the places of the answer in one order."""
        c, swift = ((OcDuetLib.SOURCE / name).read_text() for name in ('OpenDuet.c', 'Swift/Board.swift'))
        of_c = c.split('BOARD_SCREEN,', 1)[1].split('}', 1)[0]
        self.assertEqual(len([w for w in of_c.replace('\n', ' ').split(',') if w.strip()]), len(KEYS))
        self.assertIn(f'static var count: Int {{ {len(KEYS)} }}', swift)
        self.assertIn('#define BOARD_LEVELS    (16 * 8)', c)
        self.assertIn('static var depth: Int { 16 }', swift)
        self.assertIn('static var columns: Int { 8 }', swift)


@unittest.skipUnless(platform.system() == 'Darwin' and shutil.which('swiftc') and TOOL.is_file(), 'needs a Mac\'s swiftc')
class Read(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.program = Path(cls.work.name) / 'board'
        done = subprocess.run([sys.executable, str(TOOL), '--native', str(cls.program)], capture_output=True, text=True)
        if done.returncode:
            raise AssertionError(done.stderr)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def run_on(self, blob: bytes) -> subprocess.CompletedProcess:
        path = Path(self.work.name) / 'tree'
        path.write_bytes(blob)
        return subprocess.run([str(self.program), str(path)], capture_output=True, text=True)

    def read(self, root: fdt.Node) -> dict[str, int]:
        """What it found, the zeros left out."""
        done = self.run_on(fdt.to_dtb(root))
        self.assertEqual(done.returncode, 0, done.stderr)
        values = [int(word, 16) for word in done.stdout.split()]
        self.assertEqual(len(values), len(KEYS))
        return {key: value for key, value in zip(KEYS, values) if value}

    def test_mediatek(self):
        found = {'screen': 0x7DC80000, 'size': 0x1800000, 'watchdog': 0x10007000}
        self.assertEqual(self.read(mediatek(**{'atag,videolfb': videolfb(0x7DC80000, 0x1800000)})), found)
        self.assertEqual(self.read(mediatek(**{
            'atag,videolfb-fb_base_h': cells(0), 'atag,videolfb-fb_base_l': cells(0x7DC80000),
            'atag,videolfb-islcmfound': cells(1), 'atag,videolfb-vramSize': cells(0x1800000)})), found)
        high = mediatek(**{'atag,videolfb-fb_base_h': cells(1), 'atag,videolfb-fb_base_l': cells(0x3E605000)})
        self.assertEqual(self.read(high)['screen'], 0x13E605000)

    def test_mediatek_of_linux(self):
        root = node('', TWO, node('soc', {**TWO, 'ranges': b''},
                                  node('watchdog@10007000', {'compatible': b'mediatek,mt8183-wdt\0',
                                                             'reg': cells(0, 0x10007000, 0, 0x100)})))
        self.assertEqual(self.read(root), {'watchdog': 0x10007000})

    def test_not_a_watchdog(self):
        """Others' watchdogs, one switched off, one with no registers, and names that only look alike."""
        for props in ({'compatible': b'qcom,kpss-wdt\0', 'reg': cells(0, 0x17410000, 0, 0x1000)},
                      {'compatible': b'mediatek,toprgu\0', 'reg': cells(0, 0x10007000, 0, 0x1000), 'status': b'disabled\0'},
                      {'compatible': b'mediatek,toprgu\0'}, {'compatible': b'toprgu\0', 'reg': cells(0, 0x10007000, 0, 0x1000)},
                      {'compatible': b'mediatek,toprgux\0', 'reg': cells(0, 0x10007000, 0, 0x1000)},
                      {'compatible': b'wdt\0', 'reg': cells(0, 0x10007000, 0, 0x1000)}):
            self.assertEqual(self.read(node('', TWO, node('a@1', props))), {}, props)

    def test_bus(self):
        """An address behind buses that count their own way, as Linux's of_translate_address has it; and a bus switched off."""
        hold = node('restart@c264000', {'compatible': b'qcom,pshold\0', 'reg': cells(0x264000, 4)})
        inner = {'#address-cells': cells(1), '#size-cells': cells(1), 'ranges': cells(0, 0x2000000, 0x1000000)}
        outer = {'#address-cells': cells(1), '#size-cells': cells(1),
                 'ranges': cells(0x1000000, 0, 0x9000000, 0x400000, 0x2000000, 0, 0xC000000, 0x1000000)}
        self.assertEqual(self.read(node('', TWO, node('soc', outer, node('bus', inner, hold)))), {'pshold': 0xC264000})
        self.assertEqual(self.read(node('', TWO, node('soc', {**outer, 'status': b'disabled\0'}, node('bus', inner, hold)))), {})

    def simple(self, **more: bytes) -> fdt.Node:
        screen = {'compatible': b'simple-framebuffer\0', 'reg': cells(0, 0x9C000000, 0, 0x1000000), 'width': cells(1080),
                  'height': cells(2400), 'stride': cells(1088 * 4), 'format': b'a8r8g8b8\0', **more}
        return node('', TWO, node('chosen', {**TWO, 'ranges': b''}, node('framebuffer@9c000000', screen)))

    def test_simple_framebuffer(self):
        whole = {'screen': 0x9C000000, 'width': 1080, 'height': 2400, 'stride': 1088, 'size': 0x1000000}
        self.assertEqual(self.read(self.simple()), whole)
        self.assertEqual(self.read(self.simple(format=b'x8r8g8b8\0')), whole)
        for bad in ({'format': b'r5g6b5\0'}, {'stride': cells(1080 * 2)}, {'width': cells(0)}, {'status': b'disabled\0'},
                    {'compatible': b'x\0'}):
            self.assertEqual(self.read(self.simple(**bad)), {}, bad)

    def test_serial(self):
        def args(text: str) -> dict[str, int]:
            return self.read(node('', TWO, node('chosen', {'bootargs': text.encode() + b'\0'})))
        self.assertEqual(args('quiet earlycon=uart8250,mmio32,0x11002000 x=1'), {'uart8250': 0x11002000})
        self.assertEqual(args('earlycon=pl011,0x9000000'), {'pl011': 0x9000000})
        self.assertEqual(args('earlycon=pl011,mmio32,0x9000000'), {'pl011': 0x9000000})
        self.assertEqual(args('console=ttyS0,921600n1 xearlycon=pl011,0x9000000 earlycon=msm_geni_serial,0x880000'), {})

    def test_damaged(self):
        """Cut short anywhere, or with bytes changed: it ends, with no fault."""
        whole = fdt.to_dtb(mediatek(**{'atag,videolfb': videolfb(0x7DC80000, 0x1800000)}))
        picked = random.Random(1)
        blobs = [whole[:n] for n in range(0, len(whole), 37)]
        for _ in range(60):
            blob = bytearray(whole)
            for _ in range(picked.randint(1, 6)):
                blob[picked.randrange(len(blob))] = picked.choice((0, 1, 2, 3, 0x7F, 0xFF))
            blobs.append(bytes(blob))
        for blob in blobs:
            self.assertEqual(self.run_on(blob).returncode, 0, blob[:64].hex())


class StorageData(unittest.TestCase):
    def test_storage_must_reach_the_board_data(self):
        """Chenfeng dual 2026-12-20: board entry present, storage wired in the EFI board file, loader
        still served no write -- validate checked the source text, not the generated data it reads."""
        text = ('storage { type-guid = "0fc63daf-8483-4772-8e79-3d69d8477de4"; '
                'unique-guid = "295eaee0-eba8-4d62-97a8-71a48389891d"; '
                'first-lba = <76199680>; last-lba = <128628479>; write-first = <2042368>; };')
        storage = C.storage_of(text)
        self.assertIsNotNone(storage)
        data = (b'loader.own.type af3dc60f838472478e793d69d8477de4\n'
                b'loader.own.unique e0ae5e29a8eb624d97a871a48389891d\n'
                b'loader.own.first_lba 76199680\nloader.own.last_lba 128628479\n'
                b'loader.own.write_first 2042368\nstorage.first_lba 76199680\n'
                b'storage.blocks 52428800\nstorage.write_first 2042368\n')
        self.assertTrue(C.storage_in_data(data, storage))
        dropped = b'\n'.join(line for line in data.splitlines() if b'own' not in line)
        self.assertFalse(C.storage_in_data(dropped, storage))
        wrong = data.replace(b'128628479', b'128628478')
        self.assertFalse(C.storage_in_data(wrong, storage))


class Bootcpu(unittest.TestCase):
    def test_kernel_gets_the_last_core(self):
        """Chenfeng dual 2026-12-20: payload cpus=8, no bootcpu -- kernel on the loader's core,
        adb/block service/log gone, panic; RAM boot with bootcpu=7 worked."""
        self.assertEqual(C.with_bootcpu(['cpus=8', 'ufs=2']), ['cpus=8', 'ufs=2', 'bootcpu=7'])
        self.assertEqual(C.with_bootcpu(['cpus=8', 'bootcpu=3']), ['cpus=8', 'bootcpu=3'])
        self.assertEqual(C.with_bootcpu(['cpus=1']), ['cpus=1'])
        self.assertEqual(C.with_bootcpu(['ufs=2']), ['ufs=2'])


if __name__ == '__main__':
    unittest.main()
