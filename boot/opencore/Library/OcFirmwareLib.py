"""The phone's own firmware, read where the phone keeps it: its partitions, through this UEFI's loader ("fastboot oem read
NAME OFFSET LENGTH", read only), with no Android, no root and no dump; or a folder that has them (a dump's firmware/).

What Darwin's drivers need is chosen by what the phone has: its board's features (touch-..., wifi-..., gpu-...) and its
device tree (the touch controllers' compatibles and the firmware names their nodes give). Each wanted file is looked for
in every place firmware lies on Android phones -- /vendor/firmware and its links, the modem's image (firmware_mnt), the
Bluetooth partition, the DSP's, /odm -- by name, then by the patterns each kind of part is known by.

The partitions are read as they are: super's logical partitions by its metadata (liblp), ext4 (extents and block maps,
symbolic links followed across partitions), FAT12/16/32 with long names, EROFS without compression. Nothing is written.

    files = Phone(LoaderDisk(device)).files()          # every firmware file there is: {name: Found}
    chosen = choose(files, wants(board, tree))           # what Darwin needs of them

The files are the maker's: they are put into the user's own work folder (firmware/BOARD), never into a kit or a repository.
"""
from __future__ import annotations

import fnmatch
import hashlib
import re
import struct
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

CHUNK = 1 << 20                         # what one "oem read" brings (it takes up to 2 MB, in whole blocks)
FILE_LIMIT = 64 << 20                   # a firmware file Darwin takes is far smaller; anything bigger is a modem's


class FirmwareError(RuntimeError):
    pass


# ---- where the bytes come from -------------------------------------------------------------------------------------

class LoaderDisk:
    """The phone's partitions by name, read through the loader's fastboot, a chunk at a time, each chunk kept once read."""

    def __init__(self, device, block: int = 4096):
        self.device, self.block = device, block
        self.cache: dict[tuple[str, int], bytes] = {}
        self.missing: set[str] = set()
        self.tmp = Path(tempfile.mkdtemp(prefix='ocfw-'))

    def chunk(self, name: str, index: int) -> bytes:
        key = (name, index)
        if key not in self.cache:
            if name in self.missing:
                return b''
            out = self.tmp / 'chunk'
            out.unlink(missing_ok=True)
            code, text = self.device.run('fastboot', ['oem', 'read', name, f'{index * CHUNK:x}', f'{CHUNK:x}'], 60)
            if code != 0 or 'FAIL' in text:
                # (past its end: the last chunk is read again a block at a time, to the partition's end)
                self.cache[key] = self.tail(name, index) if index else b''
                if index == 0 and not self.cache[key]:
                    self.missing.add(name)
            else:
                code, text = self.device.run('fastboot', ['get_staged', str(out)], 60)
                if code != 0 or not out.exists():
                    raise FirmwareError(f'fastboot get_staged: {text.strip()}')
                self.cache[key] = out.read_bytes()
            if len(self.cache) > 512:             # (half a gigabyte at most: the oldest goes)
                self.cache.pop(next(iter(self.cache)))
        return self.cache[key]

    def tail(self, name: str, index: int) -> bytes:
        got = b''
        step = CHUNK // 2
        at = index * CHUNK
        while step >= self.block:
            out = self.tmp / 'chunk'
            out.unlink(missing_ok=True)
            code, text = self.device.run('fastboot', ['oem', 'read', name, f'{at + len(got):x}', f'{step:x}'], 60)
            if code == 0 and 'FAIL' not in text and self.device.run('fastboot', ['get_staged', str(out)], 60)[0] == 0:
                got += out.read_bytes()
            else:
                step //= 2
        return got

    def has(self, name: str) -> bool:
        return bool(self.chunk(name, 0))

    def read(self, name: str, offset: int, length: int) -> bytes:
        out = bytearray()
        while length > 0:
            index, inside = divmod(offset, CHUNK)
            data = self.chunk(name, index)[inside:inside + length]
            if not data:
                break
            out += data
            offset += len(data)
            length -= len(data)
        return bytes(out)


class AdbDisk(LoaderDisk):
    """The phone's partitions read through this UEFI's adb ("read NAME OFFSET LENGTH"), with no switch to fastboot.
    SIZES is what its "partitions" said: {name: bytes}."""

    def __init__(self, device, sizes: dict[str, int], block: int = 4096):
        super().__init__(device, block)
        self.sizes = sizes

    def chunk(self, name: str, index: int) -> bytes:
        key = (name, index)
        if key not in self.cache:
            size = self.sizes.get(name, 0)
            length = min(CHUNK, size - index * CHUNK)
            if length <= 0:
                return b''
            data = self.device.raw(['exec-out', 'read', name, f'{index * CHUNK:x}', f'{length:x}'], 120)
            if len(data) != length:
                raise FirmwareError(f'adb exec-out read {name}: {len(data)} bytes of {length}')
            self.cache[key] = data
            if len(self.cache) > 512:             # (half a gigabyte at most: the oldest goes)
                self.cache.pop(next(iter(self.cache)))
        return self.cache[key]


def adb_partitions(device) -> dict[str, int]:
    """This UEFI's "partitions" over adb: {name: bytes}; empty from a UEFI without it (one older than "read")."""
    sizes = {}
    for line in device.run('adb', ['shell', 'partitions'], 30)[1].splitlines():
        words = line.split()
        if len(words) == 2 and re.fullmatch(r'[0-9a-fA-F]+', words[1]):
            sizes[words[0]] = int(words[1], 16)
    return sizes


class FileDisk:
    """Partition images in a folder (NAME.img), for the tests and for images taken off a phone some other way."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def has(self, name: str) -> bool:
        return (self.folder / f'{name}.img').is_file()

    def read(self, name: str, offset: int, length: int) -> bytes:
        path = self.folder / f'{name}.img'
        if not path.is_file():
            return b''
        with path.open('rb') as f:
            f.seek(offset)
            return f.read(length)


class Region:
    """Bytes of a partition, or of a logical partition inside super: its extents laid end to end."""

    def __init__(self, disk, name: str, extents: list[tuple[int, int]] | None = None):
        self.disk, self.name = disk, name
        self.extents = extents          # [(offset in the partition, length)]; None: the whole partition

    def read(self, offset: int, length: int) -> bytes:
        if self.extents is None:
            return self.disk.read(self.name, offset, length)
        out = bytearray()
        at = 0
        for start, size in self.extents:
            if length <= 0:
                break
            if offset < at + size:
                inside = offset - at
                n = min(size - inside, length)
                out += self.disk.read(self.name, start + inside, n)
                offset += n
                length -= n
            at += size
        return bytes(out)


# ---- super: Android's dynamic partitions (system/core/fs_mgr/liblp) -------------------------------------------------

LP_GEOMETRY_MAGIC = 0x616C4467
LP_HEADER_MAGIC = 0x414C5030


def logical_partitions(disk, name: str = 'super', slot: int = 0) -> dict[str, list[tuple[int, int]]]:
    """{name: extents} of the logical partitions in SUPER, from its metadata of SLOT (0 for _a, 1 for _b)."""
    geometry = disk.read(name, 4096, 4096)
    if len(geometry) < 52 or struct.unpack_from('<I', geometry)[0] != LP_GEOMETRY_MAGIC:
        return {}
    metadata_max, slots = struct.unpack_from('<II', geometry, 40)
    header = disk.read(name, 4096 + 2 * 4096 + min(slot, slots - 1) * metadata_max, metadata_max)
    if len(header) < 128 or struct.unpack_from('<I', header)[0] != LP_HEADER_MAGIC:
        return {}
    header_size = struct.unpack_from('<I', header, 8)[0]
    tables = header[header_size:]
    p_off, p_count, p_size = struct.unpack_from('<III', header, 80)
    e_off, e_count, e_size = struct.unpack_from('<III', header, 92)
    found = {}
    for i in range(p_count):
        entry = tables[p_off + i * p_size:p_off + (i + 1) * p_size]
        part = entry[:36].rstrip(b'\0').decode('ascii', 'replace')
        first, count = struct.unpack_from('<II', entry, 40)
        extents = []
        for k in range(first, first + count):
            sectors, kind, data, source = struct.unpack_from('<QIQI', tables, e_off + k * e_size)
            if kind == 0 and source == 0:   # (linear, on super itself; a second block device is not looked at)
                extents.append((data * 512, sectors * 512))
        if extents:
            found[part] = extents
    return found


# ---- ext4 ------------------------------------------------------------------------------------------------------------

class Ext4:
    """Read only: files by path, directories listed, symbolic links given as their targets."""
    S_IFMT, S_IFDIR, S_IFREG, S_IFLNK = 0o170000, 0o040000, 0o100000, 0o120000

    def __init__(self, region: Region):
        self.r = region
        sb = region.read(1024, 1024)
        if len(sb) < 1024 or struct.unpack_from('<H', sb, 56)[0] != 0xEF53:
            raise FirmwareError(f'{region.name}: not ext4')
        self.block = 1024 << struct.unpack_from('<I', sb, 24)[0]
        self.first_data = struct.unpack_from('<I', sb, 20)[0]
        self.inodes_per_group = struct.unpack_from('<I', sb, 40)[0]
        self.inode_size = struct.unpack_from('<H', sb, 88)[0] or 128
        incompat = struct.unpack_from('<I', sb, 96)[0]
        self.desc_size = struct.unpack_from('<H', sb, 254)[0] if incompat & 0x80 else 32
        self.desc_size = self.desc_size or 32
        self.wide = incompat & 0x80
        self.descs: dict[int, bytes] = {}

    def blk(self, n: int, count: int = 1) -> bytes:
        return self.r.read(n * self.block, count * self.block)

    def inode(self, number: int) -> bytes:
        group, index = divmod(number - 1, self.inodes_per_group)
        per_block = self.block // self.desc_size
        b, inside = divmod(group, per_block)
        if b not in self.descs:
            self.descs[b] = self.blk(self.first_data + 1 + b)
        d = self.descs[b][inside * self.desc_size:(inside + 1) * self.desc_size]
        table = struct.unpack_from('<I', d, 8)[0] | ((struct.unpack_from('<I', d, 0x28)[0] << 32) if self.wide and len(d) >= 64 else 0)
        return self.r.read(table * self.block + index * self.inode_size, self.inode_size)

    @staticmethod
    def size(ino: bytes) -> int:
        return struct.unpack_from('<I', ino, 4)[0] | struct.unpack_from('<I', ino, 108)[0] << 32

    def runs(self, ino: bytes) -> list[tuple[int, int, int]]:
        """[(logical block, physical block, count)] of an inode's data."""
        flags = struct.unpack_from('<I', ino, 32)[0]
        if flags & 0x80000:
            return self.extent_runs(ino[40:100])
        blocks = list(struct.unpack_from('<15I', ino, 40))
        need = -(-self.size(ino) // self.block)
        out: list[int] = [b for b in blocks[:12]]
        per = self.block // 4

        def ind(b, depth):
            if b == 0 or len(out) >= need:
                return
            table = struct.unpack(f'<{per}I', self.blk(b))
            for x in table:
                if len(out) >= need:
                    return
                if depth == 0:
                    out.append(x)
                else:
                    ind(x, depth - 1)
        ind(blocks[12], 0)
        ind(blocks[13], 1)
        ind(blocks[14], 2)
        return [(i, b, 1) for i, b in enumerate(out[:need]) if b]

    def extent_runs(self, node: bytes) -> list[tuple[int, int, int]]:
        magic, entries, _, depth = struct.unpack_from('<HHHH', node, 0)
        if magic != 0xF30A:
            return []
        out = []
        for i in range(entries):
            e = node[12 + i * 12:24 + i * 12]
            if depth == 0:
                logical, length, hi, lo = struct.unpack('<IHHI', e)
                if length > 32768:      # (an extent not written yet: zeros)
                    continue
                out.append((logical, hi << 32 | lo, length))
            else:
                _, lo, hi = struct.unpack_from('<IIH', e)
                out += self.extent_runs(self.blk(hi << 32 | lo))
        return out

    def data(self, ino: bytes, limit: int = FILE_LIMIT) -> bytes:
        size = self.size(ino)
        if size > limit:
            raise FirmwareError(f'{size} bytes: too big')
        if struct.unpack_from('<I', ino, 32)[0] & 0x10000000:     # (inline data)
            return ino[40:40 + min(size, 60)]
        out = bytearray(size)
        for logical, physical, count in self.runs(ino):
            start = logical * self.block
            if start >= size:
                continue
            piece = self.blk(physical, count)[:size - start]
            out[start:start + len(piece)] = piece
        return bytes(out)

    def mode(self, ino: bytes) -> int:
        return struct.unpack_from('<H', ino, 0)[0] & self.S_IFMT

    def link(self, ino: bytes) -> str:
        size = self.size(ino)
        if size < 60 and not struct.unpack_from('<I', ino, 32)[0] & 0x80000:
            return ino[40:40 + size].decode('utf-8', 'replace')
        return self.data(ino).decode('utf-8', 'replace')

    def entries(self, ino: bytes) -> list[tuple[str, int, int]]:
        """[(name, inode, file type)]: a directory's entries, its hashed index read as the plain blocks it also is."""
        if struct.unpack_from('<I', ino, 32)[0] & 0x10000000:
            return []
        data = self.data(ino)
        out = []
        for at in range(0, len(data), self.block):
            b = data[at:at + self.block]
            i = 0
            while i + 8 <= len(b):
                number, rec, length, kind = struct.unpack_from('<IHBB', b, i)
                if rec < 8:
                    break
                name = b[i + 8:i + 8 + length].decode('utf-8', 'replace')
                if number and name not in ('.', '..') and length:
                    out.append((name, number, kind))
                i += rec
        return out

    def walk(self, start: str = '/', depth: int = 6):
        """(path, inode) of everything under START, START's links not followed."""
        root = self.lookup(start)
        if root is None:
            return
        stack = [(start.rstrip('/') or '', root, 0)]
        while stack:
            path, ino, level = stack.pop()
            for name, number, kind in self.entries(ino):
                child = self.inode(number)
                full = f'{path}/{name}'
                yield full, child
                if self.mode(child) == self.S_IFDIR and level < depth:
                    stack.append((full, child, level + 1))

    def lookup(self, path: str) -> bytes | None:
        ino = self.inode(2)
        for part in [p for p in path.split('/') if p]:
            if self.mode(ino) != self.S_IFDIR:
                return None
            hit = next((n for name, n, _ in self.entries(ino) if name == part), None)
            if hit is None:
                return None
            ino = self.inode(hit)
        return ino


# ---- FAT12/16/32 -----------------------------------------------------------------------------------------------------

class Fat:
    def __init__(self, region: Region):
        self.r = region
        bs = region.read(0, 512)
        if len(bs) < 512 or bs[510:512] != b'\x55\xaa':
            raise FirmwareError(f'{region.name}: not FAT')
        self.sector, self.per_cluster, reserved, fats, root_entries, total16 = struct.unpack_from('<HBHBHH', bs, 11)
        fat16 = struct.unpack_from('<H', bs, 22)[0]
        total = total16 or struct.unpack_from('<I', bs, 32)[0]
        fat_size = fat16 or struct.unpack_from('<I', bs, 36)[0]
        self.fat_at = reserved * self.sector
        root_sectors = (root_entries * 32 + self.sector - 1) // self.sector
        self.root_at = (reserved + fats * fat_size) * self.sector
        self.data_at = self.root_at + root_sectors * self.sector
        clusters = (total - (self.data_at // self.sector)) // max(self.per_cluster, 1)
        self.bits = 12 if clusters < 4085 else 16 if clusters < 65525 else 32
        self.root_cluster = struct.unpack_from('<I', bs, 44)[0] if self.bits == 32 else 0
        self.root_size = root_sectors * self.sector
        self.fat = region.read(self.fat_at, fat_size * self.sector)
        self.cluster = self.sector * self.per_cluster

    def next(self, c: int) -> int:
        if self.bits == 32:
            return struct.unpack_from('<I', self.fat, c * 4)[0] & 0x0FFFFFFF
        if self.bits == 16:
            return struct.unpack_from('<H', self.fat, c * 2)[0]
        v = struct.unpack_from('<H', self.fat, c * 3 // 2)[0]
        return v >> 4 if c & 1 else v & 0xFFF

    def chain(self, c: int, size: int | None = None) -> bytes:
        end = {12: 0xFF8, 16: 0xFFF8, 32: 0x0FFFFFF8}[self.bits]
        out = bytearray()
        seen = 0
        while 2 <= c < end and seen < 1 << 20:
            # (a run of clusters that follow each other is read at once)
            run = 1
            while self.next(c + run - 1) == c + run and (size is None or (len(out) + run * self.cluster) < size):
                run += 1
            out += self.r.read(self.data_at + (c - 2) * self.cluster, run * self.cluster)
            c = self.next(c + run - 1)
            seen += run
            if size is not None and len(out) >= size:
                break
        return bytes(out[:size] if size is not None else out)

    def entries(self, cluster: int) -> list[tuple[str, int, int, bool]]:
        """[(name, first cluster, size, is a directory)]"""
        raw = self.r.read(self.root_at, self.root_size) if cluster == 0 else self.chain(cluster)
        out, long = [], []
        for i in range(0, len(raw) - 31, 32):
            e = raw[i:i + 32]
            if e[0] == 0:
                break
            if e[0] == 0xE5:
                long = []
                continue
            if e[11] == 0x0F:
                part = e[1:11] + e[14:26] + e[28:32]
                long.insert(0, part.decode('utf-16-le', 'replace').split('\0')[0].rstrip('￿'))
                continue
            if e[11] & 0x08:
                long = []
                continue
            short = e[:8].decode('ascii', 'replace').rstrip()
            ext = e[8:11].decode('ascii', 'replace').rstrip()
            name = ''.join(long) or (short + ('.' + ext if ext else ''))
            # (short names that say they are lowercase: bits 3 and 4 of byte 12)
            if not long:
                name = (short.lower() if e[12] & 0x08 else short) + ('.' + (ext.lower() if e[12] & 0x10 else ext) if ext else '')
            long = []
            first = struct.unpack_from('<H', e, 26)[0] | (struct.unpack_from('<H', e, 20)[0] << 16 if self.bits == 32 else 0)
            if name in ('.', '..'):
                continue
            out.append((name, first, struct.unpack_from('<I', e, 28)[0], bool(e[11] & 0x10)))
        return out

    def walk(self, depth: int = 4):
        stack = [('', self.root_cluster, 0)]
        while stack:
            path, cluster, level = stack.pop()
            for name, first, size, is_dir in self.entries(cluster):
                full = f'{path}/{name}'
                if is_dir:
                    if level < depth:
                        stack.append((full, first, level + 1))
                else:
                    yield full, first, size


# ---- EROFS, without compression (vendor images made with -z none, and every directory) -------------------------------

class Erofs:
    def __init__(self, region: Region):
        self.r = region
        sb = region.read(1024, 128)
        if len(sb) < 128 or struct.unpack_from('<I', sb, 0)[0] != 0xE0F5E1E2:
            raise FirmwareError(f'{region.name}: not EROFS')
        self.block = 1 << sb[12]
        self.root = struct.unpack_from('<H', sb, 14)[0]
        self.meta = struct.unpack_from('<I', sb, 40)[0]

    def inode(self, nid: int) -> dict:
        at = self.meta * self.block + nid * 32
        head = self.r.read(at, 64)
        fmt = struct.unpack_from('<H', head, 0)[0]
        extended = fmt & 1
        layout = (fmt >> 1) & 7
        xattr = struct.unpack_from('<H', head, 2)[0]
        mode = struct.unpack_from('<H', head, 4)[0]
        if extended:
            size = struct.unpack_from('<Q', head, 8)[0]
            raw = struct.unpack_from('<I', head, 16)[0]
            isize = 64
        else:
            size = struct.unpack_from('<I', head, 8)[0]
            raw = struct.unpack_from('<I', head, 16)[0]
            isize = 32
        xsize = 12 + (xattr - 1) * 4 if xattr else 0
        return {'at': at, 'layout': layout, 'mode': mode, 'size': size, 'raw': raw, 'tail': at + isize + xsize}

    def data(self, ino: dict, limit: int = FILE_LIMIT) -> bytes:
        size = ino['size']
        if size > limit:
            raise FirmwareError(f'{size} bytes: too big')
        if ino['layout'] == 0:
            return self.r.read(ino['raw'] * self.block, size)
        if ino['layout'] == 2:
            whole = size // self.block * self.block
            return self.r.read(ino['raw'] * self.block, whole) + self.r.read(ino['tail'], size - whole)
        raise FirmwareError('compressed in EROFS: not read here (take it from Android: opencore dump)')

    def entries(self, ino: dict) -> list[tuple[str, int, int]]:
        data = self.data(ino)
        out = []
        for at in range(0, len(data), self.block):
            b = data[at:at + self.block]
            if len(b) < 12:
                break
            count = struct.unpack_from('<H', b, 8)[0] // 12
            heads = [struct.unpack_from('<QHBB', b, i * 12) for i in range(count)]
            for i, (nid, name_at, kind, _) in enumerate(heads):
                end = heads[i + 1][1] if i + 1 < count else len(b)
                name = b[name_at:end].split(b'\0')[0].decode('utf-8', 'replace')
                if name not in ('.', '..'):
                    out.append((name, nid, kind))
        return out

    def is_dir(self, ino):
        return ino['mode'] & 0o170000 == 0o040000

    def is_link(self, ino):
        return ino['mode'] & 0o170000 == 0o120000

    def lookup(self, path: str):
        ino = self.inode(self.root)
        for part in [p for p in path.split('/') if p]:
            if not self.is_dir(ino):
                return None
            hit = next((nid for name, nid, _ in self.entries(ino) if name == part), None)
            if hit is None:
                return None
            ino = self.inode(hit)
        return ino

    def walk(self, start: str = '/', depth: int = 6):
        root = self.lookup(start)
        if root is None:
            return
        stack = [(start.rstrip('/'), root, 0)]
        while stack:
            path, ino, level = stack.pop()
            for name, nid, _ in self.entries(ino):
                child = self.inode(nid)
                yield f'{path}/{name}', child
                if self.is_dir(child) and level < depth:
                    stack.append((f'{path}/{name}', child, level + 1))


# ---- the phone, as Android mounts it ---------------------------------------------------------------------------------

# Where Android mounts the partitions firmware lies in (its fstab's, the same on nearly every Qualcomm phone):
# a link under /vendor or /odm into one of these is followed into the partition.
MOUNTS = {'/vendor/firmware_mnt': 'modem', '/vendor/bt_firmware': 'bluetooth', '/vendor/dsp': 'dsp',
          '/mnt/vendor/persist': 'persist', '/firmware': 'modem', '/bt_firmware': 'bluetooth', '/dsp': 'dsp'}
# The folders of each file system firmware is in
LOOK_IN = {'vendor': ('/firmware', '/etc/firmware', '/etc/wifi', '/firmware/wlan', '/etc/wlan'),
           'odm': ('/firmware', '/etc/firmware', '/etc'),
           'modem': ('/',), 'bluetooth': ('/',), 'dsp': ('/',)}


@dataclass
class Found:
    name: str                   # as Darwin's drivers ask for it: the file's own name
    where: str                  # partition:path
    size: int
    read: object = field(repr=False, default=None)      # () -> bytes

    def bytes(self) -> bytes:
        return self.read()


class Phone:
    """The firmware files of a phone's partitions, read through DISK (LoaderDisk, FileDisk)."""

    def __init__(self, disk, slot: str | None = None, say=print):
        self.disk, self.say = disk, say
        self.slot = slot
        self.systems: dict[str, object] = {}

    def suffix(self) -> str:
        if self.slot is None:
            # the slot the phone runs from: the one whose vendor super lists with room (the other is empty after an update)
            for s in ('_a', '_b'):
                if self.disk.has(f'modem{s}') or self.logical(f'vendor{s}'):
                    self.slot = s
                    break
            else:
                self.slot = ''
        return self.slot

    def logical(self, name: str):
        if not hasattr(self, '_lp'):
            self._lp = {}
            for slot in (0, 1):
                for part, extents in logical_partitions(self.disk, 'super', slot).items():
                    self._lp.setdefault(part, extents)
        return self._lp.get(name)

    def system(self, what: str):
        """The file system of WHAT (vendor, odm, modem, bluetooth, dsp, persist), of the running slot; None if absent."""
        if what in self.systems:
            return self.systems[what]
        fs = None
        for name in (what + self.suffix(), what):
            extents = self.logical(name)
            if extents:
                region = Region(self.disk, 'super', extents)
            elif self.disk.has(name):
                region = Region(self.disk, name)
            else:
                continue
            for kind in (Ext4, Erofs, Fat):
                try:
                    fs = kind(region)
                    break
                except (FirmwareError, struct.error):
                    continue
            if fs is not None:
                self.say(f'  {name}: {type(fs).__name__}')
                break
        self.systems[what] = fs
        return fs

    def files(self) -> dict[str, list[Found]]:
        """{lowercase name: [Found]} of every file in the firmware folders, links followed into the partitions they name."""
        found: dict[str, list[Found]] = {}

        def add(f: Found):
            if f.size <= FILE_LIMIT:
                found.setdefault(f.name.lower(), []).append(f)
        linked: set[str] = set()
        for what, folders in LOOK_IN.items():
            fs = self.system(what)
            if fs is None:
                continue
            if isinstance(fs, Fat):
                for path, first, size in fs.walk():
                    add(Found(path.rsplit('/', 1)[-1], f'{what}:{path}', size, lambda fs=fs, c=first, n=size: fs.chain(c, n)))
                continue
            for folder in folders:
                for path, ino in fs.walk(folder, 3):
                    name = path.rsplit('/', 1)[-1]
                    if isinstance(fs, Ext4):
                        mode = fs.mode(ino)
                        if mode == Ext4.S_IFREG:
                            add(Found(name, f'{what}:{path}', Ext4.size(ino), lambda fs=fs, i=ino: fs.data(i)))
                        elif mode == Ext4.S_IFLNK:
                            linked.add(fs.link(ino))
                    elif fs.is_link(ino):
                        linked.add(fs.data(ino).decode('utf-8', 'replace'))
                    elif not fs.is_dir(ino):
                        add(Found(name, f'{what}:{path}', ino['size'], lambda fs=fs, i=ino: fs.data(i)))
        # (links into partitions already read are there; ones into a vendor folder not read are looked up now)
        for target in sorted(linked):
            for mount, part in MOUNTS.items():
                if target.startswith(mount + '/'):
                    break
            else:
                part, mount = ('vendor', '/vendor') if target.startswith('/vendor/') else (None, None)
            if part in ('modem', 'bluetooth', 'dsp') or part is None:
                continue
            fs = self.system(part)
            rel = target[len(mount):]
            name = rel.rsplit('/', 1)[-1]
            if fs is not None and name.lower() not in found and isinstance(fs, Ext4):
                ino = fs.lookup(rel)
                if ino is not None and fs.mode(ino) == Ext4.S_IFREG:
                    add(Found(name, f'{part}:{rel}', Ext4.size(ino), lambda fs=fs, i=ino: fs.data(i)))
        return found


class Folder:
    """Firmware already off the phone (a dump's firmware/ folder): the same files() as Phone."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def files(self) -> dict[str, list[Found]]:
        found: dict[str, list[Found]] = {}
        for path in sorted(self.folder.rglob('*')):
            if path.is_file() and path.stat().st_size <= FILE_LIMIT:
                found.setdefault(path.name.lower(), []).append(
                    Found(path.name, f'folder:{path.relative_to(self.folder)}', path.stat().st_size, path.read_bytes))
        return found


# ---- what Darwin needs ------------------------------------------------------------------------------------------------

@dataclass
class Want:
    part: str                   # touch, gpu, wifi, bt, adsp, haptic, modem
    patterns: tuple[str, ...]   # file names, fnmatch patterns, lowercase
    into: str = 'fw'            # fw: the small image's fw/; touch: built into the kernel
    one: bool = False           # only one of them is taken (the first pattern that matches, then the first name)
    why: str = ''


# Touch controllers by the vendor their compatible names, and the files their firmware is known by on Android
TOUCH = {
    'focaltech': ('focaltech_ts_fw*.bin', 'focaltech*fw*.bin', 'fts_fw*.bin', 'ft3*fw*.bin', 'ft8*fw*.bin'),
    'goodix': ('goodix_firmware*.bin', 'goodix_cfg_group*.bin', 'goodix*.bin', 'gt9*.bin', 'gtx8*.bin'),
    'novatek': ('novatek_ts_fw*.bin', 'novatek_ts_mp*.bin', 'novatek*.bin'),
    'synaptics': ('synaptics*.img', 'synaptics*.bin', 'syna*.img', 'tcm*.img'),
    'ilitek': ('ilitek*.bin', 'ili*_fw*.bin', 'ili*.hex'),
    'himax': ('himax*.bin', 'hx83*.bin'),
    'chipone': ('chipone*.bin', 'icnl*.bin', 'cts*.bin'),
    'stm': ('st_fts*.ftb', 'stm_fts*.bin'),
    'samsung': ('sec_ts*.bin', 'y7*.bin'),
}
WIFI = {
    'wcn6750': ('wpss.mdt', 'wpss.b??', 'bd*.elf', 'bd*.b??', 'bdwlan*', 'regdb*.bin'),
    'wcn6855': ('amss.bin', 'm3.bin', 'board-2.bin', 'bdwlan*', 'regdb*.bin'),
    'wcn3990': ('wlanmdsp.mbn', 'bdwlan.*', 'regdb*.bin'),
    'mediatek': ('wifi_ram_code_*', 'wifi_*patch*.bin', '*_patch_mcu_*.bin', 'soc*_ram_*.bin', 'wmt_*.cfg'),
}
BT = {
    'wcn6750': ('msbtfw*.mbn', 'msnv*.bin'),
    'wcn6855': ('hpbtfw*.tlv', 'hpnv*.bin'),
    'wcn3990': ('crbtfw*.tlv', 'crnv*.bin'),
    'mediatek': ('bt_ram_code_*', '*bt*patch*.bin'),
}


def touch_vendors(tree) -> list[tuple[str, list[str]]]:
    """[(vendor, [firmware names its node gives])] of the touch controllers in the phone's device tree (an
    OcDeviceTreeLib.Node: the UEFI's "tree", or a dump's android.dtb; None: none)."""
    out = []
    if tree is None:
        return out
    for path, node in tree.walk():
        compatible = strings(node.props.get('compatible', b''))
        name = path.rsplit('/', 1)[-1].lower()
        if not any(re.search(r'(touch|_ts\b|-ts\b|ts$|,fts|tcm|nt36|gt9|berlin|ilitek|himax|hx83|ft[358])', c.lower())
                   for c in compatible + [name]) or 'fingerprint' in name:
            continue
        # (the vendor by its compatible, or by its properties' prefixes: a maker's own node, Xiaomi's "xiaomi,m20-spi"
        # say, describes every panel the model is made with, "goodix,..." and "focaltech,..." alike)
        prefixes = {k.split(',', 1)[0].lower() for k in node.props if ',' in k}
        for vendor in TOUCH:
            if not any(vendor in c.lower() for c in compatible) and vendor not in prefixes:
                continue
            names = []
            for pname, value in node.props.items():
                if pname.lower().startswith(vendor) and re.search(r'(fw|firmware|cfg|config)', pname):
                    names += [s.rsplit('/', 1)[-1].lower() for s in strings(value)
                              if re.search(r'\.(bin|img|ftb|hex|cfg)$', s)]
            out.append((vendor, names))
    return out


def strings(value: bytes) -> list[str]:
    return [s.decode('ascii', 'replace') for s in bytes(value).split(b'\0') if s and all(32 <= c < 127 for c in s)]


def wants(board: dict | None, tree=None, modem: bool = False) -> list[Want]:
    """What to take, from the board's package (boards.py's dict: features, wifi { }, ...) and the phone's device tree."""
    board = board or {}
    features = board.get('features', []) or []
    out: list[Want] = []
    # the touch screen: whatever controllers the tree and the board name, each with what its node calls its firmware
    vendors = touch_vendors(tree)
    for f in features:
        if f.startswith('touch-'):
            kind = f[6:]
            vendor = next((v for v in TOUCH if v in kind or kind.startswith(('ft', 'fts')) and v == 'focaltech' or
                           kind.startswith(('gt', 'goodix')) and v == 'goodix'), None)
            if vendor:
                vendors.append((vendor, []))
    # (redwood's goodix.c drives a FocalTech FT3680 too, by the straps: a board with touch-goodix may have either)
    if any(v == 'goodix' for v, _ in vendors) and not any(v == 'focaltech' for v, _ in vendors):
        vendors.append(('focaltech', []))
    seen = set()
    for vendor, names in vendors:
        if vendor in seen and not names:
            continue
        seen.add(vendor)
        out.append(Want('touch', tuple(names) + TOUCH[vendor], 'touch', why=f'{vendor} touch controller'))
    for f in features:
        m = re.match(r'gpu-a(\d{3})', f)
        if m:
            g = m.group(1)
            out.append(Want('gpu', (f'a{g}_gmu.bin', f'a{g}_sqe.fw', f'a{g}_zap.mdt', f'a{g}_zap.b??'), why=f'Adreno {g}'))
        m = re.match(r'wifi-(.+)', f)
        if m:
            chip = m.group(1)
            wifi = board.get('wifi', {}) or {}
            known = WIFI.get(chip, WIFI['mediatek'] if chip.startswith('mt') else ())
            # (the board's own names, where it gives them, in place of the patterns of the same kind: a phone's modem
            # image has the board files of all its maker's models)
            own = tuple(x.lower() for x in (wifi.get('board_data'), wifi.get('regdb')) if x)
            if own:
                known = tuple(p for p in known if not p.startswith(('bd', 'regdb'))) + own
            out.append(Want('wifi', known, why=f'{chip} Wi-Fi'))
        m = re.match(r'(?:bluetooth|bt)-(.+)', f)
        if m:
            chip = m.group(1)
            bt = board.get('bt_' + chip, {}) or board.get('bluetooth', {}) or {}
            own = tuple(x.lower() for x in (bt.get('patch'), bt.get('nvm')) if isinstance(x, str))
            out.append(Want('bt', own or BT.get(chip, BT['mediatek'] if chip.startswith('mt') else ()), why=f'{chip} Bluetooth'))
        if f == 'adsp':
            out.append(Want('adsp', ('adsp.mdt', 'adsp.b??', 'adsp_dtb.mdt', 'adsp_dtb.b??', 'aw882xx*.bin', 'adsp*.jsn'), why='the audio DSP'))
        if f.startswith('haptic-'):
            out.append(Want('haptic', ('aw8697_haptic.bin', 'aw86*_haptic.bin', '*_haptic.bin'), one=True,
                            why='the vibration motor'))
        if f.startswith('modem-') and modem:
            out.append(Want('modem', ('modem.mdt', 'modem.b??', 'mba.mbn'), why='the modem'))
    # what the phone's own tree says it has, for the parts the board's package does not name (all of them, for a phone
    # without a package): the loader's own reading takes the same
    named = {w.part for w in out}
    out += [w for w in tree_wants(tree) if w.part not in named and not (w.part == 'adsp' and 'adsp' in named)]
    return out


# Remote processors' images no driver of Darwin's starts (a modem's alone is bigger than all the rest)
UNUSED_IMAGES = {'modem', 'mba', 'trustedvm', 'venus', 'evass', 'cvpss', 'ipa_fws', 'yupik_ipa_fws', 'spss', 'cdsp', 'slpi'}


def on(node) -> bool:
    status = node.props.get('status')
    return status is None or bytes(status).startswith(b'ok')


def hardware(tree) -> dict:
    """What the phone has, from its own device tree (any phone's: no list per model), as the loader's fwread.c sees it:
    {'battery': 'pmic-glink'|'fuel-gauge'|'mediatek'|None, 'gpu': 'Adreno642Lv1', 'gpu_generation': 6, 'wifi', 'bt',
    'touch', 'haptic', 'amplifier', 'panel', 'images': [remote processors' image names]}"""
    hw = {'battery': None, 'gpu': None, 'gpu_generation': 0, 'wifi': None, 'bt': None, 'touch': None, 'haptic': False,
          'amplifier': False, 'panel': None, 'images': [], 'files': []}
    if tree is None:
        return hw
    for path, node in tree.walk():
        if path == '/chosen' or path.endswith('/chosen'):
            m = re.search(r'dsi_display0=qcom,mdss_dsi_([^: ]+)', ' '.join(strings(node.props.get('bootargs', b''))))
            if m:
                hw['panel'] = m.group(1)
        if not on(node):
            continue
        compatible = ' '.join(strings(node.props.get('compatible', b''))).lower()
        name = path.rsplit('/', 1)[-1].lower()
        for pname, value in node.props.items():
            if pname in ('qcom,firmware-name', 'firmware-name', 'adsp-fw-names'):
                for s in strings(value):
                    s = s.rsplit('/', 1)[-1]
                    if s.lower() not in UNUSED_IMAGES and not s.lower().startswith('camera') and s not in hw['images']:
                        hw['images'].append(s)
            elif re.search(r'(fw|firmware|cfg|config-name)', pname.lower()):
                for s in strings(value):
                    if re.fullmatch(r'[\w./-]+\.[a-z0-9]{1,4}', s) and not s.lower().startswith('camera'):
                        f = s.rsplit('/', 1)[-1].lower()
                        if f not in hw['files']:
                            hw['files'].append(f)
            elif pname == 'qcom,gpu-model':
                hw['gpu'] = (strings(value) or [None])[0]
        m = re.search(r'qcom,adreno-gpu-a(\d)(\w*)', compatible)
        if m:
            hw['gpu_generation'] = int(m.group(1))
            hw['gpu'] = hw['gpu'] or 'Adreno ' + m.group(1) + m.group(2)
        if 'qcom,battery-charger' in compatible or 'qcom,pmic-glink' in compatible:
            hw['battery'] = 'pmic-glink'
        elif hw['battery'] is None and re.search(r'qpnp-qg|fg-gen|qpnp-fg|pm8150b-fg|spmi-fg', compatible):
            hw['battery'] = 'fuel-gauge'
        elif hw['battery'] is None and 'mediatek,' in compatible and re.search(r'gauge|battery', compatible):
            hw['battery'] = 'mediatek'
        if re.search(r'qcom,wcn\d+(?!-bt)\b|icnss|cnss2|qca6390|qca6490', compatible) and '-bt' not in compatible \
                and 'btfmslim' not in compatible and hw['wifi'] is None:
            hw['wifi'] = compatible.split()[0]
        if re.search(r'-bt\b|bluetooth', compatible) and 'btfmslim' not in compatible and hw['bt'] is None:
            hw['bt'] = compatible.split()[0]
        if 'haptic' in compatible:
            hw['haptic'] = compatible.split()[0]
        if re.search(r'smartpa|aw882|tas2|cs35l', compatible):
            hw['amplifier'] = compatible.split()[0]
    vendors = touch_vendors(tree)
    if vendors:
        hw['touch'] = ', '.join(dict.fromkeys(v for v, _ in vendors))
    return hw


def tree_wants(tree) -> list[Want]:
    """What to take for what the phone's tree says it has (hardware()): the same the loader takes when it reads the
    firmware itself, for a phone without a package of its own as well."""
    hw = hardware(tree)
    out: list[Want] = []
    for image in hw['images']:
        patterns = (image.lower(),) if '.' in image else (f'{image}.mdt'.lower(), f'{image}.b??'.lower(), f'{image}.mbn'.lower())
        out.append(Want('image', patterns, why=f'the {image} processor'))
    if hw['files']:
        out.append(Want('file', tuple(hw['files']), why='files the tree names'))
    g = hw['gpu_generation']
    if g >= 5:
        out.append(Want('gpu', (f'a{g}*_sqe.fw', f'a{g}*_gmu.bin', f'a{g}*_pfp.fw', f'a{g}*_pm4.fw', f'a{g}*_gpmu.fw2'),
                        why=f"{hw['gpu']} microcode"))
    if hw['wifi']:
        chip = next((k for k in WIFI if k in hw['wifi']), 'wcn6750')
        out.append(Want('wifi', WIFI[chip], why=f"{hw['wifi']} Wi-Fi"))
    if hw['bt']:
        chip = next((k for k in BT if k in hw['bt']), None)
        out.append(Want('bt', BT[chip] if chip else tuple(p for v in BT.values() for p in v if 'mediatek' not in v),
                        why=f"{hw['bt']} Bluetooth"))
    if hw['battery'] == 'pmic-glink':
        out.append(Want('adsp', ('adsp.mdt', 'adsp.b??', 'adsp_dtb.mdt', 'adsp_dtb.b??'), why='the battery (pmic-glink: the audio DSP measures it)'))
    if hw['haptic'] and 'awinic' in hw['haptic']:
        out.append(Want('haptic', ('aw86*_haptic.bin',), why='the vibration motor'))
    if hw['amplifier'] and 'aw882' in hw['amplifier']:
        out.append(Want('amplifier', ('aw882xx*.bin',), why='the speaker amplifier'))
    return out


def describe(hw: dict) -> str:
    battery = {'pmic-glink': 'pmic-glink (the audio DSP measures it)', 'fuel-gauge': "the PMIC's fuel gauge",
               'mediatek': "MediaTek's gauge"}.get(hw['battery'], 'none found')
    extra = (', haptic' if hw['haptic'] else '') + (', amplifier' if hw['amplifier'] else '')
    return (f"battery {battery}, GPU {hw['gpu'] or 'none found'}, Wi-Fi {hw['wifi'] or 'none found'}, "
            f"Bluetooth {hw['bt'] or 'none found'}, touch {hw['touch'] or 'none found'}{extra}, panel {hw['panel'] or 'not said'}")


def patterns(wanted: list[Want]) -> list[str]:
    """The payload's "firmware" entry: a pattern a line, for the loader (fwread.c)"""
    out = []
    for w in wanted:
        for p in w.patterns:
            p = p.replace('??', '*')
            if p not in out:
                out.append(p)
    return out


def choose(files: dict[str, list[Found]], wanted: list[Want]) -> tuple[list[tuple[Want, Found]], list[Want]]:
    """([(want, file)], [wants nothing was found for])"""
    taken, missing = [], []
    for want in wanted:
        got = []
        for pattern in want.patterns:
            for name in sorted(files):
                if fnmatch.fnmatch(name, pattern) and all(f.name.lower() != name for _, f in got):
                    got.append((want, files[name][0]))
            if got and want.one:
                break
        if got:
            taken += got[:1] if want.one else got
        else:
            missing.append(want)
    return taken, missing


def write(taken: list[tuple[Want, Found]], out: Path, say=print) -> list[dict]:
    """The files into OUT/fw and OUT/touch (Darwin's firmware/BOARD); [{part, name, where, size, sha256}]"""
    report = []
    for want, f in taken:
        try:
            data = f.bytes()
        except (FirmwareError, struct.error, OSError) as e:
            say(f'  {want.part:7} {f.name}: not read ({e})')
            continue
        folder = out / want.into
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f.name).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        report.append({'part': want.part, 'name': f.name, 'where': f.where, 'size': len(data), 'sha256': digest})
        say(f'  {want.part:7} {f.name:34} {len(data):>9}  {f.where}')
    return report


def run_fastboot(device, args: list[str], timeout: int = 60) -> tuple[int, str]:
    """(for a device object without run(): a plain fastboot)"""
    p = subprocess.run(['fastboot', *args], capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr
