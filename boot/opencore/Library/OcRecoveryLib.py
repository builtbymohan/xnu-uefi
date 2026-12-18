"""OpenCore started from a custom recovery (TWRP, OrangeFox) by Platform/OpenRecovery/update-binary: the phone is this
machine, as in OcLocalLib, and every shell is root's already. Android does not run: what its properties would say is
read from its own build.prop files. Read-only on the phone, but for the folder the result is put in -- and, for the ZIP made
to do it, the partition this recovery is started from, where the UEFI then takes its place (found by place_of)."""
from __future__ import annotations

import os
import re
import shutil
import struct
import zlib
from pathlib import Path
from typing import NamedTuple

from . import OcBootImageLib, OcInstallLib, OcLkLib
from .OcAdbLib import DeviceError
from .OcDumpLib import PRIVATE_WORDS
from .OcLocalLib import LocalDevice

FOLDER = 'Darwin-OpenCore'
IN_RAM = Path('/tmp') / FOLDER              # the result's place when there is no storage
# what a recovery's own properties say of itself and Android's say of the phone
OF_ANDROID = re.compile(r'ro\.(product|build|board|soc|vendor\.(product|build|mediatek\.platform|qti\.soc_name))[._]'
                        r'|ro\.(product|soc|board|build)\b')
BUILD_PROPS = ('system/build.prop', 'system/system/build.prop', 'system/product/etc/build.prop', 'product/etc/build.prop',
               'odm/etc/build.prop', 'vendor/odm/etc/build.prop', 'vendor/build.prop')      # (the later ones win)
# where the result may go, the first that keeps it past a restart
STORAGE = ('/sdcard', '/data/media/0', '/external_sd', '/sdcard1', '/usb-otg', '/usb_otg', '/usbotg')


def build_prop(text: str) -> dict[str, str]:
    found = {}
    for line in text.splitlines():
        key, equals, value = line.strip().partition('=')
        if equals and not key.startswith('#'):
            found[key.strip()] = value.strip()
    return found


class RecoveryDevice(LocalDevice):
    """The phone in its recovery. ANDROID: the folders Android's partitions may be mounted in, the likeliest last."""

    runs_unsigned = True

    def __init__(self, sh: str | None = None, android: tuple[str, ...] = ('/', '/system_root', '/android_root')):
        super().__init__(sh or shutil.which('sh') or '/sbin/sh')
        mounted = os.environ.get('OPENCORE_ANDROID')               # (update-binary's own read-only mounts)
        self.android = android + ((mounted,) if mounted else ())

    def props(self) -> dict[str, str]:
        props = super().props()
        for root in self.android:
            for name in BUILD_PROPS:
                said = build_prop(self.su(f'cat {root.rstrip("/")}/{name} 2>/dev/null'))
                props.update({k: v for k, v in said.items() if v and OF_ANDROID.match(k)})
        # (a recovery older than the phone's bootloader may not turn the kernel's arguments into properties)
        for key, value in re.findall(r'androidboot\.([\w.]+)\s*=\s*"?([^\s"]+)',
                                     self.su('cat /proc/cmdline /proc/bootconfig 2>/dev/null')):
            if not f'androidboot.{key}='.startswith(PRIVATE_WORDS):
                props.setdefault(f'ro.boot.{key}', value)
        if props.get('ro.boot.slot') and not props.get('ro.boot.slot_suffix'):
            props['ro.boot.slot_suffix'] = '_' + props['ro.boot.slot'].lstrip('_')
        return props


def kept(folder: Path) -> bool:
    """Whether FOLDER is on storage: in a recovery /sdcard is there without it too, empty, in RAM."""
    try:
        here = folder.stat().st_dev
    except OSError:
        return False
    in_ram = set()
    for path in ('/', '/tmp'):
        try:
            in_ram.add(os.stat(path).st_dev)
        except OSError:
            pass
    return here not in in_ram


def storage(flashed: Path | None, places: tuple[str, ...] = STORAGE, is_kept=kept) -> Path | None:
    """The folder for the result: beside the ZIP that was FLASHED where that is storage, else the first of PLACES that
    takes a file. None: only RAM is there (encrypted, or sent with adb sideload and nothing mounted)."""
    for place in ([flashed.parent] if flashed else []) + [Path(p) for p in places]:
        folder = place / FOLDER
        if not is_kept(place):
            continue
        try:
            folder.mkdir(exist_ok=True)
            probe = folder / '.probe'
            probe.write_bytes(b'opencore')
            probe.unlink()
        except OSError:                          # (read only, or encrypted: names can be listed, none can be made)
            continue
        return folder
    return None


def hand_over(folder: Path):
    """FOLDER and what is in it given the owner and the SELinux label of the folder it lies in: files root's recovery
    made are otherwise not Android's to open."""
    above = folder.parent
    try:
        owner = above.stat()
    except OSError:
        return
    try:
        label = os.getxattr(above, 'security.selinux')
    except (OSError, AttributeError):            # (FAT has none; nor has the system the tests run on)
        label = None
    for path in (folder, *folder.rglob('*')):
        try:
            os.chown(path, owner.st_uid, owner.st_gid)
            path.chmod(0o775 if path.is_dir() else 0o664)
            if label:
                os.setxattr(path, 'security.selinux', label)
        except OSError:
            return                               # (a card's file system keeps neither)


# --- the UEFI in the recovery's place ----------------------------------------------------------
NOTE = 2048                  # misc's first bytes: what the next start is to be ("boot-recovery"), the bootloader message


class Place(NamedTuple):
    """Where the UEFI goes. TARGET 'recovery': a partition of its own, the UEFI instead of the recovery in it. 'boot':
    the recovery is started with boot's kernel, the UEFI beside Android there (OcDualLib)."""
    target: str
    block: str
    found: str                   # what was found, for whoever reads the screen


def place_of(device: LocalDevice, props: dict[str, str], say=print) -> Place:
    """Where this phone keeps its recovery and how its bootloader starts it; a DeviceError where the UEFI cannot take its
    place. Nothing is written."""
    block = OcInstallLib.partition(device, 'recovery')
    if block is not None:
        name, head = Path(block).name, device.su_bytes(f'head -c 4096 {block}')
        if head[:8] != b'ANDROID!':
            raise DeviceError(f'{name} holds no Android boot image: how this phone starts its recovery is not known here')
        own = struct.unpack_from('<I', head, 8)[0]
        return Place('recovery', block, f'the recovery has a partition of its own, {name}'
                     + ('' if own else ', and is started with boot\'s kernel'))
    block = OcInstallLib.partition(device, 'boot')
    slot = props.get('ro.boot.slot_suffix', '')
    if block is None:
        raise DeviceError('neither a recovery nor a boot partition was found by name')
    # (a phone with one slot and no recovery by that name keeps it in a way of its maker's: boot is not touched)
    if not slot:
        raise DeviceError('this phone has one slot and no partition named recovery: where its recovery is, is not known here')
    vendor = OcInstallLib.by_name(device, ('vendor_boot' + slot, 'vendor_boot'))
    within = [(Path(part).name, kind) for part in (block, vendor) if part for kind in [recovery_in(Path(part))] if kind]
    where = ' and '.join(f'{name} ({kind})' for name, kind in within)
    # How a start is told from another. The bootloader marks those of Android, and Android's own init needs the mark:
    # androidboot.force_normal_boot=1, or skip_initramfs before Android 10. With no mark the same files are the recovery.
    tree, config = device.su('cat /proc/device-tree/chosen/bootargs 2>/dev/null || cat /proc/cmdline'), \
        device.su('cat /proc/bootconfig 2>/dev/null')
    told = [name for name, words in (('the command line', tree), ('bootconfig', config)) if 'androidboot.' in words]
    if not told:
        raise DeviceError('the bootloader says nothing about the start (no androidboot. argument): Android and the recovery '
                          'could not be told apart')
    if not where:
        raise DeviceError(f'no recovery was found in {Path(block).name}' + (f' or {Path(vendor).name}' if vendor else ''))
    if OcInstallLib.by_name(device, ('misc',)) is None:
        raise DeviceError('this phone has no misc partition')
    return Place('boot', block, f'the recovery is in {where}, started with {Path(block).name}\'s kernel; which start it is, '
                 f'stands in {" and ".join(told)}')


def recovery_in(part: Path) -> str:
    """The recovery in the RAM disks of a boot or vendor_boot partition: 'TWRP', 'a recovery', or '' for none."""
    try:
        image = part.read_bytes()
        disks = vendor_disks(image) if image[:8] == b'VNDRBOOT' else [OcBootImageLib.parts_of(image).ramdisk]
    except (OSError, struct.error, OcBootImageLib.ImageError):
        return ''
    found = ''
    for disk in disks:
        files = opened(OcLkLib.mtk_unwrap(disk))
        if b'bin/recovery\0' in files:
            found = 'TWRP' if b'twrp' in files.lower() else found or 'a recovery'
    return found


def vendor_disks(image: bytes) -> list[bytes]:
    """The RAM disks of a vendor_boot image, header 3 (one) or 4 (a table of them)."""
    version, page = struct.unpack_from('<2I', image, 8)
    size, header, dtb = struct.unpack_from('<I', image, 24)[0], *struct.unpack_from('<2I', image, 2096)
    start = -(-header // page) * page
    if version < 4:
        return [image[start:start + size]]
    entries, entry = struct.unpack_from('<2I', image, 2116)
    table = start + -(-size // page) * page + -(-dtb // page) * page
    disks = []
    for i in range(min(entries, 64)):
        length, offset = struct.unpack_from('<2I', image, table + i * entry)
        disks.append(image[start + offset:start + offset + length])
    return disks


def opened(disk: bytes) -> bytes:
    """A RAM disk's cpio; b'' for one packed in a way not known here."""
    out = b''
    try:
        while disk[:2] == b'\x1f\x8b':
            inflate = zlib.decompressobj(31)
            out += inflate.decompress(disk)
            disk = inflate.unused_data.lstrip(b'\0')
        if disk[:4] == OcBootImageLib.LZ4_MAGIC:
            out += OcBootImageLib.lz4_open(disk)[0]
        elif disk[:6] == b'\xfd7zXZ\0' or disk[:3] == b'\x5d\0\0':
            import lzma
            out += lzma.LZMADecompressor().decompress(disk)
    except (zlib.error, ImportError, ValueError, EOFError):      # (an ImageError is a ValueError)
        pass
    except Exception as error:                                  # (lzma's own error, where there is a lzma)
        if type(error).__name__ != 'LZMAError':
            raise
    return out or (disk if disk[:5] == b'07070' else b'')


def stock_of(device: LocalDevice, place: Place, folder: str, say=print) -> tuple[dict, bytes]:
    """(the record of the copy of the partition the UEFI goes to, the copy's bytes): made now, read back and compared, or the
    one from before the UEFI was first put there. Nothing is written to a partition here."""
    record = OcInstallLib.backup(device, place.target, folder, say)
    copy = Path(record['file']).read_bytes()
    if place.target == 'recovery' and holds_uefi(copy):
        raise DeviceError('the recovery partition holds the UEFI already, and the copy of the recovery is not on this phone. '
                          'Nothing was written. Write your recovery there first (fastboot flash recovery)')
    if place.target == 'boot' and OcInstallLib.has_dual(device, place.block):
        # (the pair is there already: Android's part as it is now, which Magisk may have changed since the copy)
        return record, Path(place.block).read_bytes()
    return record, copy


def holds_uefi(image: bytes) -> bool:
    try:
        kernel = OcLkLib.mtk_unwrap(OcBootImageLib.parts_of(image).kernel)
    except OcBootImageLib.ImageError:
        return False
    if kernel[:2] == b'\x1f\x8b':
        kernel = zlib.decompressobj(31).decompress(kernel, 4096)
    return kernel[0x40:0x44] == b'ODCF'


def take_place(device: LocalDevice, image: bytes, block: str, record: dict, folder: str, work: Path, say=print):
    """IMAGE (OpenCoreBoot.for_place) into the partition BLOCK: read back, and the copy of RECORD put back if it is not
    what was written. Then the note that asks for recovery taken out of misc: no recovery is left to do it."""
    file = work / 'written.img'
    file.write_bytes(image)
    say(f'  writing {Path(block).name}: {len(image) >> 10} KiB')
    OcInstallLib.put(device, str(file), block, record, folder, say)
    file.unlink()
    clear_note(device, say)


def clear_note(device: LocalDevice, say=print):
    misc = OcInstallLib.by_name(device, ('misc', 'para'))                # (para: MediaTek's, before Android 10)
    if misc is None or device.su_bytes(f'head -c 5 {misc}') != b'boot-':
        return
    OcInstallLib.done(device, f'dd if=/dev/zero of={misc} bs={NOTE} count=1 conv=notrunc && sync')
    if device.su_bytes(f'head -c {NOTE} {misc}') != bytes(NOTE):
        raise DeviceError('the UEFI is in place, but misc still asks for recovery at every start. From a computer: '
                          'fastboot erase misc')
    say('  misc no longer asks for recovery: the next ordinary start is Android')


def copies(place: Path) -> str:
    """Where the recovery's copy goes: where "opencore restore" looks for it in Android, if that is the storage here."""
    usual = Path(OcInstallLib.BACKUPS)
    try:
        if usual.is_absolute() and kept(usual.parents[1]):
            usual.mkdir(parents=True, exist_ok=True)
            return str(usual)
    except OSError:
        pass
    return str(place)
