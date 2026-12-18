"""LK (Little Kernel), the bootloader of phones from before ABL: Qualcomm's up to the Snapdragon 821 (its partition is
"aboot"), and MediaTek's (its partition is "lk"). It starts an arm64 Linux as ABL does, x0 the device tree, but reads
the boot image its own way:

  header      version 0 (MediaTek's newer ones take all of them, see below). Where later headers keep header_version, LK keeps dt_size, the size of the device tree table
              behind the image: a version of 1 is a table of one byte to it, and it stops with "invalid device tree"
  QCDT        Qualcomm's table of device trees (dtbTool's dt.img), which LK picks the phone's tree from. Later LKs take
              trees appended to the kernel as well
  addresses   the header's are used (MediaTek), or used unless they are mkbootimg's (Qualcomm): the stock image's
  RAM disk    some 30 MiB behind the kernel, the device tree between or behind them. A payload behind OpenDuet would be
              written over, so it goes into the RAM disk's place, and OpenDuet finds it by /chosen's linux,initrd-start
  MediaTek    until about Android 8 the kernel and the RAM disk each begin with a header of 512 bytes; and the 64-bit
              kernel is told by "bootopt=64S3,32N2,64N2" on the image's command line. Since Android 11 its boot images have
              header 3 or 4, and LK puts vendor_boot's RAM disk before the image's: the payload would not be where
              linux,initrd-start says. There it goes behind OpenDuet, as for ABL (payload_in_ramdisk)

  bootloader_of(...)        LK or ABL, and how it was told
  payload_in_ramdisk(v)     whether the payload takes the RAM disk's place in an image with that header
  dt_size_of(header)        the size of the table of a header v0, or 0
  qcdt_entries(table)       what a QCDT table holds
  trees_of(blob)            each device tree of a table, or of trees one after another
  mtk_wrap, mtk_unwrap      MediaTek's header
"""
from __future__ import annotations

import re
import struct
from typing import NamedTuple

ABL, LK = 'ABL', 'LK'
BOOTLOADERS = (ABL, LK)

QCDT_MAGIC = b'QCDT'
DTB_MAGIC = b'\xd0\x0d\xfe\xed'
MTK_MAGIC = b'\x88\x16\x88\x58'
MTK_HEADER = 512
NEWEST_HEADER = 4                 # Android's header versions are 0 to 4; a larger number there is LK's dt_size
TREE_ROOM = 2 << 20               # what LK keeps for the device tree at the tags' address

# Qualcomm's chips whose phones came with LK. (The MSM8998 and the SDM660 were the first with ABL.)
LK_CHIPS = re.compile(r'^(msm8(?!998)\d{3}|apq8(?!098)\d{3}|sdm4(29|39|50)|sdm632|qm215)$')


class LkError(ValueError):
    pass


# --- which bootloader --------------------------------------------------------------------------
def bootloader_of(vendor: str | None, soc: str | None, partitions=(), dt_size: int = 0) -> tuple[str, str]:
    """(ABL or LK, how it was told). What the phone has outweighs what phones of its chip usually have."""
    names = {re.sub(r'_[ab]$', '', name) for name in partitions}
    if dt_size:
        return LK, 'the stock boot image has a QCDT table'
    if 'abl' in names:
        return ABL, 'the phone has an abl partition'
    for name in ('aboot', 'lk'):
        if name in names:
            return LK, f'the phone has the partition {name}'
    if vendor == 'mediatek':
        return LK, 'MediaTek phones boot LK'
    if vendor == 'qualcomm' and LK_CHIPS.match(soc or ''):
        return LK, f'phones with the {soc} came with LK'
    return ABL, 'not told; phones since the Snapdragon 835 have it'


def payload_in_ramdisk(header_version: int) -> bool:
    return header_version < 3


# --- the header --------------------------------------------------------------------------------
def dt_size_of(header: bytes) -> int:
    """The size of the device tree table behind a boot image of header v0 (its field at 40), or 0: none, or a header
    that keeps its version there."""
    if header[:8] != b'ANDROID!' or len(header) < 44:
        return 0
    value = struct.unpack_from('<I', header, 40)[0]
    return value if value > NEWEST_HEADER else 0


class Addresses(NamedTuple):
    """Where a boot image asks to be put. 0: not said (mkbootimg's address)."""
    kernel: int = 0
    ramdisk: int = 0
    tags: int = 0


def addresses_of(header: bytes) -> Addresses:
    """Those of a boot image with header 0 to 2 (3 and 4 have none)."""
    if header[:8] != b'ANDROID!' or len(header) < 44:
        return Addresses()
    if not dt_size_of(header) and struct.unpack_from('<I', header, 40)[0] >= 3:
        return Addresses()
    return Addresses(*(struct.unpack_from('<I', header, at)[0] for at in (12, 20, 32)))


def overlap(addresses: Addresses, kernel: int, ramdisk: int) -> str:
    """What lands on what, with a kernel and a RAM disk of so many bytes in memory, or ''. Only addresses that are
    given are looked at: LK puts its own for the others."""
    parts = [(name, at, at + size) for name, at, size in (
        ('the kernel', addresses.kernel, kernel), ('the RAM disk', addresses.ramdisk, ramdisk)) if at]
    if addresses.tags:
        # (an address before the kernel, 0x100 say, is the 32-bit kernels' list of tags: LK puts an arm64 kernel's tree
        # elsewhere, so only one that is inside something is wrong)
        for name, start, end in parts:
            if start <= addresses.tags < end:
                return f'the device tree (at {addresses.tags:#x}) lands in {name} ({start:#x} to {end:#x})'
            if addresses.tags >= addresses.kernel and addresses.tags < start < addresses.tags + TREE_ROOM:
                return f'{name} (at {start:#x}) lands in the device tree\'s place (at {addresses.tags:#x})'
    if len(parts) == 2:
        (one, a, b), (two, c, d) = parts
        if a < d and c < b:
            return f'{one} ({a:#x} to {b:#x}) and {two} ({c:#x} to {d:#x}) overlap'
    return ''


# --- Qualcomm's table of device trees ----------------------------------------------------------
class Entry(NamedTuple):
    platform: int               # qcom,msm-id: the chip
    variant: int                # qcom,board-id: the board
    revision: int               # the chip's revision
    offset: int
    size: int


# version: the words of an entry, and where the revision, the offset and the size are in it
_QCDT = {1: (5, 2, 3, 4), 2: (6, 3, 4, 5), 3: (10, 3, 8, 9)}


def qcdt_entries(table: bytes) -> list[Entry]:
    """The entries of a QCDT table. LkError for one that is not whole."""
    if table[:4] != QCDT_MAGIC or len(table) < 12:
        raise LkError('not a QCDT table')
    version, count = struct.unpack_from('<2I', table, 4)
    if version not in _QCDT:
        raise LkError(f'a QCDT table of version {version}: 1 to 3 are known')
    words, revision, offset, size = _QCDT[version]
    if not count or 12 + count * words * 4 > len(table):
        raise LkError(f'a QCDT table of {count} entries in {len(table)} bytes: cut short')
    out = []
    for i in range(count):
        entry = struct.unpack_from(f'<{words}I', table, 12 + i * words * 4)
        at, length = entry[offset], entry[size]
        if at + length > len(table) or table[at:at + 4] != DTB_MAGIC:
            raise LkError(f'a QCDT table whose entry {i} has no device tree at {at:#x}')
        out.append(Entry(entry[0], entry[1], entry[revision], at, length))
    return out


def trees_of(blob: bytes) -> list[bytes]:
    """The device trees of BLOB, a QCDT table or trees one after another, each once and by its own size. LkError for a
    table that is not whole."""
    out = []
    if blob[:4] == QCDT_MAGIC:
        starts = sorted({entry.offset for entry in qcdt_entries(blob)})     # (one tree can serve several boards)
    else:
        starts = None
    at = 0
    while starts is None or starts:
        at = starts.pop(0) if starts else at
        if at + 40 > len(blob) or blob[at:at + 4] != DTB_MAGIC:
            break
        size = struct.unpack_from('>I', blob, at + 4)[0]
        if size < 40 or at + size > len(blob):
            break
        out.append(blob[at:at + size])
        if starts is None:
            at += size
    return out


# --- MediaTek's screen --------------------------------------------------------------------------
def mtk_line(width: int) -> int:
    """The pixels of a line of the framebuffer MediaTek's LK lights: WIDTH, up to a multiple of 32 (MTK_FB_ALIGNMENT)."""
    return (width + 31) // 32 * 32


# --- MediaTek's header -------------------------------------------------------------------------
def mtk_wrap(data: bytes, name: str) -> bytes:
    """DATA with MediaTek's header before it. NAME: KERNEL or ROOTFS."""
    head = MTK_MAGIC + struct.pack('<I32s', len(data), name.encode())
    return head + b'\xff' * (MTK_HEADER - len(head)) + data


def mtk_unwrap(data: bytes) -> bytes:
    """What is behind MediaTek's header, or DATA itself when it has none."""
    if data[:4] != MTK_MAGIC or len(data) < MTK_HEADER:
        return data
    return data[MTK_HEADER:MTK_HEADER + struct.unpack_from('<I', data, 4)[0]]


def mtk_like(old: bytes, data: bytes) -> bytes:
    """DATA behind the header OLD has (its name with it), its own size in it; DATA itself when OLD has none."""
    if old[:4] != MTK_MAGIC or len(old) < MTK_HEADER:
        return data
    return old[:4] + struct.pack('<I', len(data)) + old[8:MTK_HEADER] + data


def boot_words(cmdline: str) -> str:
    """The words of a stock image's command line that LK itself reads: MediaTek's bootopt (64N2 at its end: a 64-bit
    kernel)."""
    return ' '.join(word for word in cmdline.split() if word.startswith('bootopt='))
