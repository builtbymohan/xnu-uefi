"""What the phone's bootloader is given, and what is read from its own boot image.

  payload    = "XNUP" container: loader.efi, kernel, ramdisk, boot arguments (Darwin's mkpayload.py format)
  boot image = Android boot image v0-v2 whose "kernel" is gzip(OpenDuet + payload) + the phone's device trees
               (OcDuetLib.boot_image); for LK the payload is the RAM disk instead (OcDuetLib.lk_image)
  stock_dtbs = the device trees of the phone's own boot image, which ABL picks from and lays its overlays on
"""
from __future__ import annotations

import gzip
import hashlib
import re
import struct
import zlib
from typing import NamedTuple

from . import OcLkLib as lk

PAYLOAD_MAGIC = 0x50554E58                 # "XNUP"
PAYLOAD_MAX = 0x04000000                   # the room the UEFI's memory map leaves for a payload
BASE, KERNEL_OFFSET, RAMDISK_OFFSET, TAGS_OFFSET, DTB_OFFSET = 0x10000000, 0x8000, 0x01000000, 0x100, 0x01F00000
PAGE = 2048
PAGES = (2048, 4096, 16384)                # the page sizes ABLs take (header 0 to 2; 3 and 4 are 4096)
CMDLINE = 'opencore'                       # a boot image's own command line: some bootloaders refuse an empty one
RAMDISK = b'dummy'                         # a bootloader may refuse an image with no ramdisk; OpenDuet never reads it


class ImageError(ValueError):
    pass


# --- payload ---------------------------------------------------------------------------------
def lz4_block(data: bytes) -> bytes:
    """DATA as one LZ4 block (the format the loader's lz4.c reads for EROFS): sequences of literals and
    matches back into what was written. A plain hash-table compressor; the loader checks every length."""
    out, table, at, anchor, end = bytearray(), {}, 0, 0, len(data)

    def length(n: int) -> bytes:
        extra = bytearray()
        while n >= 255:
            extra.append(255)
            n -= 255
        extra.append(n)
        return bytes(extra)

    def sequence(literals: bytes, back: int = 0, match: int = 0) -> None:
        run, tail = len(literals), match - 4
        out.append((min(run, 15) << 4) | (min(tail, 15) if match else 0))
        if run >= 15:
            out.extend(length(run - 15))
        out.extend(literals)
        if match:
            out.extend(struct.pack('<H', back))
            if tail >= 15:
                out.extend(length(tail - 15))

    while at + 12 < end:
        key = data[at:at + 4]
        back_at = table.get(key, -1)
        table[key] = at
        if back_at < 0 or at - back_at > 0xFFFF or data[back_at:back_at + 4] != key:
            at += 1
            continue
        match = 4
        while at + match < end - 5 and data[back_at + match] == data[at + match]:
            match += 1
        sequence(data[anchor:at], at - back_at, match)
        at += match
        anchor = at
        if at + 2 < end:                      # (the next match may start inside this one)
            table[data[at - 2:at + 2]] = at - 2
    sequence(data[anchor:])
    return bytes(out)


def squeezed(name: str, data: bytes):
    """(name, data, unpacked) for the payload: ramdisk/resident LZ4-squeezed where that is smaller, the
    entry's reserved word carrying the unpacked size (0: plain). The loader inflates those two into the
    places it copies them to anyway (run.c). Chenfeng dual 2026-12-20: the pair plain is ~1 MiB past a
    96 MiB boot partition and ABL would not start it gzip-flashed (RAM both picks proven, rollback index
    preserved, still fastboot), so the squeeze is inside the payload and the boot kernel stays plain."""
    if name not in ('ramdisk', 'resident') or len(data) < 4096:
        return name, data, 0
    packed = lz4_block(data)
    return (name, packed, len(data)) if len(packed) < len(data) else (name, data, 0)


def payload(entries, cmdline: str = '', usb: bool = False) -> bytes:
    """entries: (name, bytes[, unpacked]) in order: loader.efi, kernel, ramdisk, identity... UNPACKED
    nonzero: the entry is an LZ4 block of that many bytes (squeezed()); the loader refuses it elsewhere."""
    body = bytearray()

    def add(name, data, unpacked=0):
        if len(name.encode()) > 15:
            raise ImageError(f'payload entry name too long: {name}')
        body.extend(struct.pack('<16sII', name.encode(), len(data), unpacked))
        body.extend(data)
        body.extend(b'\0' * (-len(data) % 16))

    for entry in entries:
        add(*entry)
    if cmdline:
        add('cmdline', cmdline.encode() + b'\0')
    if usb:
        add('usb', b'1\0')
    body.extend(b'\0' * 24)
    return struct.pack('<II', PAYLOAD_MAGIC, len(body)) + bytes(body)


def payload_entries(blob: bytes) -> list[tuple[str, bytes]]:
    """The entries of an XNUP payload, in order, as they lie (a squeezed entry squeezed)."""
    return [(name, data) for name, data, _ in payload_entries_full(blob)]


def payload_entries_full(blob: bytes) -> list[tuple[str, bytes, int]]:
    """The entries of an XNUP payload, in order: (name, bytes, unpacked -- nonzero: an LZ4 block of
    that many bytes, squeezed()). ImageError for a payload cut short or not one at all."""
    if len(blob) < 8:
        raise ImageError('not an XNUP payload: too short')
    magic, size = struct.unpack_from('<II', blob)
    if magic != PAYLOAD_MAGIC:
        raise ImageError('not an XNUP payload')
    if 8 + size > len(blob):
        raise ImageError(f'the payload says {size} bytes; {len(blob) - 8} are there')
    at, end, out = 8, 8 + size, []
    while at + 24 <= end:
        name, length, unpacked = struct.unpack_from('<16sII', blob, at)
        name = name.rstrip(b'\0').decode(errors='replace')
        if not name:
            break
        at += 24
        if at + length > end:
            raise ImageError(f'payload entry {name}: {length} bytes run past the payload\'s end')
        out.append((name, blob[at:at + length], unpacked))
        at += length + (-length % 16)
    return out


# --- the Android boot image ------------------------------------------------------------------
def android_image(kernel: bytes, header_version: int = 1, dtb: bytes = b'', os_version: int = 0,
                  cmdline: str = CMDLINE, page: int = PAGE, ramdisk: bytes = RAMDISK, table: bytes = b'',
                  addresses: lk.Addresses = lk.Addresses()) -> bytes:
    """An Android boot image, header v0 to v4, as mkbootimg makes it. DTB goes into v2's dtb section; v0 and v1 carry
    the trees appended to the kernel (the caller's), v3 and v4 have none: ABL takes them from vendor_boot.
    OS_VERSION (os_version_of) and CMDLINE fill the header's own; OpenDuet reads neither. (A Pixel's bootloader takes
    the OS version from the AVB footer instead: OcAvbLib.) TABLE is LK's table of device trees, for header v0 only,
    and ADDRESSES the stock image's, where LK goes by them (OcLkLib); 0 in them is mkbootimg's own."""
    if header_version not in (0, 1, 2, 3, 4):
        raise ImageError(f'header version {header_version}: 0 to 4 are made here')
    if page not in PAGES:
        raise ImageError(f'page size {page}: one of {", ".join(map(str, PAGES))}')
    if table and header_version:
        raise ImageError(f'a QCDT table goes with header 0, not {header_version}: its size is where the version would be')

    def pad(data, page):
        return data + b'\0' * (-len(data) % page)
    if header_version >= 3:
        # v3/v4: a 4K page, no addresses (ABL places everything), no second stage, no dtb (vendor_boot's)
        header = struct.pack('<8s4I4I I1536s', b'ANDROID!', len(kernel), len(ramdisk), os_version,
                             1580 + (4 if header_version == 4 else 0), 0, 0, 0, 0, header_version,
                             cmdline.encode()[:1535])
        if header_version == 4:
            header += struct.pack('<I', 0)                   # signature_size: unsigned (an unlocked bootloader)
        return pad(header, 4096) + pad(kernel, 4096) + pad(ramdisk, 4096)
    dtb = dtb if header_version == 2 else b''
    sha = hashlib.sha1()
    for part in (kernel, ramdisk, b''):
        sha.update(part)
        sha.update(struct.pack('<I', len(part)))
    if header_version >= 1:
        sha.update(struct.pack('<I', 0))                  # (the recovery dtbo: none)
    if header_version >= 2:
        sha.update(dtb)
        sha.update(struct.pack('<I', len(dtb)))
    if table:
        sha.update(table)
        sha.update(struct.pack('<I', len(table)))
    header = struct.pack('<8s10I16s512s32s1024s', b'ANDROID!', len(kernel), addresses.kernel or BASE + KERNEL_OFFSET,
                         len(ramdisk), addresses.ramdisk or BASE + RAMDISK_OFFSET, 0, 0,
                         addresses.tags or BASE + TAGS_OFFSET, page, len(table) or header_version, os_version, b'',
                         cmdline.encode()[:511], sha.digest(), b'')
    if header_version >= 1:
        header += struct.pack('<IQI', 0, 0, len(header) + 16 + (12 if header_version >= 2 else 0))
    if header_version >= 2:
        header += struct.pack('<IQ', len(dtb), BASE + DTB_OFFSET)
    return pad(header, page) + pad(kernel, page) + pad(ramdisk, page) + pad(dtb or table, page)


# --- how a kernel is packed ------------------------------------------------------------------------
LZ4_MAGIC = b'\x02\x21\x4c\x18'          # lz4 -l, what Linux's Image.lz4 is
LZ4_BLOCK = 8 << 20


def _lz4_block(data: bytes, out: bytearray):
    at, end = 0, len(data)
    while at < end:
        token = data[at]
        at += 1
        length = token >> 4
        if length == 15:
            more = 255
            while more == 255:
                more = data[at]
                at += 1
                length += more
        if length:
            if at + length > end:
                raise ImageError('the kernel\'s lz4 is cut short')
            out += data[at:at + length]
            at += length
        if at >= end:
            return
        back = data[at] | data[at + 1] << 8
        at += 2
        length = token & 15
        if length == 15:
            more = 255
            while more == 255:
                more = data[at]
                at += 1
                length += more
        length += 4
        start = len(out) - back
        if not back or start < 0:
            raise ImageError('the kernel\'s lz4 is not sound')
        if back >= length:
            out += out[start:start + length]
        else:
            out += (bytes(out[start:]) * (length // back + 1))[:length]


def lz4_open(data: bytes) -> tuple[bytes, bytes]:
    """(what DATA, lz4 -l, holds, what stands behind it)"""
    at, out = 4, bytearray()
    try:
        while at + 4 < len(data) and data[at:at + 4] != DTB_MAGIC:
            size = struct.unpack_from('<I', data, at)[0]
            if size == 0 or at + 4 + size > len(data):
                break                          # (Linux's build may leave the size in memory behind the last block)
            _lz4_block(data[at + 4:at + 4 + size], out)
            at += 4 + size
    except IndexError:
        raise ImageError('the kernel\'s lz4 is cut short')
    return bytes(out), data[at:]


def lz4_wrap(data: bytes) -> bytes:
    """DATA as lz4 -l, not made smaller: for a bootloader that wants the format."""
    out = bytearray(LZ4_MAGIC)
    for start in range(0, len(data), LZ4_BLOCK):
        block = data[start:start + LZ4_BLOCK]
        n = len(block)
        head = bytes([n << 4]) if n < 15 else b'\xf0' + b'\xff' * ((n - 15) // 255) + bytes([(n - 15) % 255])
        out += struct.pack('<I', len(head) + n) + head + block
    return bytes(out)


def unpack_kernel(kernel: bytes) -> tuple[str, bytes]:
    """(how KERNEL, without MediaTek's header, is packed: '', 'gzip' or 'lz4'; the arm64 Image in it)"""
    packing, image = '', kernel
    if kernel[:2] == b'\x1f\x8b':
        packing = 'gzip'
        try:
            image = zlib.decompressobj(31).decompress(kernel)
        except zlib.error as error:
            raise ImageError(f'the kernel does not inflate: {error}')
    elif kernel[:4] == LZ4_MAGIC:
        packing, image = 'lz4', lz4_open(kernel)[0]
    if image[56:60] != b'ARMd':
        raise ImageError('the kernel is not an arm64 Image packed in a way known here (plain, gzip, lz4)')
    return packing, image


def pack_kernel(packing: str, image: bytes, trees: bytes = b'') -> bytes:
    """IMAGE packed so, TREES behind it. (Those behind a plain kernel are found by a number in its header, behind a gzip
    one where it ends: so never plain with trees.)"""
    if packing == 'lz4' and not trees:
        return lz4_wrap(image)
    return gzip.compress(image, 6, mtime=0) + trees if packing or trees else image


def appended_trees(image: bytes) -> bytes:
    """The device trees behind the kernel of a boot image that has them nowhere else."""
    h = header_of(image)
    own = h['version'] >= 3 or h['dt_size'] or h['version'] == 2 and struct.unpack_from('<I', image, 1648)[0]
    return b'' if own else stock_dtbs(image)


class Parts(NamedTuple):
    kernel: bytes                  # as it is in the image: packed, the trees behind it, MediaTek's header before it
    ramdisk: bytes
    rest: bytes                    # what comes behind them, whole pages: second stage, recovery dtbo, dtb or table


def parts_of(image: bytes) -> Parts:
    """An image's parts; ImageError for one cut short."""
    h = header_of(image)

    def pages(n):
        return -(-n // h['page']) * h['page']
    ramdisk_at = h['page'] + pages(h['kernel_size'])
    rest_at = ramdisk_at + pages(h['ramdisk_size'])
    sizes = [h['dt_size']]
    if h['version'] < 3:
        sizes.append(struct.unpack_from('<I', image, 24)[0])
    if h['version'] in (1, 2):
        sizes.append(struct.unpack_from('<I', image, 1632)[0])
    if h['version'] == 2:
        sizes.append(struct.unpack_from('<I', image, 1648)[0])
    end = rest_at + sum(map(pages, sizes))
    if h['page'] not in PAGES or end - h['page'] >= len(image):
        raise ImageError('the image is cut short')
    return Parts(image[h['page']:h['page'] + h['kernel_size']], image[ramdisk_at:ramdisk_at + h['ramdisk_size']],
                 image[rest_at:end].ljust(end - rest_at, b'\0'))


def with_parts(image: bytes, kernel: bytes, ramdisk: bytes) -> bytes:
    """IMAGE with another kernel and RAM disk and everything else as it was -- header, addresses, command line, device
    trees: what the phone's bootloader is known to take."""
    h, old = header_of(image), parts_of(image)
    page, head = h['page'], bytearray(image[:h['page']])

    def pad(data):
        return data + b'\0' * (-len(data) % page)
    body = pad(kernel) + pad(ramdisk)
    if h['version'] >= 3:
        struct.pack_into('<II', head, 8, len(kernel), len(ramdisk))
        if h['version'] == 4:
            struct.pack_into('<I', head, 1580, 0)        # (the signature of the kernel that was there)
        return bytes(head) + body
    struct.pack_into('<I', head, 8, len(kernel))
    struct.pack_into('<I', head, 16, len(ramdisk))
    second = struct.unpack_from('<I', head, 24)[0]
    sizes = [second]
    if h['version'] in (1, 2):
        sizes.append(struct.unpack_from('<I', head, 1632)[0])
        if sizes[-1]:
            struct.pack_into('<Q', head, 1636, page + len(body) + len(pad(bytes(second))))
    if h['version'] == 2:
        sizes.append(struct.unpack_from('<I', head, 1648)[0])
    if h['dt_size']:
        sizes.append(h['dt_size'])
    sha, at = hashlib.sha1(), 0
    for part in (kernel, ramdisk):
        sha.update(part + struct.pack('<I', len(part)))
    for size in sizes:
        sha.update(old.rest[at:at + size] + struct.pack('<I', size))
        at += -(-size // page) * page
    head[576:608] = sha.digest().ljust(32, b'\0')
    return bytes(head) + body + old.rest


def os_version_of(release: str, patch: str) -> int:
    """The header's os_version, as mkbootimg packs it: Android A.B.C and its security patch level YYYY-MM.
    0 for what cannot be read."""
    numbers = [int(n) for n in re.findall(r'\d+', release or '')[:3]] + [0, 0, 0]
    level = re.match(r'(\d{4})-(\d{2})', patch or '')
    if not numbers[0] or not level:
        return 0
    a, b, c = (min(n, 127) for n in numbers[:3])
    year, month = int(level.group(1)) - 2000, int(level.group(2))
    return (a << 14 | b << 7 | c) << 11 | (year & 0x7f) << 4 | (month & 0xf)


def version_in(header: bytes) -> int:
    """The header version of a boot image. LK's images keep the size of their device tree table in that field, and are
    version 0 (OcLkLib)."""
    return 0 if lk.dt_size_of(header) else struct.unpack_from('<I', header, 40)[0]


def stock_os_version(boot_partition_start: bytes) -> int:
    """The os_version of the phone's own boot image (its first bytes), or 0."""
    if boot_partition_start[:8] != b'ANDROID!' or len(boot_partition_start) < 48:
        return 0
    version = version_in(boot_partition_start)
    return struct.unpack_from('<I', boot_partition_start, 16 if version >= 3 else 44)[0]


def stock_page(boot_partition_start: bytes) -> int | None:
    """The page size of the phone's own boot image (header 0 to 2), or None."""
    if boot_partition_start[:8] != b'ANDROID!' or len(boot_partition_start) < 44:
        return None
    if version_in(boot_partition_start) >= 3:
        return None
    page = struct.unpack_from('<I', boot_partition_start, 36)[0]
    return page if page in PAGES else None


def header_version(boot_partition_start: bytes) -> int | None:
    """The header version of a boot partition's first bytes (an image of the phone's own boot), or None."""
    if boot_partition_start[:8] != b'ANDROID!' or len(boot_partition_start) < 44:
        return None
    return version_in(boot_partition_start)


# --- the phone's own device trees ------------------------------------------------------------------
DTB_MAGIC = b'\xd0\x0d\xfe\xed'


def _dtbs_at(blob: bytes, at: int) -> bytes:
    """The device trees one after another from AT, each whole by its own totalsize."""
    out = bytearray()
    while at + 40 <= len(blob) and blob[at:at + 4] == DTB_MAGIC:
        size = struct.unpack_from('>I', blob, at + 4)[0]
        if size < 40 or at + size > len(blob):
            break
        out += blob[at:at + size]
        at += size
    return bytes(out)


def stock_dtbs(boot: bytes, vendor_boot: bytes = b'') -> bytes:
    """The device trees of a stock boot image: v2's dtb section; v0/v1's, appended to the kernel (gzip'd or raw); v3
    and v4 keep them in vendor_boot; the whole QCDT table of an LK phone's. b'' when there are none."""
    if boot[:8] != b'ANDROID!' or len(boot) < 1660:
        return b''
    kernel_size, _, ramdisk_size, _, second_size, _, _, page = struct.unpack_from('<8I', boot, 8)
    version, table_size = version_in(boot), lk.dt_size_of(boot)
    if version >= 3:
        if vendor_boot[:8] != b'VNDRBOOT' or len(vendor_boot) < 2112:
            return b''
        page = struct.unpack_from('<I', vendor_boot, 12)[0]
        vendor_ramdisk = struct.unpack_from('<I', vendor_boot, 24)[0]
        header_size, dtb_size = struct.unpack_from('<II', vendor_boot, 2096)
        at = -(-header_size // page) * page + -(-vendor_ramdisk // page) * page
        return _dtbs_at(vendor_boot[:at + dtb_size], at)
    if page not in (2048, 4096, 16384):
        return b''

    def pages(n):
        return -(-n // page) * page
    kernel_at = page
    if table_size:
        at = kernel_at + pages(kernel_size) + pages(ramdisk_size) + pages(second_size)
        table = boot[at:at + table_size]
        try:
            lk.qcdt_entries(table)
        except lk.LkError:
            return b''
        return table
    if version == 2:
        dtbo_size = struct.unpack_from('<I', boot, 1632)[0]
        dtb_size = struct.unpack_from('<I', boot, 1648)[0]
        at = kernel_at + pages(kernel_size) + pages(ramdisk_size) + pages(second_size) + pages(dtbo_size)
        if dtb_size:
            return _dtbs_at(boot[:at + dtb_size], at)
    kernel = lk.mtk_unwrap(boot[kernel_at:kernel_at + kernel_size])
    if kernel[:2] == b'\x1f\x8b':
        inflate = zlib.decompressobj(31)
        try:
            inflate.decompress(kernel)
        except zlib.error:
            return b''
        rest = inflate.unused_data
        return _dtbs_at(rest, rest.find(DTB_MAGIC)) if DTB_MAGIC in rest else b''
    if kernel[56:60] == b'ARMd':
        image_size = struct.unpack_from('<Q', kernel, 16)[0]
        at = kernel.find(DTB_MAGIC, min(image_size, len(kernel)) if image_size else 64)
        return _dtbs_at(kernel, at) if at >= 0 else b''
    return b''


# --- reading an image back -------------------------------------------------------------------------
def header_of(image: bytes) -> dict:
    """An Android boot image's header: version, page, sizes (dt_size: of LK's table), os_version and command line."""
    if image[:8] != b'ANDROID!' or len(image) < 1660:
        raise ImageError('not an Android boot image')
    version = version_in(image)
    if version >= 3:
        kernel, ramdisk, os_version, header_size = struct.unpack_from('<4I', image, 8)
        cmdline = image[44:44 + 1536]
        page = 4096
    else:
        kernel, _, ramdisk, _, _, _, _, page = struct.unpack_from('<8I', image, 8)
        os_version = struct.unpack_from('<I', image, 44)[0]
        cmdline = image[64:64 + 512]
    return {'version': version, 'page': page, 'kernel_size': kernel, 'ramdisk_size': ramdisk,
            'dt_size': lk.dt_size_of(image), 'os_version': os_version, 'cmdline': cmdline.split(b'\0', 1)[0].decode(errors='replace')}


def os_version_text(os_version: int) -> str:
    """os_version as Android A.B.C and its patch level YYYY-MM; '' for 0."""
    if not os_version:
        return ''
    version, level = os_version >> 11, os_version & 0x7ff
    return f'{version >> 14}.{version >> 7 & 0x7f}.{version & 0x7f}, patch {2000 + (level >> 4)}-{level & 0xf:02}'

