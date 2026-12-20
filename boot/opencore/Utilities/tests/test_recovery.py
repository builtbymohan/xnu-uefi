"""What the ZIP for a custom recovery does on the phone (Library/OcRecoveryLib.py, opencore recovery, opencore uefi).
No phone, no shell and no compiler: the phone's answers are played, OpenDuet and the loader are stand-ins.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import gzip
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]

import test_lk as lk  # noqa: E402
from Library import OcBootImageLib as bootimg  # noqa: E402
from Library import OcConfigurationLib as C  # noqa: E402
from Library import OcAvbLib, OcDualLib, OcDuetLib, OcInstallLib, OcLkLib, OcProfileLib, OcRecoveryLib  # noqa: E402
from Library.OcAdbLib import DeviceError  # noqa: E402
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

    def test_a_name_many_phones_have_is_not_the_codename(self):
        """Issue 1: a Xiaomi 13 came out as "mivendor", what Xiaomi's vendor partition says on many phones."""
        name = OcProfileLib.codename
        self.assertEqual(name({'ro.product.vendor.device': 'mivendor', 'ro.product.device': 'fuxi'}), 'fuxi')
        self.assertEqual(name({'ro.product.vendor.device': 'mivendor', 'ro.product.odm.device': 'fuxi',
                               'ro.product.device': 'twrp_common'}), 'fuxi')
        self.assertEqual(name({'ro.product.vendor.device': 'mivendor', 'ro.product.device': 'missi',
                               'ro.boot.hwname': 'fuxi'}), 'fuxi')
        for own in ('redwood', 'missouri', 'miatoll', 'generic1', 'OnePlus2'):
            self.assertEqual(name({'ro.product.vendor.device': own, 'ro.product.device': 'x'}), own.lower())
        self.assertEqual(name({'ro.product.vendor.device': 'mivendor'}), 'mivendor')    # (nothing better is known)
        self.assertEqual(name({}), '')
        phone = Played({'getprop': '[ro.product.device]: [fuxi]\n', 'cat /vendor/build.prop': 'ro.product.vendor.device=mivendor\n'})
        self.assertEqual(OcInstallLib.phone_names(phone), {'fuxi'})                     # (no other Xiaomi's image passes)

    def test_the_linkers_warnings_are_not_answers(self):
        """A recovery in which linkerconfig did not run: its linker warns before every program's own words."""
        warned = ('echo "linker: Warning: failed to find generated linker configuration from \\"/linkerconfig/ld.config.txt\\"" >&2; '
                  'echo "WARNING: linker: Warning: the same" >&2; ')
        device = OcRecoveryLib.RecoveryDevice('sh')
        self.assertEqual(device.su(warned + 'echo _a'), '_a\n')
        self.assertEqual(device.su(warned + 'printf _a'), '_a')
        self.assertEqual(OcInstallLib.digest(device, warned + 'printf "%064d  -" 7'), f'{7:064d}')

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

    def test_a_board_that_cannot_be_made_stops_the_compose(self):
        # chenfeng 2026-12-20: board.dts named wifi.radio_addresses, this tree's board.h lacked the
        # member, and compose shipped a payload with no board entry behind a note -- storage { } gone
        # with it, the loader asked for a restart. Even with the board named in loader and kernel
        # (a built-in table), ImportBoard failing is an error, not a warning.
        kernel = self.efi / C.KERNEL
        kernel.parent.mkdir(parents=True, exist_ok=True)
        name = C.load(self.efi)['PlatformInfo']['Phone']['Codename']
        kernel.write_bytes(bytes.fromhex('cffaedfe') + b'\0' + name.encode() + b'\0' + bytes(64))
        (self.efi / C.LOADER).write_bytes(b'MZ' + b'\0' + name.encode() + b'\0' + bytes(510))
        with mock.patch.object(C, 'board_data', lambda _efi, _config: (None, 'struct darwin_board has no member wifi.radio_addresses')):
            errors, warnings = C.validate(self.efi)
        self.assertTrue(any('ImportBoard' in e and 'radio_addresses' in e for e in errors), errors)
        self.assertFalse(any('ImportBoard' in w for w in warnings), warnings)

    def test_loader_goes_with_its_address(self):
        base, entries = self.image(lambda base: base == 0x70000000)
        self.assertEqual(base, 0x70000000)
        self.assertEqual(int.from_bytes(dict(entries)['loader.efi'][2:10], 'little'), 0x70000000)
        with self.assertRaises(Stop) as stopped:
            self.image(lambda base: False)
        self.assertIn('0xb0000000', str(stopped.exception))

    def test_pack_falls_back_to_a_prebuilt_loader(self):
        """install/pack, not only uefi: PayloadBase in a reserved region (chenfeng trust_ui_vm_region at
        0xf0000000) takes the kit's loader for a free address, payload and image base with it."""
        kernel = self.efi / C.KERNEL
        kernel.parent.mkdir(parents=True, exist_ok=True)
        kernel.write_bytes(bytes.fromhex('cffaedfe') + bytes(64))
        config = C.load(self.efi)
        config['Kernel']['ImportBoard'] = False
        C.save(self.efi, config)
        board = self.efi / config['DeviceTree']['Board']
        board.parent.mkdir(parents=True, exist_ok=True)
        board.write_text('/ { };\n')
        trees = lk.tree('one', **{'reserved-memory': {}})
        # (a carve-out over the config's PayloadBase, as the phone's tree says it)
        import Library.OcDeviceTreeLib as fdt
        root = fdt.parse_dtb(trees)
        reserved = root.child('reserved-memory', create=True)
        reserved.props = {'#address-cells': lk.cells(2), '#size-cells': lk.cells(2)}
        child = reserved.child('trust@f0000000', create=True)
        child.props = {'reg': lk.cells(0, C.PAYLOAD_BASE, 0, 0x4400000), 'label': b'trust_ui_vm_region\0'}
        (self.efi / C.BOOT_DTB).write_bytes(fdt.to_dtb(root))
        self.assertTrue(any('reserved region trust_ui_vm_region' in e for e in C.validate(self.efi)[0]))
        stale, OcDuetLib.stale = OcDuetLib.stale, lambda driver: False
        try:
            image = OpenCoreBoot.pack(self.efi, self.out / 'install.img', darwin=self.kit).read_bytes()
        finally:
            OcDuetLib.stale = stale
        head = bootimg.header_of(image)
        self.assertEqual(OpenCoreBoot.chosen_loader(self.efi, self.kit)[0], 0xB0000000)
        at = head['page'] - (-head['kernel_size'] // head['page']) * head['page']
        entries = dict(bootimg.payload_entries(image[at:at + head['ramdisk_size']]))
        self.assertEqual(int.from_bytes(entries['loader.efi'][2:10], 'little'), 0xB0000000)

    def test_a_kernel_payload_carries_the_usb_driver(self):
        # chenfeng dual 2026-12-20: only uefi_alone put usb-driver in the payload, so a kernel
        # payload (dual/install) offered OpenDuet no port and adb was dead at picker and Darwin
        kernel = self.efi / C.KERNEL
        kernel.parent.mkdir(parents=True, exist_ok=True)
        kernel.write_bytes(bytes.fromhex('cffaedfe') + bytes(64))
        config = C.load(self.efi)
        config['Kernel']['ImportBoard'] = False
        config['UEFI']['Usb'] = {'Controller': 'DWC3', 'Base': 0xA600000,
                                 'Steps': ['write 0x10039004 0x1']}
        C.save(self.efi, config)
        board = self.efi / config['DeviceTree']['Board']
        board.parent.mkdir(parents=True, exist_ok=True)
        board.write_text('/ { };\n')
        entries = dict(bootimg.payload_entries(OpenCoreBoot.payload_of(self.efi)))
        self.assertIn('usb-driver', entries)
        self.assertTrue(entries['usb-driver'].startswith(b'ODUS'))

    def test_a_kernel_the_phone_cannot_run(self):
        self.assertEqual(OpenCore.no_kernel(self.profile, self.efi), ['this kit has no kernel in it'])
        kernel = self.efi / C.KERNEL
        kernel.parent.mkdir(parents=True, exist_ok=True)
        kernel.write_bytes(bytes.fromhex('cffaedfe') + bytes(64))
        why = ' '.join(OpenCore.no_kernel(self.profile, self.efi))
        self.assertIn('ARMv8.2', why)
        self.assertIn('GICv3', why)


TREES = lk.tree('a') + lk.tree('b')
PACKED = gzip.compress(bytes(56) + b'ARMd' + os.urandom(90000))


class InPlace(unittest.TestCase):
    """The phone's recovery image with OpenDuet for its kernel: the rest of it as it was."""

    def swap(self, stock: bytes, for_lk: bool = False) -> tuple[bootimg.Parts, bootimg.Parts, bytes]:
        image = OcDuetLib.in_place_of(stock, lk.stand_in(), lk.PAYLOAD, None, lk=for_lk)
        old, new = bootimg.parts_of(stock), bootimg.parts_of(image)
        self.assertEqual(new.rest, old.rest)
        self.assertEqual(bootimg.stock_dtbs(image), bootimg.stock_dtbs(stock))
        self.assertTrue(OcRecoveryLib.holds_uefi(image))
        self.assertFalse(OcRecoveryLib.holds_uefi(stock))
        return old, new, image

    def test_lk(self):
        _, new, image = self.swap(bootimg.android_image(PACKED, 0, b'', 0, 'x', 4096, bytes(9000), lk.table(3, lk.tree('a')),
                                                        lk.STOCK), True)
        self.assertEqual(new.ramdisk, lk.PAYLOAD.ljust(len(new.ramdisk), b'\0'))
        self.assertEqual(OcLkLib.addresses_of(image), lk.STOCK)

    def test_mediatek_keeps_its_names(self):
        stock = bootimg.android_image(OcLkLib.mtk_wrap(PACKED + TREES, 'KERNEL'), 0, b'', 0, 'bootopt=64S3,32N2,64N2', 2048,
                                      OcLkLib.mtk_wrap(bytes(9000), 'RECOVERY'))
        _, new, _ = self.swap(stock, True)
        self.assertEqual(new.ramdisk[8:16], b'RECOVERY')
        self.assertEqual(struct.unpack_from('<I', new.ramdisk, 4)[0], len(new.ramdisk) - OcLkLib.MTK_HEADER)

    def test_plain_kernel_and_recovery_dtbo(self):
        plain = bytes(56) + b'ARMd' + bytes(70000)
        stock = bytearray(bootimg.android_image(plain, 2, TREES, 0, 'x', 4096, bytes(5000)))
        dtbo, at = b'\xd7\xb7\xab\x1e' * 300, 4096 + 73728 + 8192
        struct.pack_into('<IQ', stock, 1632, len(dtbo), at)
        stock[at:at] = dtbo.ljust(4096, b'\0')
        _, new, image = self.swap(bytes(stock))
        self.assertEqual(new.kernel[56:60], b'ARMd')
        size, at = struct.unpack_from('<IQ', image, 1632)
        self.assertEqual(image[at:at + size], dtbo)

    def test_gki_recovery_takes_boots_kernel_packing(self):
        # chenfeng: recovery header 4, ramdisk only, no kernel; boot header 4 holds the GKI kernel.
        stock = bootimg.android_image(b'', 4, b'', 0, 'x', 4096, bytes(9000))
        boot = bootimg.android_image(PACKED, 4, b'', 0, 'y', 4096, bytes(5000))
        image = OcDuetLib.in_place_of(stock, lk.stand_in(), lk.PAYLOAD, None, boot=boot)
        head = bootimg.header_of(image)
        self.assertEqual(head['version'], 4)
        self.assertEqual(head['cmdline'], 'x')
        new = bootimg.parts_of(image)
        self.assertEqual(new.kernel[:2], b'\x1f\x8b')          # packed as boot's kernel is
        self.assertEqual(new.ramdisk, bootimg.RAMDISK)
        self.assertTrue(OcRecoveryLib.holds_uefi(image))

    def test_check_place_names_a_gki_recovery(self):
        # chenfeng 2026-12-20: the stock-format image still looped to fastboot. The check before the
        # write verifies header/kernel/AVB and names the ramdisk-only stock recovery it relies on ABL
        # starting a kernel placed in recovery.
        stock = OcAvbLib.hash_footer(bootimg.android_image(b'', 4, b'', 0x1234, 'x', 4096, bytes(9000)),
                                     100 << 20, {'com.android.build.boot.os_version': '14'}, [], 'recovery')
        boot = bootimg.android_image(PACKED, 4, b'', 0x1234, 'y', 4096, bytes(5000))
        image = OcAvbLib.sealed(OcDuetLib.in_place_of(stock, lk.stand_in(), lk.PAYLOAD, None, boot=boot),
                                stock, 'recovery')
        said = '\n'.join(OpenCoreBoot.check_place(image, stock, 'recovery'))
        self.assertIn('header v4', said)
        self.assertIn('AVB footer: hash descriptor for \'recovery\'', said)
        self.assertIn('no kernel of its own (GKI', said)
        changed = bytearray(image)
        changed[44] = ord('z')                       # the header command line
        with self.assertRaises(Stop):
            OpenCoreBoot.check_place(bytes(changed), stock, 'recovery')

    def test_refused(self):
        for kernel, said in ((b'', 'no kernel of its own'), (b'\x02\x21\x4c\x18' + bytes(5000), 'packed')):
            with self.assertRaises((OcDuetLib.DuetError, bootimg.ImageError)) as stopped:
                OcDuetLib.in_place_of(bootimg.android_image(kernel, 2, TREES), lk.stand_in(), lk.PAYLOAD, None)
            self.assertIn(said, str(stopped.exception))
        with self.assertRaises(bootimg.ImageError):
            bootimg.parts_of(bootimg.android_image(PACKED, 2, TREES)[:20000])

def cpio(*names: str) -> bytes:
    """A RAM disk with these files, gzip."""
    out = b''
    for name in (*names, 'TRAILER!!!'):
        data = name.encode() + b'\0'
        head = b'070701' + b''.join(b'%08X' % v for v in (1, 0o100755, 0, 0, 1, 0, 0, 0, 0, 0, 0, len(data), 0))
        out += (head + data).ljust((110 + len(data) + 3) // 4 * 4, b'\0')
    return gzip.compress(out)


def vendor_boot(*disks: bytes) -> bytes:
    """Header 4, with a table of RAM disks."""
    def padded(b: bytes) -> bytes:
        return b + b'\0' * (-len(b) % 4096)
    table, at = b'', 0
    for disk in disks:
        table += struct.pack('<2I100x', len(disk), at)
        at += len(disk)
    head = bytearray(2128)
    head[:8] = b'VNDRBOOT'
    struct.pack_into('<2I', head, 8, 4, 4096)
    struct.pack_into('<I', head, 24, at)
    struct.pack_into('<2I', head, 2096, 2128, 0)
    struct.pack_into('<4I', head, 2112, len(table), len(disks), 108, 0)
    return padded(bytes(head)) + padded(b''.join(disks)) + padded(table)


def android(flags: int = 0xa) -> bytes:
    """An arm64 kernel's header and something behind it."""
    return struct.pack('<2I3Q24x4s4x', 0, 0, 0x80000, 0x20000, flags, b'ARM\x64') + bytes(range(256)) * 40


TWRP = cpio('init', 'system/bin/recovery', 'twres/twrp.ttf')
STOCK = cpio('init', 'system/bin/recovery')
NORMAL = cpio('init', 'first_stage_ramdisk/fstab')
PICK = bytes(56) + b'ARM\x64' + bytes(4) + b'OPCK' + struct.pack('<I3Q', 1, 0, 0, 0) + b'pick' * 20


class WhereItLives(unittest.TestCase):
    """place_of: which partition this phone's recovery is started from, and what tells its starts apart."""

    def found(self, parts: dict[str, bytes], tree: str = 'androidboot.slot_suffix=_a', config: str = '', slot: str = '_a'):
        with tempfile.TemporaryDirectory() as folder:
            for name, data in parts.items():
                (Path(folder) / name).write_bytes(data)

            class Files(OcRecoveryLib.RecoveryDevice):
                def su(self, command: str, timeout: int = 30) -> str:
                    if 'by-name' in command:
                        return ''.join(f'{Path(folder) / name}\n' for name in parts)
                    return slot if 'getprop' in command else tree if 'bootargs' in command else \
                        config if 'bootconfig' in command else ''
            place = OcRecoveryLib.place_of(Files(), {'ro.boot.slot_suffix': slot} if slot else {}, lambda text: None)
            return place.target, Path(place.block).name, place.found

    def boot(self, disk: bytes, version: int = 3) -> bytes:
        return bootimg.android_image(android(), version, b'', 5, '', 4096, disk)

    def test_a_partition_of_its_own(self):
        self.assertEqual(self.found({'boot': self.boot(NORMAL), 'recovery': self.boot(TWRP)}, slot='')[:2],
                         ('recovery', 'recovery'))
        self.assertEqual(self.found({'boot_a': self.boot(NORMAL), 'recovery_a': self.boot(TWRP)})[:2],
                         ('recovery', 'recovery_a'))
        none = bootimg.android_image(b'', 4, b'', 0, '', 4096, TWRP)
        self.assertIn('boot\'s kernel', self.found({'boot_a': self.boot(NORMAL, 4), 'recovery_a': none})[2])

    def test_inside_boot(self):
        target, block, said = self.found({'boot_a': self.boot(TWRP), 'boot_b': self.boot(NORMAL), 'misc': b''})
        self.assertEqual((target, block), ('boot', 'boot_a'))
        self.assertIn('boot_a (TWRP)', said)
        self.assertIn('the command line', said)

    def test_inside_vendor_boot(self):
        target, block, said = self.found({'boot_a': self.boot(b'', 4), 'vendor_boot_a': vendor_boot(NORMAL, STOCK),
                                          'misc': b''}, 'quiet', 'androidboot.slot_suffix = "_a"\n')
        self.assertEqual((target, block), ('boot', 'boot_a'))
        self.assertIn('vendor_boot_a (a recovery)', said)
        self.assertIn('bootconfig', said)

    def test_not_known(self):
        for parts, tree, slot, word in (
                ({'boot': self.boot(TWRP), 'misc': b''}, 'androidboot.x=1', '', 'one slot'),
                ({'boot_a': self.boot(TWRP), 'misc': b''}, 'quiet', '_a', 'told apart'),
                ({'boot_a': self.boot(NORMAL), 'misc': b''}, 'androidboot.x=1', '_a', 'no recovery was found'),
                ({'boot_a': self.boot(TWRP)}, 'androidboot.x=1', '_a', 'misc'),
                ({'recovery': bytes(4096)}, 'androidboot.x=1', '', 'no Android boot image')):
            with self.subTest(word), self.assertRaises(DeviceError) as stopped:
                self.found(parts, tree, slot=slot)
            self.assertIn(word, str(stopped.exception))


class Beside(unittest.TestCase):
    """OcDualLib.compose: Android's part of boot as it was, the picker and the UEFI beside it."""

    def test_each_header_and_packing(self):
        kernel = android()
        for version, packing in ((0, 'gzip'), (1, 'gzip'), (2, ''), (2, 'gzip'), (3, ''), (4, 'lz4')):
            trees = b'' if version == 2 or version >= 3 else TREES
            stock = bootimg.android_image(bootimg.pack_kernel(packing, kernel, trees), version,
                                          TREES if version == 2 else b'', 5, 'console=x', 4096, TWRP)
            with self.subTest(version=version, packing=packing):
                image = OcDualLib.compose(PICK, stock, lk.stand_in(), versions=(0, 1, 2, 3, 4))
                old, new = bootimg.parts_of(stock), bootimg.parts_of(image)
                self.assertEqual((old.ramdisk, bootimg.header_of(stock)['cmdline']),
                                 (new.ramdisk, bootimg.header_of(image)['cmdline']))
                self.assertEqual(bootimg.appended_trees(image), trees)
                self.assertEqual(OcDualLib.taken_apart(new.kernel), (packing, kernel))
                whole = bootimg.unpack_kernel(new.kernel)[1]
                _, _, at, darwin, _ = OcDualLib.CONFIG.unpack_from(whole, 0x40)
                self.assertEqual((at % OcDualLib.SLOT, darwin % OcDualLib.SLOT), (0, 0))
                self.assertEqual(whole[darwin:], lk.stand_in())
                # (made again from itself: Android is not put inside Android)
                self.assertEqual(OcDualLib.compose(PICK, image, lk.stand_in(), versions=(0, 1, 2, 3, 4)), image)

    def test_v4_plain_pair_gzipped_to_fit(self):
        # chenfeng's shape: header v4, plain Android kernel, ramdisk none (init_boot's), and a pair
        # (OpenPick slot + Android + OpenDuet/payload) larger than the boot partition plain.
        kernel = android() + bytes(3 << 20)
        stock = bootimg.android_image(kernel, 4, b'', 0, '', 4096, b'')
        darwin = lk.stand_in() + bytes(3 << 20)
        plain = OcDualLib.compose(PICK, stock, darwin, versions=(3, 4))
        gz = OcDualLib.compose(PICK, stock, darwin, versions=(3, 4), pack='gzip')
        self.assertLess(len(gz), len(plain))
        self.assertEqual(bootimg.unpack_kernel(bootimg.parts_of(gz).kernel)[0], 'gzip')
        self.assertEqual(OcDualLib.taken_apart(bootimg.parts_of(gz).kernel), ('gzip', kernel))
        whole = bootimg.unpack_kernel(bootimg.parts_of(gz).kernel)[1]
        _, _, at, darwin_at, size = OcDualLib.CONFIG.unpack_from(whole, 0x40)
        self.assertEqual(whole[at:at + size], kernel)
        self.assertEqual(whole[darwin_at:], darwin)
        with self.assertRaises(OcDualLib.DualError):
            OcDualLib.compose(PICK, stock, darwin, versions=(3, 4), pack='lz4')

    def test_the_pick_rides_the_boot_images_own_command_line(self):
        # chenfeng 2026-12-20: dual --arg darwin.pick=darwin put the pick in the Darwin payload behind the
        # picker and compose got no cmdline, so OpenPick (which scans the tree ABL hands it, carrying the
        # boot image's own command line) never saw it and a darwin RAM try would have booted Android again.
        # The pick belongs on the image's command line, plain and gzipped alike; the rest still goes to Darwin.
        for room in (0, 8 << 20):                     # (no room: the pair is gzipped to fit; room: plain)
            with self.subTest(room=room), tempfile.TemporaryDirectory() as folder:
                efi = Path(folder) / 'EFI'
                efi.mkdir()
                stock = Path(folder) / 'STOCK'
                stock.write_bytes(bootimg.android_image(android(), 4, b'', 0, 'console=x', 4096, b'') + bytes(room))
                out = Path(folder) / 'dual-darwin.img'
                a = SimpleNamespace(path=efi, arg=['darwin.pick=darwin', 'wifi=1'], darwin=None, boot=stock, out=out)
                seen = {}

                def darwin_of(_efi, args, _kit, squeeze=False):
                    seen['args'] = args
                    seen.setdefault('squeeze', []).append(squeeze)
                    return lk.stand_in()

                with mock.patch.object(OpenCoreBoot, 'darwin_of', darwin_of), \
                        mock.patch.object(OpenCore, 'pick_of', lambda _a, _work: PICK):
                    self.assertEqual(OpenCore.dual(a, None), 0)
                self.assertEqual(seen['args'], ['wifi=1', 'dualboot=1'])
                # (no room: plain squeezed is tried before gzip -- chenfeng flashed gzip looped to
                # fastboot 2026-12-20; room: plain unsqueezed alone)
                self.assertEqual(seen['squeeze'], [False, True] if room == 0 else [False])
                self.assertEqual(bootimg.header_of(out.read_bytes())['cmdline'], 'console=x darwin.pick=darwin')

    def test_openpick_keys_config_v2(self):
        # chenfeng: recovery has its own partition, ABL marks no normal start, volume up + power never
        # reaches boot -- OpenPick reads volume up itself (config v2 pickerkeys), anything else Android.
        kernel = android()
        stock = bootimg.android_image(kernel, 4, b'', 0, '', 4096, b'')
        keys = (0xc400000, 0xc42d000, 0xc440000, 0, 0x13, 0x18d)
        image = OcDualLib.compose(PICK, stock, lk.stand_in(), versions=(3, 4), keys=keys)
        whole = bootimg.unpack_kernel(bootimg.parts_of(image).kernel)[1]
        _, version, at, darwin_at, size = OcDualLib.CONFIG.unpack_from(whole, 0x40)
        self.assertEqual(version, 2)
        self.assertEqual(OcDualLib.KEYS.unpack_from(whole, 0x40 + OcDualLib.CONFIG.size), keys)
        self.assertEqual(OcDualLib.taken_apart(bootimg.parts_of(image).kernel), ('', kernel))
        inverted = OcDualLib.compose(PICK, stock, lk.stand_in(), versions=(3, 4), keys=keys, invert_keys=True)
        iwhole = bootimg.unpack_kernel(bootimg.parts_of(inverted).kernel)[1]
        _, iversion, _, _, _ = OcDualLib.CONFIG.unpack_from(iwhole, 0x40)
        self.assertEqual(iversion, 3)
        self.assertEqual(OcDualLib.KEYS.unpack_from(iwhole, 0x40 + OcDualLib.CONFIG.size), keys)
        self.assertEqual(OcDualLib.taken_apart(bootimg.parts_of(inverted).kernel), ('', kernel))
        with self.assertRaises(OcDualLib.DualError):
            OcDualLib.compose(PICK, stock, lk.stand_in(), versions=(3, 4), keys=(1, 2, 3))

    def test_a_kernel_that_cannot_be_moved(self):
        with self.assertRaises(OcDualLib.DualError):
            OcDualLib.compose(PICK, bootimg.android_image(android(2), 3, b'', 5, '', 4096, TWRP), lk.stand_in())

    def test_darwin_clears_android_image_size(self):
        # chenfeng stock kernel: file 0x21caa00 < image_size 0x2270000; aligning only by len(android)
        # placed OpenDuet at 0x2400000, overlapping Android's BSS (0x2470000).
        kernel = struct.pack('<2I3Q24x4s4x', 0, 0, 0, 0x2270000, 0xa, b'ARM\x64') + bytes(0x21caa00 - 64)
        stock = bootimg.android_image(kernel, 4, b'', 0, '', 4096, b'')
        image = OcDualLib.compose(PICK, stock, lk.stand_in(), versions=(3, 4))
        whole = bootimg.unpack_kernel(bootimg.parts_of(image).kernel)[1]
        _, _, at, darwin_at, _ = OcDualLib.CONFIG.unpack_from(whole, 0x40)
        self.assertGreaterEqual(darwin_at, at + 0x2270000)
        self.assertEqual(darwin_at % OcDualLib.SLOT, 0)
        self.assertEqual(whole[darwin_at:], lk.stand_in())

    def test_lz4(self):
        # (one block by hand: 4 letters, then 12 bytes from 4 back)
        block = bytes([0x48]) + b'abcd' + struct.pack('<H', 4) + bytes([0x10]) + b'!'
        self.assertEqual(bootimg.lz4_open(bootimg.LZ4_MAGIC + struct.pack('<I', len(block)) + block), (b'abcd' * 4 + b'!', b''))
        data = os.urandom(70000)
        self.assertEqual(bootimg.lz4_open(bootimg.lz4_wrap(data) + TREES), (data, TREES))


@unittest.skipUnless(os.name == 'posix' and shutil.which('sha256sum'), 'the shell commands a recovery has')
class Writing(unittest.TestCase):
    """take_place on files that play the partitions, with this system's own sh, dd and sha256sum."""

    def phone(self, spoil: int = 0):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        recovery, misc = top / 'recovery', top / 'misc'
        self.old = b'ANDROID!' + os.urandom(1 << 20)
        recovery.write_bytes(self.old)
        misc.write_bytes(b'boot-recovery'.ljust(2048, b'\0') + b'KEEP' * 512)

        class Files(OcRecoveryLib.RecoveryDevice):
            left = spoil

            def su(self, command: str, timeout: int = 30) -> str:
                if 'by-name' in command:
                    return f'{recovery}\n{misc}\n'
                if 'getprop' in command or 'bootargs' in command:
                    return ''
                if command == 'id':
                    return 'uid=0'
                out = super().su(command, timeout)
                if f'of={recovery}' in command and self.left:
                    self.left -= 1
                    with open(recovery, 'r+b') as f:            # (flash that did not keep what it was given)
                        f.seek(5000)
                        f.write(b'spoilt')
                return out
        return Files(), recovery, misc, top

    def test_written_and_note_cleared(self):
        device, recovery, misc, top = self.phone()
        block = OcInstallLib.partition(device, 'recovery')
        record, copy = OcRecoveryLib.stock_of(device, OcRecoveryLib.Place('recovery', block, ''), str(top / 'copies'),
                                              lambda text: None)
        self.assertEqual((block, copy), (str(recovery), self.old))
        OcRecoveryLib.take_place(device, b'ANDROID!' + bytes(9000), block, record, str(top / 'copies'), top, lambda text: None)
        self.assertEqual(recovery.read_bytes()[:9008], b'ANDROID!' + bytes(9000))
        self.assertEqual(misc.read_bytes(), bytes(2048) + b'KEEP' * 512)
        self.assertEqual(Path(record['file']).read_bytes(), self.old)

    def test_a_bad_write_is_undone(self):
        device, recovery, misc, top = self.phone(spoil=1)
        block = OcInstallLib.partition(device, 'recovery')
        record, _ = OcRecoveryLib.stock_of(device, OcRecoveryLib.Place('recovery', block, ''), str(top / 'copies'),
                                           lambda text: None)
        with self.assertRaises(DeviceError) as stopped:
            OcRecoveryLib.take_place(device, b'ANDROID!' + bytes(9000), block, record, str(top / 'copies'), top, lambda text: None)
        self.assertIn('as it was', str(stopped.exception))
        self.assertEqual(recovery.read_bytes(), self.old)

    def test_a_bootloader_that_says_nothing(self):
        device = self.phone()[0]
        self.assertTrue(OcInstallLib.unlocked(device))
        device.runs_unsigned = False
        self.assertFalse(OcInstallLib.unlocked(device))


if __name__ == '__main__':
    unittest.main()
