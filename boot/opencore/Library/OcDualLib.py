"""Android and Darwin in one boot partition (Platform/OpenPick): Android starts as always, Darwin where the phone's
recovery would (volume up + power, or "reboot recovery").

For phones whose recovery lives in the boot partition (boot header v3, no recovery partition). The boot image made here
is the phone's own: its Android kernel and ramdisk byte for byte, the picker in front of the kernel and OpenDuet with
Darwin behind it.

  build(out)                              the picker, from source
  compose(pick, stock, darwin, cmdline)   the boot image, from the phone's boot image and Darwin's OpenDuet + payload
  android_kernel(kernel)                  the Android kernel inside a composed one (or the kernel itself)
"""
from __future__ import annotations

import gzip
import struct
import subprocess
import tempfile
from pathlib import Path

from . import OcDuetLib

SOURCE = Path(__file__).resolve().parents[1] / 'Platform/OpenPick/OpenPick.S'
MARK = b'OPCK'                      # at 0x40 of a composed kernel
CONFIG = struct.Struct('<4sIQQQ')   # OpenPick.S, from 0x40
SLOT = 2 << 20                      # the alignment an arm64 kernel is placed by


class DualError(RuntimeError):
    pass


def stale(pick: Path) -> bool:
    if not pick.is_file():
        return True
    if (SOURCE.parents[4] / 'prebuilt/OpenPick').is_file():
        return False
    return pick.stat().st_mtime < max(SOURCE.stat().st_mtime, SOURCE.with_suffix('.ld').stat().st_mtime)


def build(out: Path) -> Path:
    clang, lld, objcopy = OcDuetLib.tools()
    with tempfile.TemporaryDirectory() as work:
        obj, elf = Path(work) / 'pick.o', Path(work) / 'pick.elf'
        out.parent.mkdir(parents=True, exist_ok=True)
        for command in ([clang, '--target=aarch64-none-elf', '-c', str(SOURCE), '-o', str(obj)],
                        [lld, '-T', str(SOURCE.with_suffix('.ld')), '-o', str(elf), str(obj)],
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


def parse(stock: bytes) -> dict:
    """The phone's boot image: header v3 only. (v4 puts androidboot. arguments into bootconfig, where the picker does
    not see them; older ones keep recovery in a partition of its own.)"""
    if stock[:8] != b'ANDROID!' or len(stock) < 4096:
        raise DualError('not a boot image')
    kernel_size, ramdisk_size, os_version, header_size = struct.unpack_from('<4I', stock, 8)
    version = struct.unpack_from('<I', stock, 40)[0]
    if version != 3:
        raise DualError(f'the boot image has header v{version}; Android and Darwin together need v3')
    ramdisk_at = 4096 + kernel_size + (-kernel_size % 4096)
    if len(stock) < ramdisk_at + ramdisk_size:
        raise DualError('the boot image is cut short')
    return {'kernel': stock[4096:4096 + kernel_size], 'ramdisk': stock[ramdisk_at:ramdisk_at + ramdisk_size],
            'os_version': os_version, 'cmdline': stock[44:44 + 1536].split(b'\0')[0].decode(errors='replace')}


def used(header: bytes) -> int:
    """How much of a v3 boot partition, from its header, is the image: what parse() needs."""
    if header[:8] != b'ANDROID!':
        raise DualError('not a boot image')
    kernel_size, ramdisk_size = struct.unpack_from('<2I', header, 8)
    return 4096 + kernel_size + (-kernel_size % 4096) + ramdisk_size + (-ramdisk_size % 4096)


def composed(kernel: bytes) -> bool:
    return kernel[0x40:0x44] == MARK


def android_kernel(kernel: bytes) -> bytes:
    if composed(kernel):
        _, version, at, _, size = CONFIG.unpack_from(kernel, 0x40)
        if version != 1 or at + size > len(kernel):
            raise DualError('the picker\'s config is not sound')
        kernel = kernel[at:at + size]
    if kernel[:2] == b'\x1f\x8b':
        kernel = gzip.decompress(kernel)
    if kernel[56:60] != b'ARMd':
        raise DualError('the Android kernel is not an arm64 Image (plain or gzip)')
    return kernel


def compose(pick: bytes, stock: bytes, darwin: bytes, cmdline: str = '') -> bytes:
    """DARWIN is OpenDuet, configured, with the payload behind it. CMDLINE is added to the boot image's own."""
    if pick[0x40:0x44] != MARK:
        raise DualError('not an OpenPick image')
    if darwin[56:60] != b'ARMd' or darwin[0x40:0x44] != b'ODCF':
        raise DualError('not an OpenDuet image')
    boot = parse(stock)
    android = android_kernel(boot['kernel'])
    text_offset, image_size, flags = struct.unpack_from('<QQQ', android, 8)
    if not image_size or text_offset >= SLOT:
        raise DualError('the Android kernel\'s header does not say how large it is in memory')
    darwin_at = SLOT + len(android) + (-len(android) % SLOT)
    head = bytearray(pad(pick, 4096))
    if len(head) > SLOT:
        raise DualError('OpenPick is too large')
    span = max(SLOT + image_size, darwin_at + struct.unpack_from('<Q', darwin, 16)[0])
    struct.pack_into('<QQQ', head, 8, text_offset, span, flags)
    CONFIG.pack_into(head, 0x40, MARK, 1, SLOT, darwin_at, len(android))
    kernel = pad(pad(bytes(head), SLOT) + android, SLOT) + darwin
    words = ' '.join(filter(None, (boot['cmdline'], cmdline))).encode()
    if len(words) > 1535:
        raise DualError('the command line is too long')
    header = struct.pack('<8s4I4I I1536s', b'ANDROID!', len(kernel), len(boot['ramdisk']), boot['os_version'], 1580,
                         0, 0, 0, 0, 3, words)
    return pad(header, 4096) + pad(kernel, 4096) + pad(boot['ramdisk'], 4096)
