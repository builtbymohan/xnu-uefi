"""Darwin started from the phone itself. A phone cannot "fastboot boot" itself, and a DSU only swaps Android's system,
not its kernel: the image has to be in a partition the bootloader reads. This writes one, with root.

recovery  the phone's separate recovery partition, where it has one. Android starts as before; Darwin starts from the
          recovery keys; the stock recovery is put back from Android.
boot      the boot partition of the slot in use. Darwin then starts every time and Android does not, until a computer
          writes the copy back (fastboot flash boot COPY). Only with that copy off the phone.

dual      boot made to hold both (OcDualLib.py): Android starts as always, Darwin where recovery would.

once      boot written only until Darwin's loader runs: it puts back what was there (kept in logdump) before anything
          else, so the next restart is Android again (arch/arm64/boot/src/boot_once.c).

Nothing else is ever written (but that record in logdump), and no slot is switched. Before a write the partition is copied to Download and the copy
compared; after it the partition is read back, and the copy goes back if it is not what was written. Android must be
the one that runs, and the bootloader unlocked."""
from __future__ import annotations

import json
import re
import shlex
import struct
import zlib
from pathlib import Path

from . import OcBootImageLib, OcDualLib, OcLkLib, OcProfileLib
from .OcAdbLib import Device, DeviceError

TARGETS = ('recovery', 'boot')
BACKUPS = '/data/media/0/Download/Darwin-backup'
BY_NAME = '/dev/block/by-name'
# the record the loader reads (arch/arm64/boot/src/conventions.h: BOOT_ONCE_*)
ONCE_AT = 32 << 20
ONCE_MAGIC = b'KRESTOR1'
ONCE_MOST = 28 << 20


def quoted(path) -> str:
    return shlex.quote(str(path))


def done(device: Device, command: str, timeout: int = 600) -> str:
    """COMMAND run as root, its output; a DeviceError unless it ended with 0."""
    out = device.su(f'{{ {command}; }} 2>&1; echo "exit=$?"', timeout)
    match = re.search(r'exit=(\d+)\s*$', out)
    if not match or match.group(1) != '0':
        raise DeviceError(f'{command.split()[0]} failed: {out[-300:].strip()}')
    return out[:match.start()]


def digest(device: Device, command: str) -> str:
    out = done(device, command).split()
    if not out or not re.fullmatch(r'[0-9a-f]{64}', out[0]):
        raise DeviceError('a checksum could not be made (sha256sum)')
    return out[0]


def sha256(device: Device, path, size: int | None = None) -> str:
    if size is None:
        return digest(device, f'sha256sum {quoted(path)}')
    return digest(device, f'head -c {size} {quoted(path)} | sha256sum')


def unlocked(device: Device) -> bool:
    """What the bootloader told the kernel outweighs Android's properties, which root modules rewrite to pass integrity
    checks (as OcProfileLib reads a dump). The properties only when the bootloader said nothing."""
    said = device.su('cat /proc/device-tree/chosen/bootargs /proc/bootconfig 2>/dev/null')
    state = re.search(r'androidboot\.vbmeta\.device_state\s*=\s*"?(\w+)', said)
    if state:
        return state.group(1) == 'unlocked'
    state = re.search(r'androidboot\.verifiedbootstate\s*=\s*"?(\w+)', said)
    if state:
        return state.group(1) == 'orange'
    locked = device.su('getprop ro.boot.flash.locked').strip()
    # (older bootloaders say nothing at all; a custom recovery that runs is then the answer)
    return locked == '0' or not locked and device.runs_unsigned


def partition(device: Device, target: str) -> str | None:
    """TARGET's block device, the slot in use where there are two; None when the phone has no such partition."""
    if target not in TARGETS:
        raise DeviceError(f'only {" or ".join(TARGETS)} can be written')
    slot = device.su('getprop ro.boot.slot_suffix').strip()
    return by_name(device, (target + slot, target))


def by_name(device: Device, wanted: tuple[str, ...]) -> str | None:
    """The block device of the first of WANTED the phone has. (Recoveries of phones from before Android 10 or so have their
    partitions' names elsewhere than in BY_NAME.)"""
    listed = device.su(f'ls -d {BY_NAME}/* 2>/dev/null').split() or \
        device.su('ls -d /dev/block/bootdevice/by-name/* /dev/block/platform/*/by-name/* '
                  '/dev/block/platform/*/*/by-name/* 2>/dev/null').split()
    paths = {path.rsplit('/', 1)[-1]: path for path in reversed(listed)}
    # (an older Samsung's are in capitals)
    paths = {name.lower(): path for name, path in paths.items()} | paths
    return next((paths[name] for name in wanted if name in paths), None)


def targets(device: Device) -> list[str]:
    return [target for target in TARGETS if partition(device, target)]


def ready(device: Device, target: str) -> str:
    if not device.has_root():
        raise DeviceError('root is needed')
    if not unlocked(device):
        raise DeviceError('the bootloader is locked: a written partition would stop the phone from starting. Unlock it '
                          'first')
    block = partition(device, target)
    if block is None:
        raise DeviceError(f'this phone has no separate {target} partition')
    return block


def phone_names(device: Device) -> set[str]:
    """What this phone is called, in lower case. No name that other phones have too (OcProfileLib.SHARED): an image of another
    phone must not pass for this one's."""
    props = device.props()
    board = props.get('ro.product.board', '').strip()
    return {name.lower() for name in OcProfileLib.names_of(props)
            + ([board] if board and not OcProfileLib.SHARED.fullmatch(board) else [])}


def record_of(device: Device, folder: str, block: str) -> dict:
    out = device.su(f'cat {quoted(folder + "/" + Path(block).name + ".json")} 2>/dev/null')
    try:
        record = json.loads(out)
    except ValueError:
        return {}
    return record if isinstance(record, dict) else {}


def keep_record(device: Device, folder: str, block: str, record: dict):
    path = folder + '/' + Path(block).name + '.json'
    done(device, f'printf %s {shlex.quote(json.dumps(record))} > {quoted(path)}')


def backup(device: Device, target: str, folder: str = BACKUPS, say=print) -> dict:
    """The copy of TARGET as the phone came with it: made now, or the one made before the last write when the partition
    still holds what was written. {file, original, written}"""
    block = ready(device, target)
    say(f'  checksumming {Path(block).name} as it is now')
    current = sha256(device, block)
    record = record_of(device, folder, block)
    # (boot may also hold the pair of Android and Darwin that a computer wrote: then its copy is the one before it)
    if record.get('file') and (current in (record.get('original'), record.get('written')) or has_dual(device, block)) \
            and sha256(device, record['file']) == record['original']:
        say(f'  the copy of {Path(block).name} is there: {record["file"]}')
        return record
    done(device, f'mkdir -p {quoted(folder)}')
    codename = device.su('getprop ro.product.device').strip() or 'phone'
    file = f'{folder}/{re.sub(r"[^A-Za-z0-9_.-]", "_", codename)}-{Path(block).name}-{current[:12]}.img'
    say(f'  copying {Path(block).name} to {file}')
    done(device, f'dd if={quoted(block)} of={quoted(file)} bs=1048576 && sync')
    say('  verifying the copy')
    if sha256(device, file) != current:
        raise DeviceError('the copy is not the same as the partition: nothing was written')
    record = {'file': file, 'original': current, 'written': ''}
    keep_record(device, folder, block, record)
    return record


def write(device: Device, file: str, block: str, say=print) -> bool:
    size = int(done(device, f'wc -c < {quoted(file)}').strip())
    say(f'  dd into {Path(block).name} ({size >> 20} MiB), then sync')
    done(device, f'dd if={quoted(file)} of={quoted(block)} bs=1048576 conv=notrunc && sync')
    say(f'  reading {Path(block).name} back and checksumming it')
    return sha256(device, block, size) == sha256(device, file)


def check_image(device: Device, image: str, products: list[str], block: str) -> int:
    """IMAGE is a boot image, made for this phone, and fits in BLOCK: its size."""
    if device.su(f'head -c 8 {quoted(image)}') != 'ANDROID!':
        raise DeviceError(f'{image}: not a boot image')
    names = phone_names(device)
    if not names & {p.lower() for p in products}:
        raise DeviceError(f'the image was made for {", ".join(products) or "no phone it names"}, this one is '
                          f'{", ".join(sorted(names)) or "a phone with no name of its own"}: not written')
    size = int(done(device, f'wc -c < {quoted(image)}').strip())
    room = int(done(device, f'blockdev --getsize64 {quoted(block)}').strip())
    if size > room:
        raise DeviceError(f'the image is {size >> 20} MiB, {Path(block).name} takes {room >> 20} MiB')
    return size


def header_version(device: Device, file: str) -> int:
    said = device.su(f'od -An -tu4 -j40 -N4 {quoted(file)}').split()
    return int(said[0]) if said and said[0].isdigit() else 0


def starts_from_boot(device: Device, image: str, block: str, target: str = 'boot'):
    """A phone whose boot is of header version 3 or 4 does not start an older one from it: OpenDuet's image (version 1)
    written there left a POCO X5 Pro in fastboot. From RAM it starts; from boot only the pair does (opencore dual).
    Recovery is the same (chenfeng, 2026-12-20: the RAM image in recovery_a, ABL dropped to fastboot every start and
    marked the slot unbootable) -- there the image must be packed in the stock recovery's place (for_place)."""
    if header_version(device, block) in (3, 4) and header_version(device, image) < 3:
        raise DeviceError(f'this phone does not start Darwin\'s image from {target} (it would stay in fastboot): '
                          + ('put Darwin beside Android instead ("Put Darwin on the volume key", opencore dual)'
                             if target == 'boot' else
                             'the image must be packed in the stock recovery\'s own format, not the RAM one'))


def put(device: Device, file: str, block: str, record: dict, folder: str, say):
    """FILE into BLOCK, whose copy RECORD names: read back, and the copy back if it is not what was written."""
    say('  checksumming the image')
    record['written'] = sha256(device, file)
    # (the record first: a write that is cut short is still known to be ours)
    keep_record(device, folder, block, record)
    ok = False
    try:
        ok = write(device, file, block, say)
    finally:
        if not ok:
            say('  not what was written: putting the copy back')
            if not write(device, record['file'], block, say):
                raise DeviceError(f'THE COPY DID NOT GO BACK. Do not restart the phone. Write it from a computer: '
                                  f'{record["file"]}')
    if not ok:
        raise DeviceError(f'{Path(block).name} did not take the image; it is as it was')
    # (the whole of it from here on: what the next backup compares with)
    record['written'] = sha256(device, block)
    keep_record(device, folder, block, record)


def once(device: Device, image: Path, products: list[str], copied: bool = False, folder: str = BACKUPS, say=print):
    """The boot partition set to start Darwin one time. The next restart starts Darwin; its loader writes back what was
    there before it does anything else. IMAGE is a file of ours (read here)."""
    block = ready(device, 'boot')
    check_image(device, str(image), products, block)
    starts_from_boot(device, str(image), block)
    data = image.read_bytes()
    # (a loader without this would leave Android's boot partition overwritten)
    if b'boot-once: ' not in data:
        raise DeviceError('the loader in this build cannot put the boot partition back: build it again with this app')
    logdump = f'{BY_NAME}/logdump'
    if 'logdump' not in device.su(f'ls {BY_NAME}').split():
        raise DeviceError('this phone has no logdump partition: "once" cannot be done here')
    length = (len(data) + 4095) // 4096 * 4096
    room = int(done(device, f'blockdev --getsize64 {quoted(logdump)}').strip())
    if length > ONCE_MOST or room < ONCE_AT + 4096 + length:
        raise DeviceError(f'the image is too large for "once" ({length >> 20} MiB)')
    if not copied:
        raise DeviceError('"once" writes boot: if Darwin\'s loader does not run, only a computer brings Android back. '
                          'Make the copy (opencore backup --target boot), take it off the phone, then say you have '
                          '(--i-have-a-copy)')
    record = backup(device, 'boot', folder, say)
    if sha256(device, block) != record['original']:
        raise DeviceError('boot is not as the phone came with it: "Put the stock partitions back" first')
    original = device.su_bytes(f'head -c {length} {quoted(block)}')
    if len(original) != length or original[:8] != b'ANDROID!':
        raise DeviceError('the start of boot could not be read')
    padded = data.ljust(length, b'\0')
    head = struct.pack('<8sQII16s', ONCE_MAGIC, length, zlib.crc32(padded), zlib.crc32(original),
                       Path(block).name.encode())
    head += struct.pack('<I', zlib.crc32(head))
    note, written = image.with_name('once.bin'), image.with_name('once.img')
    note.write_bytes(head.ljust(4096, b'\0') + original)
    written.write_bytes(padded)
    say('  the way back kept in logdump')
    seek = ONCE_AT // 4096
    staged_note, staged_written = device.stage(note, say), device.stage(written, say)
    done(device, f'dd if={quoted(staged_note)} of={quoted(logdump)} bs=4096 seek={seek} conv=notrunc && sync')
    kept = digest(device, f'dd if={quoted(logdump)} bs=4096 skip={seek} count={1 + length // 4096} 2>/dev/null | '
                          'sha256sum')
    if kept != sha256(device, staged_note):
        raise DeviceError('logdump did not keep the copy: boot was not written')
    say(f'  writing the start of {Path(block).name} ({length >> 20} MiB)')
    put(device, staged_written, block, record, folder, say)
    say('  ready. The next restart starts Darwin; the one after it is Android again')


def normal_start_is_marked(device: Device) -> bool:
    """The bootloader marks a start of Android with an argument the picker reads (OpenPick.S)."""
    return 'androidboot.force_normal_boot=1' in device.su('cat /proc/device-tree/chosen/bootargs 2>/dev/null')


def has_dual(device: Device, block: str) -> bool:
    # (the kernel's first bytes: a page in, 4096 with header 3 and 4; packed with gzip it is opened)
    start = device.su_bytes(f'head -c 65536 {quoted(block)}')
    if start[:8] != b'ANDROID!':
        return False
    page = 4096 if OcBootImageLib.version_in(start) >= 3 else struct.unpack_from('<I', start, 36)[0]
    kernel = OcLkLib.mtk_unwrap(start[page:])
    if kernel[:2] == b'\x1f\x8b':
        try:
            kernel = zlib.decompressobj(31).decompress(kernel, 4096)
        except zlib.error:
            return False
    elif kernel[:4] == OcBootImageLib.LZ4_MAGIC:
        # (OpenPick in an lz4 that is not made smaller stands there as it is, behind the block's length)
        at = kernel.find(OcDualLib.MARK, 0, 1 << 16)
        return at >= 0x40 and kernel[at - 8:at - 4] == b'ARMd'
    return kernel[0x40:0x44] == OcDualLib.MARK


def dual(device: Device, pick: bytes, darwin: bytes, products: list[str], work: Path, copied: bool = False,
         folder: str = BACKUPS, say=print):
    """boot made to start Android as always and Darwin where recovery would. DARWIN: OpenDuet with its payload."""
    block = ready(device, 'boot')
    names = phone_names(device)
    if not names & {p.lower() for p in products}:
        raise DeviceError(f'Darwin was built for {", ".join(products) or "no phone it names"}, this one is '
                          f'{", ".join(sorted(names)) or "a phone with no name of its own"}: not written')
    if partition(device, 'recovery'):
        raise DeviceError('this phone has a recovery partition of its own: install there (--target recovery)')
    if not normal_start_is_marked(device):
        raise DeviceError('this bootloader does not mark a normal start (androidboot.force_normal_boot=1): Darwin and '
                          'Android cannot be told apart here')
    # (the loader clears the "start recovery" note Android leaves there; without it every start would be Darwin)
    if 'misc' not in device.su(f'ls {BY_NAME}').split():
        raise DeviceError('this phone has no misc partition')
    if b'recovery note' not in darwin:
        raise DeviceError('the loader in this build is an older one: build it again with this app')
    if not copied:
        raise DeviceError('this writes boot: if the phone then does not start, only a computer brings it back. Make '
                          'the copy (opencore backup --target boot), take it off the phone, then say you have '
                          '(--i-have-a-copy)')
    record = backup(device, 'boot', folder, say)
    head = device.su_bytes(f'head -c 4096 {quoted(record["file"])}')
    try:
        stock = device.su_bytes(f'head -c {OcDualLib.used(head)} {quoted(record["file"])}')
        image = OcDualLib.compose(pick, stock, darwin)
    except OcDualLib.DualError as error:
        raise DeviceError(str(error))
    file = work / 'dual.img'
    file.write_bytes(image)
    room = int(done(device, f'blockdev --getsize64 {quoted(block)}').strip())
    if len(image) > room:
        raise DeviceError(f'Android and Darwin together are {len(image) >> 20} MiB, {Path(block).name} takes '
                          f'{room >> 20} MiB')
    say(f'  writing {Path(block).name} ({len(image) >> 20} MiB): Android\'s kernel and ramdisk as they were, Darwin beside')
    put(device, device.stage(file, say), block, record, folder, say)
    file.unlink()
    say('  written. The phone starts Android as before. For Darwin: power it off, then hold volume up + power')


def boot_state(device: Device, folder: str = BACKUPS) -> dict:
    """What boot holds: 'dual' (Android and Darwin), 'alone' (Darwin written over Android's), 'plain' (Android's, or
    anything else this did not write); and the copy of what was there before."""
    block = ready(device, 'boot')
    record = record_of(device, folder, block)
    state = 'plain'
    if has_dual(device, block):
        state = 'dual'
    elif record.get('written') and record['written'] != record.get('original') \
            and sha256(device, block) == record['written']:
        state = 'alone'
    return {'boot': state, 'copy': record.get('file', '')}


def darwin_reboot(device: Device, copied: bool = False, folder: str = BACKUPS, say=print):
    """Restart into Darwin, from what boot holds."""
    found = boot_state(device, folder)
    if found['boot'] == 'plain':
        raise DeviceError('Darwin is not in boot yet: install it first ("Put Darwin on the volume key")')
    if found['boot'] == 'alone' and not copied:
        raise DeviceError('boot holds Darwin alone: after a restart Android does not start until a computer writes '
                          f'{Path(found["copy"]).name} back. With that file on a computer: --i-have-a-copy')
    say('  restarting into Darwin')
    device.su('reboot recovery' if found['boot'] == 'dual' else 'reboot')


def install(device: Device, image: str, products: list[str], target: str, copied: bool = False,
            folder: str = BACKUPS, say=print):
    """IMAGE (made for PRODUCTS) into TARGET."""
    block = ready(device, target)
    if Path(image).is_file():
        image = device.stage(Path(image), say)   # made here; the phone's shell needs its own path for it
    say(f'  checking the image is for this phone and fits in {Path(block).name}')
    size = check_image(device, image, products, block)
    starts_from_boot(device, image, block, target)
    if target == 'boot' and not copied:
        raise DeviceError('writing boot: Android will not start until a computer writes the copy back. Make the copy '
                          '(opencore backup --target boot), take it off the phone, then say you have (--i-have-a-copy)')
    record = backup(device, target, folder, say)
    say(f'  writing {Path(block).name} ({size >> 20} MiB)')
    put(device, image, block, record, folder, say)
    if target == 'recovery':
        say('  written. Android starts as before. For Darwin: power the phone off, then hold volume up + power')
    else:
        say('  written. The phone now starts Darwin. For Android again, from a computer: hold volume down + power, '
            f'then fastboot flash boot {Path(record["file"]).name}')


def restore(device: Device, folder: str = BACKUPS, say=print):
    """Every partition that was written gets its copy back."""
    restored = 0
    for target in TARGETS:
        block = partition(device, target)
        if block is None:
            continue
        record = record_of(device, folder, block)
        if not record.get('written'):
            continue
        ready(device, target)
        if sha256(device, block) not in (record['written'], record['original']):
            say(f'  {Path(block).name} has changed since Darwin wrote it (an update, or another kernel): left alone. '
                f'The copy from before is {record["file"]}')
            continue
        if sha256(device, record['file']) != record['original']:
            raise DeviceError(f'{record["file"]} is not the copy that was made any more: not written')
        say(f'  putting {Path(block).name} back from {record["file"]}')
        if not write(device, record['file'], block, say):
            raise DeviceError(f'{Path(block).name} did not take it. Write {record["file"]} from a computer')
        record['written'] = ''
        keep_record(device, folder, block, record)
        restored += 1
    say(f'  {restored} partitions put back' if restored else '  nothing was written by Darwin: nothing to put back')
