#!/usr/bin/env python3
"""Compare a stock boot backup with a composed dual (OpenPick) image, before any flash.

Read-only. The pair in one boot partition: OpenPick in front, the phone's Android kernel
byte for byte behind it, OpenDuet with Darwin's payload behind that. This prints what ABL
cares about -- header version/page/os_version unchanged and cmdline stock's plus any
darwin.pick= for OpenPick, kernel packing and size
against the partition, OpenPick's config, the Android kernel identical to stock, Darwin's
payload entries and arguments, the AVB footer (stock signed vs the pair's unsigned), and,
when given, vbmeta and the vbmeta_system it chains (verification flags, chain/hash
descriptors, the chain public key a signed boot footer would need) and vendor_boot
(kernel/ramdisk/dtb load addresses against the composed span) -- then verdict lines.

  python3 tools/verify-dual-install.py \
      --boot  ~/chenfeng-backup/Darwin-backup/chenfeng-boot_a-....img \
      --dual  tmp/chenfeng/dual.img \
      [--vbmeta vbmeta_a.img] [--vendor-boot vendor_boot_a.img]

Exit 1 only on a hard mismatch (header changed, no OpenPick, Android kernel not stock's,
Darwin not OpenDuet, image larger than the stock partition). The rest -- a signed stock
boot footer replaced by an unsigned one while vbmeta verification is on, a composed span
past the vendor ramdisk address, no androidboot.force_normal_boot signal for OpenPick to
tell a normal start from a recovery one -- is printed as VERDICT: what to settle, by a RAM
try (fastboot boot dual.img, darwin.pick=android then darwin.pick=darwin) before flashing.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
import zlib
from pathlib import Path

SLOT = 2 << 20


def mib(n: int) -> str:
    return f'{n} ({n / (1 << 20):.1f} MiB)'


def header(image: bytes) -> dict:
    if image[:8] != b'ANDROID!' or len(image) < 4096:
        raise ValueError('not a boot image')
    version = struct.unpack_from('<I', image, 40)[0]
    if version >= 3:
        kernel_size, ramdisk_size, os_version = struct.unpack_from('<3I', image, 8)
        return {'version': version, 'page': 4096, 'kernel_size': kernel_size,
                'ramdisk_size': ramdisk_size, 'os_version': os_version,
                'cmdline': image[44:44 + 1536].split(b'\0')[0].decode(errors='replace')}
    kernel_size, ramdisk_size = struct.unpack_from('<I', image, 8)[0], struct.unpack_from('<I', image, 16)[0]
    return {'version': version, 'page': struct.unpack_from('<I', image, 36)[0],
            'kernel_size': kernel_size, 'ramdisk_size': ramdisk_size,
            'os_version': struct.unpack_from('<I', image, 44)[0],
            'cmdline': image[64:64 + 512].split(b'\0')[0].decode(errors='replace')}


def kernel_of(image: bytes) -> bytes:
    h = header(image)
    return image[h['page']:h['page'] + h['kernel_size']]


def unpack(kernel: bytes) -> tuple[str, bytes]:
    if kernel[:2] == b'\x1f\x8b':
        return 'gzip', zlib.decompressobj(31).decompress(kernel)
    return '', kernel


def avb_footer(partition: bytes) -> dict | None:
    if len(partition) < 64 or partition[-64:-60] != b'AVBf':
        return None
    original, offset, size = struct.unpack_from('>QQQ', partition, len(partition) - 64 + 12)
    vbmeta = partition[offset:offset + size]
    info = {'original': original, 'algorithm': None, 'flags': None, 'descriptors': []}
    if vbmeta[:4] == b'AVB0' and len(vbmeta) >= 256:
        h = struct.Struct('>4sIIQQIQQQQQQQQQQQII47sx80x').unpack_from(vbmeta)
        info['algorithm'], info['flags'], info['rollback'] = h[5], h[17], h[16]
        auth, desc_off, desc_size = h[3], h[14], h[15]
        at, end = 256 + auth + desc_off, 256 + auth + desc_off + desc_size
        while at + 16 <= end and at + 16 <= len(vbmeta):
            tag, following = struct.unpack_from('>QQ', vbmeta, at)
            body = vbmeta[at + 16:at + 16 + following]
            if tag == 2 and len(body) >= 116:           # hash descriptor: name after the 60 reserved bytes
                name_len = struct.unpack_from('>I', body, 40)[0]
                info['descriptors'].append(('hash', body[116:116 + name_len].decode(errors='replace')))
            elif tag == 4 and len(body) >= 76:          # chain descriptor: name after the 64 reserved bytes
                name_len = struct.unpack_from('>I', body, 4)[0]
                info['descriptors'].append(('chain', body[76:76 + name_len].decode(errors='replace')))
            at += 16 + following
    return info


def payload_entries(darwin: bytes) -> dict[str, bytes]:
    entries = {}
    at = darwin.find(b'XNUP')
    if at < 0:
        return entries
    size = struct.unpack_from('<I', darwin, at + 4)[0]
    pos, end = at + 8, at + 8 + size
    while pos + 24 <= end:
        name, length = darwin[pos:pos + 16].rstrip(b'\0').decode(errors='replace'), \
            struct.unpack_from('<I', darwin, pos + 16)[0]
        if not name:
            break
        entries[name] = darwin[pos + 24:pos + 24 + length]
        pos += 24 + length + (-length % 16)
    return entries


def payload_lines(darwin: bytes) -> list[str]:
    entries = payload_entries(darwin)
    if not entries:
        return ['  payload: no XNUP container found']
    unpacked = {}
    at = darwin.find(b'XNUP')
    pos, end = at + 8, at + 8 + struct.unpack_from('<I', darwin, at + 4)[0]
    while pos + 24 <= end:
        name = darwin[pos:pos + 16].rstrip(b'\0').decode(errors='replace')
        length, reserved = struct.unpack_from('<2I', darwin, pos + 16)
        if not name:
            break
        unpacked[name] = reserved
        pos += 24 + length + (-length % 16)
    lines = []
    for name, data in entries.items():
        if name == 'cmdline':
            lines.append(f'  payload cmdline: {data.rstrip(bytes(1)).decode(errors="replace")}')
        elif unpacked.get(name):
            lines.append(f'  payload {name}: {mib(len(data))} LZ4-squeezed of {mib(unpacked[name])} '
                         '(the loader in the payload must inflate it: rebuilt from this tree)')
        else:
            lines.append(f'  payload {name}: {mib(len(data))}')
    return lines


def storage_hard(darwin: bytes) -> str | None:
    """Darwin on the flash (root_apfs=ufs_*/ufs_write=1) needs storage in the payload board data:
    loader.own.* for the loader, storage.* for the kernel, agreeing. Chenfeng dual 2026-12-20 had
    the board entry and storage wired in the EFI board file, yet the loader served no write."""
    entries = payload_entries(darwin)
    cmdline = entries.get('cmdline', b'').decode(errors='replace')
    if not any(a.startswith('root_apfs=ufs_') or a == 'ufs_write=1' for a in cmdline.split()):
        return None
    board = entries.get('board', b'').decode(errors='replace')
    lines = dict(line.split(' ', 1) for line in board.splitlines() if ' ' in line)
    need = ('loader.own.type', 'loader.own.unique', 'loader.own.first_lba', 'loader.own.last_lba',
            'loader.own.write_first', 'storage.first_lba', 'storage.blocks', 'storage.write_first')
    missing = [key for key in need if not lines.get(key)]
    if missing:
        return ('payload cmdline asks for Darwin on the flash but the board data carries no storage '
                f'({", ".join(missing)} missing): the loader serves no write, Darwin panics on its root')
    try:
        first, last = int(lines['loader.own.first_lba']), int(lines['loader.own.last_lba'])
        agree = (int(lines['storage.first_lba']) == first and int(lines['storage.blocks']) == last - first + 1
                 and lines['storage.write_first'] == lines['loader.own.write_first'] and 0 < first < last
                 and len(lines['loader.own.type']) == 32 and len(lines['loader.own.unique']) == 32)
    except ValueError:
        agree = False
    if not agree:
        return 'payload board data storage lines disagree (loader.own.* vs storage.*): no write will be served'
    return None


def vbmeta_info(partition: bytes) -> dict | None:
    """A vbmeta partition's struct (at its start): flags and its hash/chain descriptors by partition name."""
    if partition[:4] != b'AVB0' or len(partition) < 256:
        return None
    h = struct.Struct('>4sIIQQIQQQQQQQQQQQII47sx80x').unpack_from(partition)
    info = {'algorithm': h[5], 'flags': h[17], 'rollback': h[16], 'descriptors': [], 'chains': {}}
    auth, desc_off, desc_size = h[3], h[14], h[15]
    at, end = 256 + auth + desc_off, 256 + auth + desc_off + desc_size
    while at + 16 <= end and at + 16 <= len(partition):
        tag, following = struct.unpack_from('>QQ', partition, at)
        body = partition[at + 16:at + 16 + following]
        if tag == 2 and len(body) >= 116:
            name_len = struct.unpack_from('>I', body, 40)[0]
            info['descriptors'].append(('hash', body[116:116 + name_len].decode(errors='replace')))
        elif tag == 4 and len(body) >= 76:
            location, name_len, key_len = struct.unpack_from('>III', body)
            name = body[76:76 + name_len].decode(errors='replace')
            key = body[76 + name_len:76 + name_len + key_len]
            info['descriptors'].append(('chain', name))
            info['chains'][name] = {'rollback_location': location, 'key_len': key_len,
                                    'key_sha1': hashlib.sha1(key).hexdigest() if key else None}
        at += 16 + following
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--boot', required=True, type=Path)
    ap.add_argument('--dual', required=True, type=Path)
    ap.add_argument('--vbmeta', type=Path)
    ap.add_argument('--vbmeta-system', type=Path,
                    help='the chained vbmeta_system_<slot> backup: chenfeng plain pair still looped '
                         'with vbmeta_<slot> verification off, so both get backed up and disabled')
    ap.add_argument('--vendor-boot', type=Path)
    ap.add_argument('--flash', action='store_true',
                    help='the image is to be flashed: no darwin.pick baked in, OpenPick key signal present')
    a = ap.parse_args()
    stock, dual = a.boot.read_bytes(), a.dual.read_bytes()
    hard, verdict = [], []
    hs, hd = header(stock), header(dual)
    print(f'== stock boot: {mib(len(stock))}, header v{hs["version"]}, page {hs["page"]}, '
          f'os_version {hs["os_version"]:#x}, cmdline {hs["cmdline"]!r}')
    print(f'== dual image: {mib(len(dual))}, header v{hd["version"]}, page {hd["page"]}, '
          f'os_version {hd["os_version"]:#x}, cmdline {hd["cmdline"]!r}')
    for key in ('version', 'page', 'os_version'):
        if hs[key] != hd[key]:
            hard.append(f'header {key} changed: {hs[key]!r} -> {hd[key]!r}')
    # The one cmdline change that is the point: darwin.pick= rides the boot image's own command line,
    # where OpenPick reads it from the tree ABL hands it -- a RAM try's pick, not a flashed image's.
    picks = [word for word in hd['cmdline'].split() if word.startswith('darwin.pick=')]
    rest = ' '.join(word for word in hd['cmdline'].split() if not word.startswith('darwin.pick='))
    if rest != ' '.join(hs['cmdline'].split()):
        hard.append(f'header cmdline changed beyond a pick: {hs["cmdline"]!r} -> {hd["cmdline"]!r}')
    elif picks:
        line = (f'the cmdline carries {" ".join(picks)}: OpenPick starts that side from RAM; '
                'a flashed image wants no pick baked in -- recompose without darwin.pick=')
        (hard if a.flash else verdict).append(line)
    if len(dual) > len(stock):
        hard.append(f'dual image {mib(len(dual))} is larger than the boot partition {mib(len(stock))}')
    stock_packing, stock_kernel = unpack(kernel_of(stock))
    packing, whole = unpack(kernel_of(dual))
    print(f'  stock kernel: {mib(hs["kernel_size"])}, packing {stock_packing or "plain"}, '
          f'image_size {struct.unpack_from("<Q", stock_kernel, 16)[0]}')
    print(f'  dual kernel: {mib(hd["kernel_size"])}, packing {packing or "plain"}, '
          f'decompressed {mib(len(whole))}, image_size {struct.unpack_from("<Q", whole, 16)[0]}')
    if packing == 'gzip' and not stock_packing:
        verdict.append('the pair is gzip-packed where stock is plain: this ABL inflates it from RAM '
                       '(chenfeng dual both picks proven 2026-12-20) but the flashed pair looped to '
                       'fastboot the same evening with vbmeta verification disabled and the footer '
                       'rollback index preserved, and the plain pair looped the same way -- packing '
                       'is not the refusal; a chained vbmeta_system/recovery still verifying, or '
                       'slot-unbootable/misc state, is left standing; compose now '
                       'squeezes ramdisk/resident inside the payload and keeps the boot kernel plain, '
                       'so a gzip pair means even squeezed it did not fit: do not reflash unchanged')
    if whole[0x40:0x44] != b'OPCK':
        hard.append('dual kernel has no OpenPick config (OPCK) at 0x40')
        android = darwin = b''
    else:
        _, version, android_at, darwin_at, android_size = struct.unpack_from('<4sIQQQ', whole, 0x40)
        android, darwin = whole[android_at:android_at + android_size], whole[darwin_at:]
        print(f'  OpenPick v{version}: Android at {android_at:#x} ({mib(android_size)}), '
              f'Darwin at {darwin_at:#x} ({mib(len(darwin))})')
        keys = struct.unpack_from('<6Q', whole, 0x40 + struct.calcsize('<4sIQQQ')) if version >= 2 else (0,) * 6
        if version >= 2 and all(keys[:3]) and keys[3] < 8 and keys[4] and keys[5]:
            meaning = ('no key or volume down starts Darwin menu, volume up held after the logo starts Android'
                       if version == 3 else
                       'volume up held after the logo starts Darwin, anything else Android')
            print('  OpenPick keys: ' + ','.join(f'{k:#x}' for k in keys) + f' ({meaning})')
        elif a.flash:
            hard.append('no OpenPick key signal (config v2 pickerkeys): a flashed pair on a phone whose '
                        'recovery has its own partition would start one side forever -- recompose with '
                        '--arg darwin.keys=1')
        else:
            verdict.append('no OpenPick key signal: on a phone whose recovery has its own partition '
                           '(chenfeng) a flashed pair needs --arg darwin.keys=1, volume up held after '
                           'the logo for Darwin, anything else Android')
        if android_at % SLOT or darwin_at % SLOT:
            hard.append('Android/Darwin not 2 MiB aligned behind OpenPick')
        if android != stock_kernel:
            hard.append('the Android kernel in the pair is not the stock kernel byte for byte')
        else:
            print('  Android kernel: identical to stock')
        if darwin[56:60] != b'ARMd' or darwin[0x40:0x44] != b'ODCF':
            hard.append('what stands behind Android is not OpenDuet (ARMd/ODCF)')
        else:
            print(f'  Darwin: OpenDuet, image_size {struct.unpack_from("<Q", darwin, 16)[0]}')
            for line in payload_lines(darwin):
                print(line)
            storage = storage_hard(darwin)
            if storage:
                hard.append(storage)
            words = payload_entries(darwin).get('cmdline', b'').decode(errors='replace').split()
            cpus = next((int(w[5:]) for w in words if w.startswith('cpus=') and w[5:].isdigit()), 0)
            if cpus >= 2 and not any(w.startswith('bootcpu=') for w in words):
                verdict.append(f'payload cmdline gives cpus={cpus} but no bootcpu=: compose now adds '
                               f'bootcpu={cpus - 1} and the loader defaults to it, so the loader core '
                               'stays for adb, the ufs=2 block service and the kernel log; an image '
                               'composed before that ran the kernel on the loader core and panicked '
                               'with no log (chenfeng dual 2026-12-20) -- recompose')
    span = struct.unpack_from('<Q', whole, 16)[0]
    fs, fd = avb_footer(stock), avb_footer(dual)
    for name, f in (('stock', fs), ('dual', fd)):
        print(f'  AVB footer ({name}): ' + ('none' if not f else
              f'algorithm {f["algorithm"]} (0 = NONE, unsigned), rollback {f.get("rollback")}, flags {f["flags"]}, '
              f'descriptors {f["descriptors"]}'))
    if fs and fd and (fd.get('rollback') or 0) < (fs.get('rollback') or 0):
        hard.append(f"footer rollback index lowered: stock {fs.get('rollback')} -> dual "
                    f"{fd.get('rollback')}; anti-rollback can refuse a flashed image even with "
                    'vbmeta verification disabled -- recompose (compose preserves the stock index)')
    if fs and fs['algorithm'] and fd and not fd['algorithm']:
        verdict.append('stock boot footer is signed (algorithm '
                       f'{fs["algorithm"]}) and the pair\'s is unsigned: if vbmeta chains boot with '
                       'verification on, ABL refuses the pair flashed -- RAM boot bypasses that, a flash '
                       'does not; vbmeta verification off (or a signed footer) is a separate, deliberate step')
    if a.vbmeta:
        info = vbmeta_info(a.vbmeta.read_bytes())
        flags = info['flags'] if info else None
        print(f'== vbmeta: algorithm {info["algorithm"] if info else None}, rollback '
              f'{info["rollback"] if info else None}, flags {flags} (0 = verification enabled, '
              f'1 = hashtree off, 2 = verification off), descriptors {info["descriptors"] if info else None}')
        chained = [name for kind, name in info['descriptors'] if kind == 'chain'] if info else []
        boot_chain = info['chains'].get('boot') if info else None
        if boot_chain:
            print(f'  chain boot: rollback location {boot_chain["rollback_location"]}, public key '
                  f'{boot_chain["key_len"]} bytes sha1 {boot_chain["key_sha1"]}')
            verdict.append('vbmeta chains boot to this OEM key. On chenfeng (2026-12-20), rewriting '
                           'vbmeta_a with --disable-verity --disable-verification broke ABL '
                           'LoadImageAndAuth (Invalid Parameter) even for fastboot boot; restoring '
                           'stock vbmeta_a/vbmeta_system_a (flags=0) fixed both fastboot boot and '
                           'booting the flashed dual boot_a')
        if flags is not None and not flags & 2:
            verdict.append('vbmeta verification is enabled'
                           + (f' and chains {", ".join(chained)}' if chained else '')
                           + ': check whether your unlocked ABL already boots unsigned boot_<slot> '
                             'with stock vbmeta_<slot> BEFORE disabling verification. On chenfeng '
                             '(2026-12-20), fastboot --disable-verity --disable-verification flash '
                             'vbmeta_a caused ABL to reject every image (even fastboot boot) with '
                             'Invalid Parameter; plain stock vbmeta_a/vbmeta_system_a booted '
                             'dual-flash.img from boot_a')
        if 'vbmeta_system' in chained and not a.vbmeta_system:
            line = ('vbmeta chains vbmeta_system and no --vbmeta-system backup was given: back '
                    'vbmeta_system_<slot> up read-only before touching vbmeta partitions')
            verdict.append(line)
    if a.vbmeta_system:
        sinfo = vbmeta_info(a.vbmeta_system.read_bytes())
        sflags = sinfo['flags'] if sinfo else None
        print(f'== vbmeta_system: algorithm {sinfo["algorithm"] if sinfo else None}, rollback '
              f'{sinfo["rollback"] if sinfo else None}, flags {sflags}, '
              f'descriptors {sinfo["descriptors"] if sinfo else None}')
        if sinfo is None:
            hard.append('--vbmeta-system is not a vbmeta struct: wrong partition backup, do not flash it')
        elif not sflags & 2:
            verdict.append('vbmeta_system is stock (flags=0): leave it stock unless proven otherwise '
                           '(on chenfeng, plain stock vbmeta_a + vbmeta_system_a booted flashed '
                           'dual-flash.img cleanly)')
    if a.vendor_boot:
        vb = a.vendor_boot.read_bytes()
        kernel_addr, ramdisk_addr, dtb_addr = struct.unpack_from('<3I', vb, 8)[0], \
            struct.unpack_from('<I', vb, 16)[0], struct.unpack_from('<I', vb, 24)[0]
        room = ramdisk_addr - kernel_addr
        stock_span = struct.unpack_from('<Q', stock_kernel, 16)[0]
        print(f'== vendor_boot: kernel_addr {kernel_addr:#x}, ramdisk_addr {ramdisk_addr:#x} '
              f'(room {mib(room)}), dtb_addr {dtb_addr:#x}')
        print(f'  stock kernel image_size {mib(stock_span)} already reaches '
              f'{"past" if stock_span > room else "within"} the vendor ramdisk address: '
              'ABL places the ramdisk by image_size, not by that address alone')
        if span > room:
            verdict.append(f'composed span {mib(span)} reaches past the vendor ramdisk address '
                           f'(room {mib(room)}), as stock\'s own {mib(stock_span)} does: only a RAM try '
                           'with darwin.pick=android proves ABL moves the ramdisk clear of the pair')
    if not a.flash:
        verdict.append('a RAM try proves both sides (darwin.pick=android, then darwin.pick=darwin); the '
                       'flashed image is composed with no pick and --arg darwin.keys=1, verified --flash')
    for line in hard:
        print(f'HARD: {line}')
    for line in verdict:
        print(f'VERDICT: {line}')
    return 1 if hard else 0


if __name__ == '__main__':
    sys.exit(main())
