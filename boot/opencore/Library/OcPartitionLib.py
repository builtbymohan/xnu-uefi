"""The phone's partitions, seen from the phone itself with root: all of them to look at, and the room behind userdata to
share out.

A wrong partition table stops a phone from starting, so the rules are narrow:

  - only partitions that begin after userdata ends can be removed or made: room someone took from userdata on purpose
    (a "darwin" partition, say). Everything of Android's and of the maker's comes before it and is never touched;
  - userdata is not grown or shrunk (that erases it): room given back by removing a partition stays free for another.
    The one exception is asked for by name (--shrink-userdata with --make): userdata, where it is the last
    partition on its disk, gives up its tail to the new partition in the same table write. That erases Android's
    data (its filesystem and FBE metadata no longer match): the phone must be restarted into recovery and data
    formatted before Android is used again. Nothing before userdata is touched either way;
  - both copies of the table are checked before, written backup first, and read back; the table as it was is kept in
    Download (the form "fastboot flash partition:N FILE" takes);
  - a removed partition's bytes are not erased: the table put back brings it back.

The kernel keeps the table it started with: what is changed is seen after a restart.
"""
from __future__ import annotations

import re
import shlex
import struct
import uuid
import zlib
from pathlib import Path

from .OcAdbLib import Device, DeviceError
from .OcInstallLib import BACKUPS, BY_NAME, done, quoted, unlocked

HEADER = struct.Struct('<8sIIIIQQQQ16sQIII')        # a GPT header's 92 bytes
ENTRY = struct.Struct('<16s16sQQQ72s')              # an entry's 128
LINUX_DATA = uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4')
NAME = re.compile(r'[a-z][a-z0-9_]{0,30}')
ALIGN = 1 << 20


class Table:
    """One disk's GPT: its bytes as read, and its entries."""

    def __init__(self, disk: str, sector: int, last: int, mbr: bytes, header: bytes, entries: bytes,
                 backup_header: bytes, backup_entries: bytes):
        self.disk, self.sector, self.last = disk, sector, last
        self.mbr, self.header, self.entries = mbr, header, bytearray(entries)
        self.backup_header, self.backup_entries = backup_header, backup_entries
        primary, backup = self.checked(header, 1), self.checked(backup_header, last)
        _, _, _, _, _, _, self.backup_at, self.first_usable, self.last_usable, _, self.entries_at, self.count, \
            self.entry_size, _ = primary
        self.backup_entries_at = backup[10]
        if self.entry_size != 128 or primary[11:13] != backup[11:13] or primary[9] != backup[9]:
            raise DeviceError(f'{disk}: the two copies of the partition table do not match: nothing is changed')
        size = self.count * self.entry_size
        if zlib.crc32(entries[:size]) != primary[13] or zlib.crc32(backup_entries[:size]) != backup[13] \
                or entries[:size] != backup_entries[:size]:
            raise DeviceError(f'{disk}: the partition table\'s entries are not sound: nothing is changed')

    def checked(self, header: bytes, at: int) -> tuple:
        fields = HEADER.unpack_from(header)
        size = fields[2]
        if fields[0] != b'EFI PART' or not 92 <= size <= len(header) or fields[5] != at \
                or zlib.crc32(header[:16] + b'\0\0\0\0' + header[20:size]) != fields[3]:
            raise DeviceError(f'{self.disk}: no sound partition table at block {at}: nothing is changed')
        return fields

    def partitions(self) -> list[dict]:
        found = []
        for number in range(self.count):
            kind, unique, first, last, attributes, raw = ENTRY.unpack_from(self.entries, number * 128)
            if kind == bytes(16):
                continue
            found.append({'number': number + 1, 'name': raw.decode('utf-16-le').split('\0')[0], 'first': first,
                          'last': last})
        return sorted(found, key=lambda p: p['first'])

    def sealed(self, header: bytes) -> bytes:
        """HEADER with the entries' CRC and its own made again."""
        size = HEADER.unpack_from(header)[2]
        out = bytearray(header)
        struct.pack_into('<I', out, 88, zlib.crc32(bytes(self.entries[:self.count * 128])))
        struct.pack_into('<I', out, 16, 0)
        struct.pack_into('<I', out, 16, zlib.crc32(bytes(out[:size])))
        return bytes(out)

    def both(self) -> bytes:
        """The table as one file: protective MBR, header, entries, the backup's entries, the backup's header."""
        return self.mbr + self.header + bytes(self.entries) + self.backup_entries + self.backup_header


def read(device: Device, disk: str, sector: int, at: int, blocks: int) -> bytes:
    data = device.su_bytes(f'dd if={quoted(disk)} bs={sector} skip={at} count={blocks} 2>/dev/null')
    if len(data) != blocks * sector:
        raise DeviceError(f'{disk} could not be read')
    return data


def table_of(device: Device) -> tuple[Table, dict]:
    """The table of the disk that holds userdata, and userdata's own entry."""
    if not device.has_root():
        raise DeviceError('root is needed')
    block = done(device, f'readlink -f {BY_NAME}/userdata').strip()
    match = re.fullmatch(r'(/dev/block/(?:sd[a-z]|mmcblk\d+|vd[a-z]))p?\d+', block)
    if not match:
        raise DeviceError(f'userdata is not on a disk this can read: {block or "not found"}')
    disk = match.group(1)
    sector = int(done(device, f'blockdev --getss {quoted(disk)}').strip())
    if sector not in (512, 4096):
        raise DeviceError(f'{disk}: blocks of {sector} bytes')
    last = int(done(device, f'blockdev --getsize64 {quoted(disk)}').strip()) // sector - 1
    start = read(device, disk, sector, 0, 2)
    header = start[sector:]
    entries_at, count = HEADER.unpack_from(header)[10], HEADER.unpack_from(header)[11]
    blocks = (count * 128 + sector - 1) // sector
    if header[:8] != b'EFI PART' or not 0 < count <= 1024:
        raise DeviceError(f'{disk}: no partition table: nothing is changed')
    backup_header = read(device, disk, sector, HEADER.unpack_from(header)[6], 1)
    table = Table(disk, sector, last, start[:sector], header, read(device, disk, sector, entries_at, blocks),
                  backup_header, read(device, disk, sector, HEADER.unpack_from(backup_header)[10], blocks))
    userdata = next((p for p in table.partitions() if p['name'] == 'userdata'), None)
    if userdata is None:
        raise DeviceError(f'{disk}: no userdata in its table')
    return table, userdata


def free_behind(table: Table, userdata: dict) -> list[tuple[int, int]]:
    """(first, last) block of each stretch of free room behind userdata, 1 MiB aligned."""
    step = ALIGN // table.sector
    at = userdata['last'] + 1
    found = []
    for p in [*(p for p in table.partitions() if p['first'] > userdata['last']),
              {'first': table.last_usable + 1, 'last': table.last_usable + 1}]:
        first, last = (at + step - 1) // step * step, p['first'] - 1
        if last - first + 1 >= step:
            found.append((first, first + (last - first + 1) // step * step - 1))
        at = max(at, p['last'] + 1)
    return found


def listing(device: Device) -> dict:
    table, userdata = table_of(device)

    def mib(first, last):
        return (last - first + 1) * table.sector >> 20
    return {'disk': table.disk, 'sector': table.sector,
            'partitions': [{'number': p['number'], 'name': p['name'], 'mib': mib(p['first'], p['last']),
                            'first': p['first'], 'last': p['last'],
                            'yours': p['first'] > userdata['last']} for p in table.partitions()],
            'free_mib': [mib(*gap) for gap in free_behind(table, userdata)]}


def keep_copy(device: Device, table: Table, work: Path, folder: str, say) -> str:
    data = table.both()
    file = f'{folder}/gpt-{Path(table.disk).name}-{zlib.crc32(data):08x}.bin'
    local = work / 'gpt-copy.bin'
    local.write_bytes(data)
    done(device, f'mkdir -p {quoted(folder)} && cp {quoted(device.stage(local))} {quoted(file)} && sync')
    if device.su_bytes(f'cat {quoted(file)}') != data:
        raise DeviceError('the copy of the partition table could not be kept: nothing is changed')
    local.unlink()
    say(f'  the table as it is now: {file}')
    return file


def write_table(device: Device, table: Table, work: Path, say):
    """Both copies with TABLE's entries, the backup first: a write cut short leaves one copy whole."""
    parts = ((table.backup_entries_at, bytes(table.entries)),
             (table.backup_at, table.sealed(table.backup_header)),
             (table.entries_at, bytes(table.entries)),
             (1, table.sealed(table.header)))
    for at, data in parts:
        local = work / 'gpt-part.bin'
        local.write_bytes(data)
        done(device, f'dd if={quoted(device.stage(local))} of={quoted(table.disk)} bs={table.sector} seek={at} conv=notrunc && sync')
        if read(device, table.disk, table.sector, at, len(data) // table.sector) != data:
            raise DeviceError(f'{table.disk} did not take the table. DO NOT RESTART THE PHONE: put the copy back '
                              '(opencore parts --restore FILE) or write it from a computer')
        local.unlink()


def change_ready(device: Device, copied: bool):
    if not unlocked(device):
        raise DeviceError('the bootloader is locked: the table is not changed')
    if not copied:
        raise DeviceError('this rewrites the partition table: if it goes wrong, only a computer helps. Say you know '
                          '(--i-have-a-copy) once the copy of the table can be taken off the phone')


def remove(device: Device, name: str, work: Path, copied: bool = False, folder: str = BACKUPS, say=print) -> str:
    change_ready(device, copied)
    table, userdata = table_of(device)
    found = [p for p in table.partitions() if p['name'] == name]
    if len(found) != 1:
        raise DeviceError(f'no one partition "{name}" on {table.disk}')
    partition = found[0]
    if partition['first'] <= userdata['last']:
        raise DeviceError(f'"{name}" is the phone\'s own (it comes before userdata ends): never removed here')
    block = f'{table.disk}{"p" if table.disk[-1].isdigit() else ""}{partition["number"]}'
    if any(line.split()[:1] == [block] for line in device.su('cat /proc/mounts').splitlines()):
        raise DeviceError(f'"{name}" is mounted: unmount it first')
    copy = keep_copy(device, table, work, folder, say)
    table.entries[(partition['number'] - 1) * 128:partition['number'] * 128] = bytes(128)
    write_table(device, table, work, say)
    say(f'  "{name}" is removed from the table (its bytes are not erased). Restart the phone')
    return copy


def plan_shrink(table: Table, userdata: dict, mib: int) -> tuple[int, int, int]:
    """(new partition first, its last, userdata's new last) for MIB MiB taken from userdata's tail.

    Pure, so it can be tested without a phone. Refuses unless userdata is the last partition on
    its disk (nothing after it but free room to the last usable block), the new partition is
    1 MiB aligned and ends where userdata ended, and userdata keeps at least 16 GiB.
    """
    if mib <= 0:
        raise DeviceError('--shrink-userdata needs --size MIB: how much userdata gives up')
    after = [p for p in table.partitions() if p['first'] > userdata['last']]
    if after:
        raise DeviceError(f'userdata is not the last partition on {table.disk} '
                          f'({", ".join(p["name"] for p in after)} behind it): not shrunk')
    step = ALIGN // table.sector
    blocks = (mib << 20) // table.sector
    # aligned down: the new partition is exactly MIB, ending at or just before userdata's old end
    first = (userdata['last'] + 1 - blocks) // step * step
    last = first + blocks - 1
    if last > table.last_usable or first <= userdata['first']:
        raise DeviceError(f'{mib} MiB does not fit in userdata\'s tail')
    kept = (first - userdata['first']) * table.sector
    if kept < 16 << 30:
        raise DeviceError(f'userdata would keep {kept >> 20} MiB: under 16 GiB is not done here')
    return first, last, first - 1


def make(device: Device, name: str, mib: int, work: Path, copied: bool = False, folder: str = BACKUPS,
         say=print, shrink_userdata: bool = False) -> str:
    """A partition NAME of MIB MiB (0: all of the largest stretch) in the free room behind userdata.

    With SHRINK_USERDATA the room is taken from userdata's tail instead (plan_shrink), in the
    same table write: Android's data is erased by it and must be formatted in recovery after.
    """
    change_ready(device, copied)
    if not NAME.fullmatch(name):
        raise DeviceError('a name: small Latin letters, digits and _, beginning with a letter, up to 31')
    table, userdata = table_of(device)
    if any(p['name'].lower() == name for p in table.partitions()):
        raise DeviceError(f'there is a "{name}" already')
    number = next((n for n in range(table.count) if table.entries[n * 128:n * 128 + 16] == bytes(16)), None)
    if number is None:
        raise DeviceError('the table has no free entry')
    if shrink_userdata:
        first, last, userdata_last = plan_shrink(table, userdata, mib)
        copy = keep_copy(device, table, work, folder, say)
        at = (userdata['number'] - 1) * 128
        kind, unique, was_first, _, attributes, raw = ENTRY.unpack_from(table.entries, at)
        ENTRY.pack_into(table.entries, at, kind, unique, was_first, userdata_last, attributes, raw)
        ENTRY.pack_into(table.entries, number * 128, LINUX_DATA.bytes_le, uuid.uuid4().bytes_le, first,
                        last, 0, name.encode('utf-16-le'))
        write_table(device, table, work, say)
        say(f'  userdata shrunk, "{name}" is {mib} MiB at blocks {first}..{last} of {table.disk}. '
            f'Android\'s data is gone: restart into recovery and format data before using Android')
        return copy
    gaps = sorted(free_behind(table, userdata), key=lambda g: g[1] - g[0], reverse=True)
    if not gaps:
        raise DeviceError('no free room behind userdata: remove a partition of yours first')
    room = (gaps[0][1] - gaps[0][0] + 1) * table.sector >> 20
    mib = mib or room
    if not 0 < mib <= room:
        raise DeviceError(f'{mib} MiB asked, {room} MiB is the largest stretch of free room')
    copy = keep_copy(device, table, work, folder, say)
    first = gaps[0][0]
    ENTRY.pack_into(table.entries, number * 128, LINUX_DATA.bytes_le, uuid.uuid4().bytes_le, first,
                    first + (mib << 20) // table.sector - 1, 0, name.encode('utf-16-le'))
    write_table(device, table, work, say)
    say(f'  "{name}", {mib} MiB, is in the table. Restart the phone')
    return copy


def restore(device: Device, file: str, work: Path, copied: bool = False, say=print):
    """The table from a copy keep_copy() made, over the one there now: only one that differs behind userdata."""
    change_ready(device, copied)
    table, userdata = table_of(device)
    if Path(file).is_file():
        file = device.stage(Path(file))   # a copy taken off the phone, given back from here
    data = device.su_bytes(f'cat {shlex.quote(file)}')
    s, n = table.sector, len(table.entries)
    if len(data) != 3 * s + 2 * n:
        raise DeviceError(f'{file}: not a copy of this disk\'s table')
    old = Table(table.disk, s, table.last, data[:s], data[s:2 * s], data[2 * s:2 * s + n], data[2 * s + n + n:],
                data[2 * s + n:2 * s + 2 * n])

    def before(t):
        return [(p['name'], p['first'], p['last']) for p in t.partitions() if p['first'] <= userdata['last']]
    if before(old) != before(table):
        raise DeviceError(f'{file}: another table before userdata\'s end: not written')
    write_table(device, old, work, say)
    say('  the table is as in the copy. Restart the phone')
