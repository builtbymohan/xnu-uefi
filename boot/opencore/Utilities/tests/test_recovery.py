"""What the ZIP for a custom recovery does on the phone (Library/OcRecoveryLib.py, opencore recovery, opencore uefi).
No phone, no shell and no compiler: the phone's answers are played, OpenDuet and the loader are stand-ins.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import gzip
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]

import test_lk as lk  # noqa: E402
from Library import OcBootImageLib as bootimg  # noqa: E402
from Library import OcConfigurationLib as C  # noqa: E402
from Library import OcDuetLib, OcRecoveryLib  # noqa: E402
from Library.OcDumpLib import Dump  # noqa: E402
from Platform.OpenCore import OpenCore, OpenCoreBoot, OpenCoreBuild  # noqa: E402
from Platform.OpenCore.OpenCoreUi import Stop  # noqa: E402


class Played(OcRecoveryLib.RecoveryDevice):
    """A phone in its recovery that answers ANSWERS: {a part of the command: what it says}."""

    def __init__(self, answers: dict[str, str]):
        super().__init__('sh')
        self.answers = answers

    def su(self, command: str, timeout: int = 30) -> str:
        return next((said for part, said in self.answers.items() if part in command), '')

    shell = su


class Recovery(unittest.TestCase):
    def test_properties_are_androids(self):
        props = Played({'getprop': '[ro.product.device]: [twrp_common]\n[ro.build.version.release]: [99]\n',
                        'cat /vendor/build.prop': '# the maker\'s\nro.product.vendor.device=sweet\nro.board.platform=sm6150\n'
                                                  'persist.sys.x=1\n',
                        'cat /system_root/system/build.prop': 'ro.build.version.release=13\n',
                        '/proc/cmdline': 'androidboot.slot=b androidboot.uid=0x1234 androidboot.hardware=qcom quiet\n'}).props()
        self.assertEqual((props['ro.product.vendor.device'], props['ro.board.platform']), ('sweet', 'sm6150'))
        self.assertEqual(props['ro.build.version.release'], '13')
        self.assertEqual((props['ro.boot.slot_suffix'], props['ro.boot.hardware']), ('_b', 'qcom'))
        self.assertNotIn('persist.sys.x', props)
        self.assertNotIn('ro.boot.uid', props)                # (private: OcDumpLib.PRIVATE_WORDS)

    def test_screen_without_wm(self):
        with tempfile.TemporaryDirectory() as folder:
            for said, wanted in (('U:1080x2400p-60\n', '1080'), ('1440x3200x120x1cmd\n', '1440'), ('', '{}')):
                Dump(Played({'/sys/class': said}), Path(folder), lambda text: None).display()
                self.assertIn(wanted, (Path(folder) / 'display.json').read_text())

    def test_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            card, sdcard = Path(folder) / 'card', Path(folder) / 'sdcard'
            card.mkdir()
            sdcard.mkdir()
            places = (str(sdcard),)
            found = OcRecoveryLib.storage(card / 'opencore.zip', places, lambda place: True)
            self.assertEqual(found, card / OcRecoveryLib.FOLDER)
            # (an empty /sdcard in RAM is there in every recovery: what is put on it is gone after a restart)
            self.assertIsNone(OcRecoveryLib.storage(None, places, lambda place: False))
            self.assertEqual(OcRecoveryLib.storage(Path('/nowhere/package.zip'), places, Path.is_dir),
                             sdcard / OcRecoveryLib.FOLDER)
            self.assertEqual([p.name for p in found.iterdir()], [])


class UefiAlone(unittest.TestCase):
    """opencore uefi: the image without a kernel, of a Snapdragon 810 with LK."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        dump = self.out / 'dump'
        dump.mkdir()
        trees = lk.table(3, lk.tree('one'))
        self.profile = lk.Phone().dump(dump, trees)
        self.efi = self.out / 'EFI'
        C.save(self.efi, OpenCoreBuild.make_config(self.profile, ['-v'], 'the stock boot image', []))
        for path, data in ((C.LOADER, b'MZ' + bytes(510)), (C.DUET, lk.stand_in()), (C.BOOT_DTB, trees)):
            (self.efi / path).parent.mkdir(parents=True, exist_ok=True)
            (self.efi / path).write_bytes(data)
        self.kit = self.out / 'kit'
        (self.kit / 'prebuilt/loaders').mkdir(parents=True)
        for base in (0x70000000, 0xB0000000):
            (self.kit / f'prebuilt/loaders/{base:x}.efi').write_bytes(b'MZ' + base.to_bytes(8, 'little') + bytes(502))

    def image(self, free) -> tuple[int, list[tuple[str, bytes]]]:
        stale, OcDuetLib.stale = OcDuetLib.stale, lambda driver: False
        try:
            image = OpenCoreBoot.pack_uefi(self.efi, self.out / 'uefi.img', self.kit, free).read_bytes()
        finally:
            OcDuetLib.stale = stale
        head = bootimg.header_of(image)
        at = head['page'] - (-head['kernel_size'] // head['page']) * head['page']
        kernel = gzip.decompress(image[head['page']:head['page'] + head['kernel_size']])
        base = OcDuetLib.CONFIG.unpack_from(kernel, OcDuetLib.CONFIG_AT)[3]
        return base, bootimg.payload_entries(image[at:at + head['ramdisk_size']])

    def test_no_kernel_needed(self):
        self.assertTrue(any('Kernel > Path' in e for e in C.validate(self.efi)[0]))
        self.assertEqual(C.validate(self.efi, uefi_at=C.PAYLOAD_BASE)[0], [])
        base, entries = self.image(lambda base: True)
        self.assertEqual((base, [name for name, _ in entries]), (C.PAYLOAD_BASE, ['loader.efi', 'usb']))

    def test_loader_goes_with_its_address(self):
        base, entries = self.image(lambda base: base == 0x70000000)
        self.assertEqual(base, 0x70000000)
        self.assertEqual(int.from_bytes(dict(entries)['loader.efi'][2:10], 'little'), 0x70000000)
        with self.assertRaises(Stop) as stopped:
            self.image(lambda base: False)
        self.assertIn('0xb0000000', str(stopped.exception))

    def test_a_kernel_the_phone_cannot_run(self):
        self.assertEqual(OpenCore.no_kernel(self.profile, self.efi), ['this kit has no kernel in it'])
        kernel = self.efi / C.KERNEL
        kernel.parent.mkdir(parents=True, exist_ok=True)
        kernel.write_bytes(bytes.fromhex('cffaedfe') + bytes(64))
        why = ' '.join(OpenCore.no_kernel(self.profile, self.efi))
        self.assertIn('ARMv8.2', why)
        self.assertIn('GICv3', why)


if __name__ == '__main__':
    unittest.main()
