"""Android and Darwin in one boot partition (Platform/OpenPick): Android starts as always, Darwin where the phone's
recovery would (volume up + power, or "reboot recovery").

For phones whose recovery has no partition of its own: it is started with boot's kernel, its files in boot's RAM disk or in
vendor_boot's. The boot image made here is the phone's own, its Android kernel and RAM disk byte for byte, with the picker
in front of the kernel and OpenDuet with Darwin behind it.

  build(out)                              the picker, from source
  compose(pick, stock, darwin, cmdline)   the boot image, from the phone's boot image and Darwin's OpenDuet + payload
  android_kernel(kernel)                  the Android kernel inside a composed one (or the kernel itself)
"""
from __future__ import annotations

import struct
import subprocess
import tempfile
from pathlib import Path

from . import OcBootImageLib, OcDuetLib, OcLkLib

SOURCE = Path(__file__).resolve().parents[1] / 'Platform/OpenPick/OpenPick.S'
MARK = b'OPCK'                      # at 0x40 of a composed kernel
CONFIG = struct.Struct('<4sIQQQ')   # OpenPick.S, from 0x40
KEYS = struct.Struct('<6Q')         # config version 2/3, after CONFIG: pickerkeys= for the volume-up signal
SLOT = 2 << 20                      # the alignment an arm64 kernel is placed by
ANYWHERE = 8                        # an arm64 header's flag: the kernel runs wherever it is put (Linux 4.6)


class DualError(RuntimeError):
    pass


def stale(pick: Path) -> bool:
    if not pick.is_file():
        return True
    if (SOURCE.parents[4] / 'prebuilt/OpenPick').is_file():
        return False
    return pick.stat().st_mtime < max(f.stat().st_mtime for f in SOURCE.parent.iterdir())


def build(out: Path) -> Path:
    clang, lld, objcopy = OcDuetLib.tools()
    with tempfile.TemporaryDirectory() as work:
        obj, look, elf = Path(work) / 'pick.o', Path(work) / 'look.o', Path(work) / 'pick.elf'
        out.parent.mkdir(parents=True, exist_ok=True)
        for command in ([clang, '--target=aarch64-none-elf', '-c', str(SOURCE), '-o', str(obj)],
                        [clang, '--target=aarch64-none-elf', '-Os', '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
                         '-fpie', '-mstrict-align', '-mgeneral-regs-only', '-Wall', '-Wextra', '-Werror',
                         '-c', str(SOURCE.with_name('Bootconfig.c')), '-o', str(look)],
                        [lld, '-T', str(SOURCE.with_suffix('.ld')), '-o', str(elf), str(obj), str(look)],
                        [objcopy, '-O', 'binary', str(elf), str(out)]):
            done = subprocess.run(command, capture_output=True, text=True)
            if done.returncode:
                raise DualError(f'OpenPick was not built:\n{done.stderr[-1500:]}')
    image = out.read_bytes()
    if image[56:60] != b'ARMd' or image[0x40:0x44] != MARK:
        raise DualError('OpenPick: the image has no arm64 header or no config block')
    return out


def pad(data: bytes, to: int) -> bytes:
    return data + b'\0' * (-len(data) % to)


def used(header: bytes) -> int:
    """How much of a v3 boot partition, from its header, is the image: what parse() needs."""
    if header[:8] != b'ANDROID!':
        raise DualError('not a boot image')
    kernel_size, ramdisk_size = struct.unpack_from('<2I', header, 8)
    return 4096 + kernel_size + (-kernel_size % 4096) + ramdisk_size + (-ramdisk_size % 4096)


def composed(kernel: bytes) -> bool:
    return kernel[0x40:0x44] == MARK


def android_kernel(kernel: bytes) -> bytes:
    """The Android kernel, unpacked, in a boot image's KERNEL: that itself, or the one in a composed one."""
    return taken_apart(kernel)[1]


def taken_apart(kernel: bytes) -> tuple[str, bytes]:
    """(how KERNEL is packed, the Android kernel in it)"""
    try:
        packing, image = OcBootImageLib.unpack_kernel(OcLkLib.mtk_unwrap(kernel))
        if composed(image):
            _, version, at, _, size = CONFIG.unpack_from(image, 0x40)
            if version not in (1, 2, 3) or at + size > len(image):
                raise DualError('the picker\'s config is not sound')
            image = OcBootImageLib.unpack_kernel(image[at:at + size])[1]
    except OcBootImageLib.ImageError as error:
        raise DualError(f'boot: {error}')
    return packing, image


def compose(pick: bytes, stock: bytes, darwin: bytes, cmdline: str = '', versions: tuple[int, ...] = (3,),
            lk: bool = False, pack: str | None = None, keys: tuple[int, ...] | None = None,
            invert_keys: bool = False) -> bytes:
    """The phone's boot image STOCK with both. DARWIN is OpenDuet, configured, with the payload behind it. CMDLINE is added
    to the boot image's own. VERSIONS: the headers taken (3 alone where nobody has looked at how this phone tells the
    picker what it starts). LK: its bootloader puts the parts where the header says. KEYS: pickerkeys= (core, cnfg,
    observer, ee, pon, volume-up) for a phone whose recovery has a partition of its own, where ABL marks no normal
    start and volume up + power never reaches boot (chenfeng): OpenPick reads the keys itself, volume up held in
    its window starts Darwin and anything else Android, the arguments not consulted (config version 2)."""
    if pick[0x40:0x44] != MARK:
        raise DualError('not an OpenPick image')
    if darwin[56:60] != b'ARMd' or darwin[0x40:0x44] != b'ODCF':
        raise DualError('not an OpenDuet image')
    try:
        boot, parts = OcBootImageLib.header_of(stock), OcBootImageLib.parts_of(stock)
        trees = OcBootImageLib.appended_trees(stock)
    except OcBootImageLib.ImageError as error:
        raise DualError(f'boot: {error}')
    if boot['version'] not in versions:
        raise DualError(f'the boot image has header v{boot["version"]}; Android and Darwin together need v'
                        + ' or v'.join(map(str, versions)))
    packing, android = taken_apart(parts.kernel)
    text_offset, image_size, flags = struct.unpack_from('<QQQ', android, 8)
    if not image_size or text_offset >= SLOT:
        raise DualError('the Android kernel\'s header does not say how large it is in memory')
    if not flags & ANYWHERE:
        raise DualError('the Android kernel (older than Linux 4.6) has to be where the bootloader puts it, not behind another')
    android_span = max(len(android), image_size)
    darwin_at = SLOT + android_span + (-android_span % SLOT)
    head = bytearray(pad(pick, 4096))
    if len(head) > SLOT // 2:
        raise DualError('OpenPick is too large')
    span = max(SLOT + image_size, darwin_at + struct.unpack_from('<Q', darwin, 16)[0])
    struct.pack_into('<QQQ', head, 8, text_offset, span, flags)
    if keys is not None and (len(keys) != 6 or not all(keys[:3]) or keys[3] >= 8 or not keys[4] or not keys[5]):
        raise DualError('pickerkeys= for OpenPick is six values: core, cnfg, observer, ee, pon, volume-up')
    version = (3 if invert_keys else 2) if keys else 1
    CONFIG.pack_into(head, 0x40, MARK, version, SLOT, darwin_at, len(android))
    if keys:
        KEYS.pack_into(head, 0x40 + CONFIG.size, *keys)
    kernel = (pad(bytes(head), SLOT) + android).ljust(darwin_at, b'\0') + darwin
    if lk:
        clash = OcLkLib.overlap(OcLkLib.addresses_of(stock), span, len(parts.ramdisk))
        if clash:
            raise DualError(f'where this phone\'s boot image is loaded: {clash}')
    # (header 3 and 4: plain where it was gzip, as it starts on the phone this was tried on)
    packing = '' if boot['version'] >= 3 and packing == 'gzip' else packing
    if pack is not None:
        # PACK says how the composed kernel is packed, whatever the stock one was. 'gzip' is how a pair that
        # does not fit plain fits at all (chenfeng: OpenPick 2 MiB + Android 33.8 MiB plain + OpenDuet and its
        # payload 61 MiB = 99 MiB in a 96 MiB boot partition; gzipped the pair is well under). Whether this
        # phone's ABL inflates a boot kernel is not assumed: the image is made offline and tried from RAM
        # (fastboot boot, darwin.pick=android / darwin.pick=darwin) before anything is written.
        if pack not in ('', 'gzip'):
            raise DualError(f'packing the pair as {pack!r} is not done here')
        packing = pack
    image = bytearray(OcBootImageLib.with_parts(
        stock, OcLkLib.mtk_like(parts.kernel, OcBootImageLib.pack_kernel(packing, kernel, trees)), parts.ramdisk))
    if cmdline:
        at, room = (44, 1536) if boot['version'] >= 3 else (64, 512)
        words = ' '.join(filter(None, (boot['cmdline'], cmdline))).encode()
        if len(words) >= room:
            raise DualError('the command line is too long')
        image[at:at + room] = words.ljust(room, b'\0')
    return bytes(image)
