#!/usr/bin/env python3
"""Compare a stock recovery/boot backup with a packed install.img, before any reflash.

Read-only. Prints the deep diff ABL cares about -- header version/page/os_version/cmdline,
kernel size and packing (plain/gzip/lz4, decompressed arm64 header), ramdisk, dtb/dtbo
sections, AVB footer and hash descriptor (digest verified), and, when given, vbmeta_a
(flags, hash/chain descriptors for recovery) and vendor_boot_a (kernel/ramdisk/dtb load
addresses, vendor ramdisk and dtb sizes) -- then verdict lines naming what could make ABL
drop to fastboot instead of starting the image.

  python3 tools/verify-recovery-install.py \
      --recovery ~/chenfeng-backup/Darwin-backup/chenfeng-recovery_a-....img \
      --boot     ~/chenfeng-backup/Darwin-backup/chenfeng-boot_a-....img \
      --install  tmp/chenfeng/install.img \
      [--vbmeta vbmeta_a.img] [--vendor-boot vendor_boot_a.img]

vbmeta/vendor_boot copies (Android booted, root; read-only):
  adb shell su -c 'dd if=/dev/block/by-name/vbmeta_a of=/data/local/tmp/vbmeta_a.img bs=1048576'
  adb shell su -c 'dd if=/dev/block/by-name/vendor_boot_a of=/data/local/tmp/vendor_boot_a.img bs=1048576'
  adb pull /data/local/tmp/vbmeta_a.img /data/local/tmp/vendor_boot_a.img ~/chenfeng-backup/

Exit 1 only on a hard mismatch (header/os/cmdline changed, kernel does not decompress to
OpenDuet, AVB hash digest wrong, image larger than the stock partition). Warnings -- a
ramdisk-only GKI stock recovery, a dummy ramdisk, vbmeta verification still enabled with a
chain descriptor for recovery, a kernel span reaching the vendor ramdisk address -- are
printed as VERDICT lines and do not change the exit code: they are what to decide on.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import struct
import sys
import zlib
from pathlib import Path

LZ4_MAGIC = b'\x02\x21\x4c\x18'
DTB_MAGIC = b'\xd0\x0d\xfe\xed'


def mib(n: int) -> str:
    return f'{n} ({n / (1 << 20):.1f} MiB)'


def os_version_text(v: int) -> str:
    if not v:
        return 'none'
    version, level = v >> 11, v & 0x7ff
    return f'{version >> 14}.{version >> 7 & 0x7f}.{version & 0x7f}, patch {2000 + (level >> 4)}-{level & 0xf:02}'


# --- lz4 legacy (Image.lz4), decompress only -------------------------------------------------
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
            raise ValueError('lz4 match out of range')
        if back >= length:
            out += out[start:start + length]
        else:
            out += (bytes(out[start:]) * (length // back + 1))[:length]


def lz4_open(data: bytes) -> tuple[bytes, bytes]:
    at, out = 4, bytearray()
    while at + 4 < len(data) and data[at:at + 4] != DTB_MAGIC:
        size = struct.unpack_from('<I', data, at)[0]
        if size == 0 or at + 4 + size > len(data):
            break
        _lz4_block(data[at + 4:at + 4 + size], out)
        at += 4 + size
    return bytes(out), data[at:]


def unpack_kernel(kernel: bytes) -> tuple[str, bytes, bytes]:
    """(packing, decompressed image, bytes behind it) -- packing '', 'gzip' or 'lz4'."""
    if kernel[:2] == b'\x1f\x8b':
        inflate = zlib.decompressobj(31)
        return 'gzip', inflate.decompress(kernel), inflate.unused_data
    if kernel[:4] == LZ4_MAGIC:
        image, rest = lz4_open(kernel)
        return 'lz4', image, rest
    return '', kernel, b''


def kernel_lines(kernel: bytes) -> tuple[list[str], dict]:
    info: dict = {'packing': None, 'image_size': 0, 'duet': False, 'payload_args': ''}
    if not kernel:
        return ['kernel: none (0 bytes)'], info
    lines = [f'kernel: {mib(len(kernel))}, magic {kernel[:4]!r}']
    try:
        packing, image, rest = unpack_kernel(kernel)
    except Exception as error:  # noqa: BLE001 - reported, not raised
        lines.append(f'kernel does not decompress: {error}')
        info['packing'] = 'broken'
        return lines, info
    info['packing'] = packing or 'plain'
    lines.append(f'kernel packing: {info["packing"]}, decompressed {mib(len(image))}'
                 + (f', {len(rest)} bytes behind it (dtb magic there: {DTB_MAGIC in rest})' if rest else ''))
    if image[56:60] == b'ARMd':
        text_offset, image_size, flags = struct.unpack_from('<QQQ', image, 8)
        info['image_size'] = image_size
        lines.append(f'arm64 header: text_offset {text_offset:#x}, image_size {mib(image_size)}, flags {flags:#x}')
    else:
        lines.append('decompressed kernel: no arm64 ARMd header')
    if image[0x40:0x44] == b'ODCF':
        info['duet'] = True
        payload_at, base, room = struct.unpack_from('<QQQ', image, 0x48)
        lines.append(f'OpenDuet config: payload at +{payload_at:#x} to {base:#x} (room {mib(room)})')
        if image[payload_at:payload_at + 4] != b'XNUP':
            lines.append('  payload: no XNUP container where the config says')
            return lines, info
        at = payload_at + 8
        while at + 24 <= len(image):
            name, length, _ = struct.unpack_from('<16sII', image, at)
            name = name.rstrip(b'\0').decode(errors='replace')
            if not name:
                break
            at += 24
            data = image[at:at + length]
            if name == 'cmdline':
                info['payload_args'] = data.rstrip(b'\0').decode(errors='replace')
                lines.append(f'  payload cmdline: {info["payload_args"]}')
            else:
                lines.append(f'  payload {name}: {mib(length)}')
            at += length + (-length % 16)
    return lines, info


def ramdisk_kind(ramdisk: bytes) -> str:
    if not ramdisk:
        return 'none (0 bytes)'
    if ramdisk[:2] == b'\x1f\x8b':
        try:
            head = gzip.decompress(ramdisk[:1 << 20])[:6]
        except Exception:  # noqa: BLE001
            head = b''
        return f'gzip cpio ({head!r})' if head[:5] == b'07070' else 'gzip, not cpio at the head'
    if ramdisk[:4] == LZ4_MAGIC:
        return 'lz4 (cpio, presumably)'
    if ramdisk[:5] == b'07070':
        return 'plain cpio'
    return f'not a ramdisk ABL/Linux knows: {ramdisk[:16]!r}'


# --- Android boot image -----------------------------------------------------------------------
def boot_image(data: bytes, label: str) -> dict:
    out: dict = {'label': label, 'size': len(data), 'ok': False}
    print(f'\n== {label}: {mib(len(data))}')
    if data[:8] != b'ANDROID!' or len(data) < 1660:
        print('  not an Android boot image')
        return out
    version = struct.unpack_from('<I', data, 40)[0]
    if version >= 3:
        kernel_size, ramdisk_size, os_version, header_size = struct.unpack_from('<4I', data, 8)
        cmdline = data[44:44 + 1536].split(b'\0', 1)[0].decode(errors='replace')
        page = 4096
        signature = struct.unpack_from('<I', data, 1580)[0] if version == 4 else 0
        extra = f', header_size {header_size}, signature_size {signature}'
    else:
        kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second_size, _, tags_addr, page = \
            struct.unpack_from('<8I', data, 8)
        os_version = struct.unpack_from('<I', data, 44)[0]
        cmdline = data[64:64 + 512].split(b'\0', 1)[0].decode(errors='replace')
        extra = (f', kernel_addr {kernel_addr:#x}, ramdisk_addr {ramdisk_addr:#x}, second {second_size}, '
                 f'tags {tags_addr:#x}')
        if version in (1, 2):
            dtbo_size, dtbo_addr = struct.unpack_from('<IQ', data, 1632)
            extra += f', recovery_dtbo {dtbo_size} at {dtbo_addr:#x}'
        if version == 2:
            dtb_size, dtb_addr = struct.unpack_from('<IQ', data, 1648)
            extra += f', dtb {dtb_size} at {dtb_addr:#x}'
    print(f'  header v{version}, page {page}, os_version {os_version:#x} ({os_version_text(os_version)}){extra}')
    print(f'  cmdline: {cmdline!r}')

    def pages(n):
        return -(-n // page) * page
    kernel = data[page:page + kernel_size]
    ramdisk_at = page + pages(kernel_size)
    ramdisk = data[ramdisk_at:ramdisk_at + ramdisk_size]
    lines, kinfo = kernel_lines(kernel)
    for line in lines:
        print(f'  {line}')
    print(f'  ramdisk: {mib(ramdisk_size)}, {ramdisk_kind(ramdisk)}')
    out.update(ok=True, version=version, page=page, os_version=os_version, cmdline=cmdline,
               kernel_size=kernel_size, ramdisk_size=ramdisk_size, ramdisk=ramdisk, **kinfo)
    out['footer'] = avb_footer(data, label)
    return out


# --- AVB --------------------------------------------------------------------------------------
FOOTER = struct.Struct('>4sIIQQQ28x')
VBHEADER = struct.Struct('>4sIIQQIQQQQQQQQQQQII47sx80x')


def descriptors(vbmeta: bytes) -> list[tuple[int, bytes]]:
    h = VBHEADER.unpack_from(vbmeta)
    at = VBHEADER.size + h[3] + h[14]
    end = at + h[15]
    found = []
    while at + 16 <= end:
        tag, following = struct.unpack_from('>QQ', vbmeta, at)
        found.append((tag, vbmeta[at:at + 16 + following]))
        at += 16 + following
    return found


def hash_descriptor(body: bytes) -> dict:
    image_size, algorithm, name_len, salt_len, digest_len, flags = \
        struct.unpack_from('>Q32sIIII', body, 16)
    at = 16 + 8 + 32 + 16 + 60
    name = body[at:at + name_len].decode(errors='replace')
    salt = body[at + name_len:at + name_len + salt_len]
    digest = body[at + name_len + salt_len:at + name_len + salt_len + digest_len]
    return {'image_size': image_size, 'algorithm': algorithm.split(b'\0')[0].decode(errors='replace'),
            'name': name, 'salt': salt, 'digest': digest, 'flags': flags}


def describe_descriptors(vbmeta: bytes, image: bytes | None, indent: str) -> list[dict]:
    hashes = []
    for tag, body in descriptors(vbmeta):
        if tag == 0:
            key_len, value_len = struct.unpack_from('>QQ', body, 16)
            key = body[32:32 + key_len].decode(errors='replace')
            value = body[33 + key_len:33 + key_len + value_len].decode(errors='replace')
            print(f'{indent}property {key} = {value}')
        elif tag == 3:
            flags, length = struct.unpack_from('>II', body, 16)
            print(f'{indent}kernel cmdline (flags {flags}): {body[24:24 + length].decode(errors="replace")!r}')
        elif tag == 2:
            desc = hash_descriptor(body)
            hashes.append(desc)
            ok = ''
            if image is not None and desc['algorithm'] == 'sha256':
                ok = f', digest over the image: {"OK" if hashlib.sha256(desc["salt"] + image[:desc["image_size"]]).digest() == desc["digest"] else "MISMATCH"}'
            print(f'{indent}hash descriptor: partition {desc["name"]!r}, image_size {mib(desc["image_size"])}, '
                  f'{desc["algorithm"]}, flags {desc["flags"]}{ok}')
        elif tag == 4:
            location, name_len, key_len = struct.unpack_from('>III', body, 16)
            at = 16 + 12 + 60
            name = body[at:at + name_len].decode(errors='replace')
            print(f'{indent}chain descriptor: partition {name!r}, rollback location {location}, '
                  f'public key {key_len} bytes (the footer vbmeta must be signed with it if verification is on)')
            hashes.append({'chain': name})
        elif tag == 1:
            print(f'{indent}hashtree descriptor ({len(body)} bytes)')
        else:
            print(f'{indent}descriptor tag {tag} ({len(body)} bytes)')
    return hashes


def avb_footer(data: bytes, label: str) -> dict | None:
    if len(data) < 64 or data[-64:-60] != b'AVBf':
        print('  AVB footer: none')
        return None
    _, major, minor, original, offset, size = FOOTER.unpack(data[-64:])
    print(f'  AVB footer: version {major}.{minor}, original image {mib(original)}, '
          f'vbmeta at {offset} ({size} bytes)')
    vbmeta = data[offset:offset + size]
    if vbmeta[:4] != b'AVB0':
        print('  AVB footer: vbmeta struct not where the footer says')
        return {'broken': True}
    h = VBHEADER.unpack_from(vbmeta)
    print(f'  footer vbmeta: algorithm {h[5]} (0 = NONE, unsigned), rollback index {h[16]}, flags {h[17]}, '
          f'release {h[19].split(bytes(1))[0].decode(errors="replace")!r}')
    hashes = describe_descriptors(vbmeta, data, '    ')
    return {'original': original, 'offset': offset, 'size': size, 'algorithm': h[5],
            'rollback': h[16], 'flags': h[17], 'hashes': hashes}


def vbmeta_partition(data: bytes) -> dict:
    print(f'\n== vbmeta partition: {mib(len(data))}')
    if data[:4] != b'AVB0':
        print('  no AVB0 struct at the start')
        return {}
    h = VBHEADER.unpack_from(data)
    flags = h[17]
    print(f'  libavb {h[1]}.{h[2]}, algorithm {h[5]}, rollback index {h[16]}, flags {flags} '
          f'({"verification+verity DISABLED" if flags & 3 == 3 else "verification ENABLED" if not flags & 2 else "verity disabled, verification on"}), '
          f'release {h[19].split(bytes(1))[0].decode(errors="replace")!r}')
    hashes = describe_descriptors(data, None, '  ')
    return {'flags': flags, 'hashes': hashes}


def vendor_boot(data: bytes) -> dict:
    print(f'\n== vendor_boot partition: {mib(len(data))}')
    if data[:8] != b'VNDRBOOT' or len(data) < 2128:
        print('  not a vendor_boot image')
        return {}
    version, page, kernel_addr, ramdisk_addr, ramdisk_size = struct.unpack_from('<5I', data, 8)
    cmdline = data[28:28 + 2048].split(b'\0', 1)[0].decode(errors='replace')
    tags_addr, = struct.unpack_from('<I', data, 2076)
    name = data[2080:2096].split(b'\0')[0].decode(errors='replace')
    header_size, dtb_size = struct.unpack_from('<2I', data, 2096)
    dtb_addr, = struct.unpack_from('<Q', data, 2104)
    print(f'  header v{version}, page {page}, name {name!r}, header_size {header_size}')
    print(f'  kernel_addr {kernel_addr:#x}, ramdisk_addr {ramdisk_addr:#x} '
          f'(kernel room {mib(ramdisk_addr - kernel_addr)}), tags {tags_addr:#x}, dtb_addr {dtb_addr:#x}')
    print(f'  vendor ramdisk {mib(ramdisk_size)}, dtb {mib(dtb_size)}')
    print(f'  cmdline: {cmdline!r}')
    if version >= 4:
        table_size, entries, entry_size, bootconfig = struct.unpack_from('<4I', data, 2112)
        print(f'  ramdisk table: {entries} entries of {entry_size} bytes ({table_size} in all), '
              f'bootconfig {bootconfig} bytes')
    return {'kernel_addr': kernel_addr, 'ramdisk_addr': ramdisk_addr, 'dtb_addr': dtb_addr,
            'ramdisk_size': ramdisk_size, 'dtb_size': dtb_size}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--recovery', required=True, type=Path, help='stock recovery backup (OrangeFox, full partition)')
    ap.add_argument('--boot', required=True, type=Path, help='stock boot backup (full partition)')
    ap.add_argument('--install', required=True, type=Path, help='the packed install.img')
    ap.add_argument('--vbmeta', type=Path, help='vbmeta_a partition copy')
    ap.add_argument('--vendor-boot', type=Path, help='vendor_boot_a partition copy')
    a = ap.parse_args()

    stock = boot_image(a.recovery.read_bytes(), f'stock recovery ({a.recovery.name})')
    boot = boot_image(a.boot.read_bytes(), f'stock boot ({a.boot.name})')
    install_data = a.install.read_bytes()
    install = boot_image(install_data, f'install image ({a.install.name})')
    vbmeta = vbmeta_partition(a.vbmeta.read_bytes()) if a.vbmeta else {}
    vendor = vendor_boot(a.vendor_boot.read_bytes()) if a.vendor_boot else {}

    hard, verdicts = [], []
    if stock.get('ok') and install.get('ok'):
        for field in ('version', 'page', 'os_version', 'cmdline'):
            if stock[field] != install[field]:
                hard.append(f'header {field}: stock {stock[field]!r}, install {install[field]!r}')
        if install['size'] > stock['size']:
            hard.append(f'install image {mib(install["size"])} is larger than the stock partition {mib(stock["size"])}')
        if not install.get('duet'):
            hard.append('install kernel does not decompress to OpenDuet (no ODCF config)')
        if install.get('packing') == 'broken':
            hard.append('install kernel does not decompress')
        footer = install.get('footer') or {}
        for desc in footer.get('hashes', []):
            if 'digest' in desc and hashlib.sha256(
                    desc['salt'] + install_data[:desc['image_size']]).digest() != desc['digest']:
                hard.append(f'AVB hash descriptor for {desc["name"]!r}: digest does not match the image')
        if stock['kernel_size'] == 0:
            verdicts.append('stock recovery is ramdisk-only (GKI): ABL started it with boot\'s kernel. '
                            'This install image instead puts OpenDuet in the recovery kernel slot and a dummy '
                            'ramdisk behind it. If this ABL always takes the kernel from boot for a recovery '
                            'start, OpenDuet never runs: Linux boots with the dummy ramdisk, finds no init, and '
                            'the phone drops to fastboot with the misc recovery note still set -- exactly the '
                            '2026-12-20 loop. Whether ABL uses a recovery kernel when one is present is the '
                            'question this data cannot settle; do not reflash until it is settled another way '
                            '(a recovery image with the stock boot kernel and a marker ramdisk, or ABL source).')
        if install['ramdisk'][:5] == b'dummy':
            verdicts.append('install ramdisk is the 5-byte dummy: fine if OpenDuet runs, fatal if the stock '
                            'boot kernel runs instead (no init).')
        if boot.get('packing') and install.get('packing') and boot['packing'] != install['packing']:
            verdicts.append(f'kernel packing differs: boot {boot["packing"]}, install {install["packing"]} -- '
                            'ABL decompression by magic should not care, but it is a difference from stock.')
        if vendor and install.get('image_size'):
            room = vendor['ramdisk_addr'] - vendor['kernel_addr']
            if install['image_size'] > room:
                verdicts.append(f'OpenDuet+payload image_size {mib(install["image_size"])} reaches past the '
                                f'vendor ramdisk address (kernel room {mib(room)}): ABL loading the vendor '
                                'ramdisk could overwrite the payload before OpenDuet copies it.')
            else:
                verdicts.append(f'kernel span fits the vendor load addresses (image_size '
                                f'{mib(install["image_size"])} of {mib(room)} before the ramdisk address).')
        if vbmeta:
            chained = [h['chain'] for h in vbmeta.get('hashes', []) if 'chain' in h]
            hashed = [h['name'] for h in vbmeta.get('hashes', []) if 'name' in h]
            if vbmeta['flags'] & 2:
                verdicts.append('vbmeta verification is disabled (flags bit 1): AVB cannot be what refused '
                                'the image.')
            elif 'recovery' in chained:
                verdicts.append('vbmeta verification is ON and recovery is a chained partition: the unsigned '
                                'footer vbmeta in install.img would be refused. OrangeFox booting means either '
                                'its footer is signed with the chain key or the unlocked bootloader bypasses '
                                'this -- check the stock footer algorithm above.')
            elif 'recovery' in hashed:
                verdicts.append('vbmeta verification is ON and vbmeta holds a hash descriptor for recovery: '
                                'any modified recovery fails it unless the unlocked bootloader bypasses AVB.')
            else:
                verdicts.append('vbmeta verification is on, but vbmeta names no recovery descriptor: '
                                'recovery AVB is footer-only.')
        else:
            verdicts.append('no vbmeta copy given: AVB enforcement (flags, chain/hash descriptor for recovery) '
                            'is unknown -- pull vbmeta_a before deciding.')
        if not vendor:
            verdicts.append('no vendor_boot copy given: kernel/ramdisk/dtb load addresses and vendor ramdisk '
                            'size unknown -- pull vendor_boot_a before deciding.')
        args = install.get('payload_args', '')
        for wanted in ('dualboot=1', 'root_apfs=ufs_darwin', 'picker='):
            if wanted not in args:
                verdicts.append(f'payload cmdline has no {wanted}: check the EFI boot-args.')

    print('\n== verdict')
    for line in hard:
        print(f'  HARD MISMATCH: {line}')
    for line in verdicts:
        print(f'  - {line}')
    if not hard and not verdicts:
        print('  install image matches stock structure; nothing here explains an ABL refusal.')
    return 1 if hard else 0


if __name__ == '__main__':
    sys.exit(main())
