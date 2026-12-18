"""OpenDuet: OpenCore's own UEFI for Snapdragon and MediaTek phones (Platform/OpenDuet), built and packed.

ABL, or LK, boots it as it boots Linux; it reads the phone's memory from the device tree they give every kernel, builds the
little UEFI Darwin's loader needs and starts the loader. Nothing in it is per phone: what is (the screen, where the
loader looks for its payload) is written into the image's config block at 0x40 when it is packed.

  build(out)                       the image, from source, with LLVM's clang, ld.lld and llvm-objcopy
  configure(image, ...)            its config block filled in
  boot_image(duet, payload, dtb)   the Android boot image fastboot boot takes: gzip(OpenDuet + payload) + the tree
  lk_image(duet, payload, trees)   the same for a phone whose bootloader is LK: the payload is the image's RAM disk
"""
from __future__ import annotations

import gzip
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from . import OcBootImageLib, OcLkLib
from .OcDarwinLib import first

SOURCE = Path(__file__).resolve().parents[1] / 'Platform/OpenDuet'
CONFIG_AT = 0x40
CONFIG = struct.Struct('<4sIQQQQIIIIQI4xQ')       # OpenDuet.c, struct duet_config
LAYERS = struct.Struct('<4Q')          # (behind it: struct duet_config's layers)
PAYLOAD_BASE = 0xF0000000                         # Darwin's loader looks for its payload there (conventions.h)
PAYLOAD_MAX = 0x04000000
IN_RAMDISK = 1                                    # config flags: the payload is the RAM disk (/chosen, linux,initrd-*)
FLAGS = ['--target=aarch64-none-elf', '-ffreestanding', '-fno-builtin', '-nostdlib', '-fpie', '-mstrict-align',
         '-mgeneral-regs-only', '-O2', '-fno-stack-protector', '-fno-asynchronous-unwind-tables', '-fno-unwind-tables',
         '-Wall', '-Wextra', '-Wno-unused-parameter']     # (the services OpenDuet has not got take parameters they never read)


class DuetError(RuntimeError):
    pass


warnings: list[str] = []         # what the compiler warned of in the last build (shown by opencore build)


def tools() -> tuple[str, str, str]:
    clang = first('/opt/homebrew/opt/llvm/bin/clang', '/usr/local/opt/llvm/bin/clang', 'clang')
    lld = first('ld.lld', '/opt/homebrew/opt/lld/bin/ld.lld', '/opt/homebrew/opt/llvm/bin/ld.lld', '/opt/homebrew/bin/ld.lld')
    objcopy = first('/opt/homebrew/opt/llvm/bin/llvm-objcopy', '/usr/local/opt/llvm/bin/llvm-objcopy', 'llvm-objcopy')
    if not clang or not lld or not objcopy:
        raise DuetError('building OpenDuet needs clang, ld.lld and llvm-objcopy (brew install llvm lld; sudo apt install '
                        'clang lld llvm)')
    return clang, lld, objcopy


def newest_source() -> float:
    return max(f.stat().st_mtime for f in SOURCE.iterdir() if f.is_file())


def stale(driver: Path) -> bool:
    """Whether DRIVER is to be built (again): not there, or older than its sources in a checkout. Never in a release
    kit, which has no compiler and whose files' times are when it was unpacked, nor over one put there with
    "opencore replace" (NAME.built beside it)."""
    if not driver.is_file():
        return True
    if (SOURCE.parents[3] / 'prebuilt/OpenDuet').is_file() or driver.with_name(driver.name + '.built').exists():
        return False
    return driver.stat().st_mtime < newest_source()


def build(out: Path) -> Path:
    """Platform/OpenDuet into OUT: a flat arm64 image, its size a multiple of 4K (the payload goes right behind)."""
    clang, lld, objcopy = tools()
    warnings.clear()
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        objects = []
        for source in ('OpenDuet.S', 'OpenDuet.c', 'Board.S'):
            obj = work / (source + '.o')
            done = subprocess.run([clang, *FLAGS, '-c', str(SOURCE / source), '-o', str(obj)], capture_output=True,
                                  text=True)
            if done.returncode:
                raise DuetError(f'{source} did not compile:\n{done.stderr[-1500:]}')
            warnings.extend(line for line in done.stderr.splitlines() if 'warning:' in line)
            objects.append(str(obj))
        elf = work / 'OpenDuet.elf'
        done = subprocess.run([lld, '-pie', '--no-dynamic-linker', '-z', 'norelro', '-T', str(SOURCE / 'OpenDuet.ld'),
                               '-o', str(elf), *objects], capture_output=True, text=True)
        if done.returncode:
            raise DuetError(f'OpenDuet did not link:\n{done.stderr[-1500:]}')
        out.parent.mkdir(parents=True, exist_ok=True)
        # (the bss as zeros in the file: the payload goes right behind the image, never under its bss)
        done = subprocess.run([objcopy, '--set-section-flags', '.bss=alloc,load,contents', '-O', 'binary', str(elf),
                               str(out)], capture_output=True, text=True)
        if done.returncode:
            raise DuetError(f'OpenDuet was not made flat:\n{done.stderr[-1500:]}')
    image = out.read_bytes()
    image += b'\0' * (-len(image) % 4096)
    if image[56:60] != b'ARMd' or image[CONFIG_AT:CONFIG_AT + 4] != b'ODCF':
        raise DuetError('OpenDuet: the image has no arm64 header or no config block')
    out.write_bytes(image)
    return out


def configure(image: bytes, fb: tuple[int, int, int, int] | None, payload_size: int = 0, uart: int = 0,
              payload_base: int = PAYLOAD_BASE, payload_max: int = PAYLOAD_MAX, epoch: int | None = None,
              flags: int = 0) -> bytes:
    """IMAGE with its config block filled in: FB (base, width, height, stride in pixels, then the registers of the display
    units that know which picture is shown, MediaTek's) or None, the payload that
    follows it, a UART. image_size in the arm64 header is made to cover the payload, so that ABL puts nothing there."""
    if image[CONFIG_AT:CONFIG_AT + 4] != b'ODCF':
        raise DuetError('not an OpenDuet image')
    base, width, height, stride, *layers = fb or (0, 0, 0, 0)
    # (EPOCH: the time now, unless given; OpenDuet's GetTime counts on from it)
    block = CONFIG.pack(b'ODCF', 1, len(image) if payload_size else 0, payload_base, payload_max, base, width, height,
                        stride, 32, uart, flags, int(time.time()) if epoch is None else epoch)
    out = bytearray(image)
    out[CONFIG_AT:CONFIG_AT + CONFIG.size] = block
    LAYERS.pack_into(out, CONFIG_AT + CONFIG.size, *(layers + [0] * 4)[:4])
    struct.pack_into('<Q', out, 16, len(image) + payload_size + (-payload_size % 4096))
    return bytes(out)


def check_payload(payload: bytes):
    if payload and struct.unpack_from('<I', payload)[0] != OcBootImageLib.PAYLOAD_MAGIC:
        raise DuetError('the payload is not an XNUP container')
    if len(payload) > PAYLOAD_MAX - 0x1000:
        raise DuetError(f'the payload is {len(payload)} bytes; {PAYLOAD_MAX:#x} is kept for it')


def behind(duet: bytes, payload: bytes, fb: tuple[int, int, int, int] | None, payload_base: int = PAYLOAD_BASE) -> bytes:
    """OpenDuet, configured, with the payload behind it: what runs."""
    check_payload(payload)
    blob = configure(duet, fb, len(payload), payload_base=payload_base) + payload
    return blob + b'\0' * (-len(blob) % 16)


def boot_image(duet: bytes, payload: bytes, dtb: bytes, fb: tuple[int, int, int, int] | None,
               header_version: int = 1, payload_base: int = PAYLOAD_BASE, os_version: int = 0,
               cmdline: str = OcBootImageLib.CMDLINE, page: int = OcBootImageLib.PAGE) -> bytes:
    """The Android boot image, its kernel gzip(OpenDuet, configured, + the payload). The phone's device trees go
    where its own boot image keeps them: appended to the kernel (v0, v1), the dtb section (v2), or nowhere (v3, v4:
    ABL takes them from the vendor_boot partition)."""
    if header_version < 3 and dtb[:4] != b'\xd0\x0d\xfe\xed':
        raise DuetError('the device tree is not a DTB')
    blob = behind(duet, payload, fb, payload_base)
    kernel = gzip.compress(blob, 6, mtime=0)
    if header_version < 2:
        kernel += dtb
    return OcBootImageLib.android_image(kernel, header_version, dtb if header_version == 2 else b'', os_version,
                                        cmdline, page)


def in_place_of(stock: bytes, duet: bytes, payload: bytes, fb: tuple[int, int, int, int] | None,
                payload_base: int = PAYLOAD_BASE, lk: bool = False, boot: bytes = b'') -> bytes:
    """STOCK, an image this phone starts (its recovery), with OpenDuet and the payload for its kernel and RAM disk.
    Everything else stays, and the kernel is packed as the one there is, or as BOOT's where the recovery has none."""
    check_payload(payload)
    parts = OcBootImageLib.parts_of(stock)
    theirs = parts.kernel or OcBootImageLib.parts_of(boot).kernel if parts.kernel or boot else b''
    if not theirs:
        raise DuetError('this recovery has no kernel of its own')
    packing, _ = OcBootImageLib.unpack_kernel(OcLkLib.mtk_unwrap(theirs))
    if lk and OcLkLib.payload_in_ramdisk(OcBootImageLib.header_of(stock)['version']):
        kernel = configure(duet, fb, payload_base=payload_base, flags=IN_RAMDISK)
        ramdisk = payload + b'\0' * (-len(payload) % 16)
        clash = OcLkLib.overlap(OcLkLib.addresses_of(stock), len(kernel), len(ramdisk))
        if clash:
            raise DuetError(f'where this recovery is loaded: {clash}')
    else:
        kernel, ramdisk = behind(duet, payload, fb, payload_base), OcBootImageLib.RAMDISK
    kernel = OcBootImageLib.pack_kernel(packing, kernel, OcBootImageLib.appended_trees(stock))
    return OcBootImageLib.with_parts(stock, OcLkLib.mtk_like(theirs, kernel), OcLkLib.mtk_like(parts.ramdisk, ramdisk))


def lk_image(duet: bytes, payload: bytes, trees: bytes, fb: tuple[int, int, int, int] | None, header_version: int = 0,
             payload_base: int = PAYLOAD_BASE, os_version: int = 0, cmdline: str = OcBootImageLib.CMDLINE,
             page: int = OcBootImageLib.PAGE, addresses: OcLkLib.Addresses = OcLkLib.Addresses(),
             mediatek_header: bool = False) -> bytes:
    """The Android boot image for a phone whose bootloader is LK (OcLkLib). The kernel is OpenDuet alone, the payload the
    RAM disk: LK puts the device tree some 30 MiB behind the kernel, in the middle of a payload that would be there.
    TREES as the stock image has them: a QCDT table (header 0), or trees, appended to the kernel (0, 1) or in their own
    section (2)."""
    if header_version not in (0, 1, 2):
        raise DuetError(f'with header {header_version} the payload goes behind OpenDuet, as for ABL (boot_image)')
    table = trees[:4] == OcLkLib.QCDT_MAGIC
    try:
        if not OcLkLib.trees_of(trees):
            raise DuetError('the device trees are neither a QCDT table nor DTBs')
    except OcLkLib.LkError as error:
        raise DuetError(str(error)) from None
    if table and header_version:
        raise DuetError(f'a QCDT table needs HeaderVersion 0, not {header_version}')
    if not payload:
        raise DuetError('no payload for the RAM disk')
    check_payload(payload)
    ramdisk = payload + b'\0' * (-len(payload) % 16)
    clash = OcLkLib.overlap(addresses, len(duet), len(ramdisk))
    if clash:
        raise DuetError(f'where LK is told to put the image: {clash} (Booter > Fastboot > Addresses)')
    kernel = gzip.compress(configure(duet, fb, payload_base=payload_base, flags=IN_RAMDISK), 6, mtime=0)
    if not table and header_version < 2:
        kernel += trees
    if mediatek_header:
        kernel, ramdisk = OcLkLib.mtk_wrap(kernel, 'KERNEL'), OcLkLib.mtk_wrap(ramdisk, 'ROOTFS')
    return OcBootImageLib.android_image(kernel, header_version, trees if header_version == 2 else b'', os_version, cmdline,
                                        page, ramdisk, trees if table else b'', addresses)
