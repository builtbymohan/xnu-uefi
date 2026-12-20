"""opencore pack, boot, run, log: the EFI folder as the one image `fastboot boot` takes, started from RAM.

  boot.img = Android boot image ( gzip( OpenDuet + payload ) + the phone's device trees )
  payload  = XNUP: the loader, the kernel, the RAM disk (or Darwin's root), the identity, and boot-args

fastboot boot puts it in RAM; ABL starts OpenDuet as it would start Linux, with the phone's device tree. OpenDuet maps
the free memory, puts the payload where the loader looks, gives it a small UEFI and starts it; the loader starts the
kernel. No Mu-Silicium, nothing per phone, nothing written to the phone: a restart brings Android back.
"""
from __future__ import annotations

import hashlib
import struct
import time
import zlib
from pathlib import Path

from Library import (OcAvbLib, OcBootImageLib, OcBootLogoLib, OcDarwinLib, OcDualLib, OcDuetLib, OcLkLib,
                     OcSmbiosLib, OcUsbLib)
from Library import OcConfigurationLib as C
from Library.OcAdbLib import HELP, Device

from .OpenCoreUi import Stop, say, yes

LOGO = Path(__file__).resolve().parents[2] / 'Resources' / 'Darwin.png'      # Darwin's mark, the default boot logo
LOADER_PICKER = False            # the menu on the phone's screen (arch/arm64/boot/src/picker.c): off for now


def size_text(n: int) -> str:
    """N bytes said as people read it: 512 bytes, 37 KiB, 96 MiB."""
    if n < 1024:
        return f'{n} bytes'
    if n < 1 << 20:
        return f'{n / 1024:.0f} KiB'
    return f'{n / (1 << 20):.1f} MiB'.replace('.0 MiB', ' MiB')


def _duet_lines(inner: bytes, ramdisk: bytes = b'') -> list[str]:
    """OpenDuet's config block and the payload behind it, or in the image's RAMDISK, as describe says them."""
    (_, version, payload_at, base, room, fb, width, height, stride, bpp, uart,
     flags, epoch) = OcDuetLib.CONFIG.unpack_from(inner, OcDuetLib.CONFIG_AT)
    in_ramdisk = flags & OcDuetLib.IN_RAMDISK
    lines = [f'OpenDuet config v{version}: payload ' + ('in the RAM disk' if in_ramdisk else f'at +{payload_at:#x}')
             + f' to {base:#x} (room {size_text(room)}), '
             + (f'screen {width}x{height} stride {stride} at {fb:#x}' if fb else
                f'screen {width}x{height}, its address only if the bootloader tells it' if width else 'no screen given (no GOP: Booter > Loader > FramebufferBase and UEFI > Output)')
             + (f', UART {uart:#x}' if uart else ''),
             'clock: ' + (time.strftime('%Y-%m-%d %H:%M:%S UTC, when it was packed', time.gmtime(epoch)) if epoch
                          else 'none (GetTime unsupported)')]
    if payload_at or in_ramdisk:
        try:
            for name, data in OcBootImageLib.payload_entries(ramdisk if in_ramdisk else inner[payload_at:]):
                shown = data.rstrip(b'\0').decode(errors='replace') if name in ('cmdline', 'usb') else size_text(len(data))
                lines.append(f'  {name:12} {shown}')
        except OcBootImageLib.ImageError as error:
            lines.append(f'  payload: {error}')
    return lines


def describe(image: bytes) -> list[str]:
    """What a boot image holds, line by line: its header, OpenDuet's config and payload (or what the kernel is, for a
    stock image), the device trees, the AVB footer (opencore info boot.img)."""
    h = OcBootImageLib.header_of(image)
    lines = [f'header v{h["version"]}, page {h["page"]}, kernel {size_text(h["kernel_size"])}, '
             f'ramdisk {size_text(h["ramdisk_size"])}, {size_text(len(image))} in all',
             f'os_version {h["os_version"]:#x} ({OcBootImageLib.os_version_text(h["os_version"]) or "none"}), '
             f'cmdline "{h["cmdline"]}"']
    kernel = image[h['page']:h['page'] + h['kernel_size']]
    ramdisk_at = h['page'] + -(-h['kernel_size'] // h['page']) * h['page']
    ramdisk = OcLkLib.mtk_unwrap(image[ramdisk_at:ramdisk_at + h['ramdisk_size']])
    if kernel[:4] == OcLkLib.MTK_MAGIC:
        lines.append('MediaTek\'s header on the kernel and the RAM disk')
        kernel = OcLkLib.mtk_unwrap(kernel)
    at = OcLkLib.addresses_of(image)
    if h['version'] < 3:
        lines.append(f'addresses: kernel {at.kernel:#x}, RAM disk {at.ramdisk:#x}, tags {at.tags:#x}')
    trees = b''
    inner = kernel
    if kernel[:2] == b'\x1f\x8b':
        inflate = zlib.decompressobj(31)
        try:
            inner = inflate.decompress(kernel)
            trees = inflate.unused_data
        except zlib.error as error:
            lines.append(f'the kernel does not inflate: {error}')
    if inner[OcDuetLib.CONFIG_AT:OcDuetLib.CONFIG_AT + 4] == b'ODCF':
        lines += _duet_lines(inner, ramdisk)
    elif inner[56:60] == b'ARMd':
        # (a stock image: Linux's arm64 Image, its trees after it when they are appended)
        lines.append('kernel: an arm64 Linux image, not OpenDuet (a stock boot image)')
        trees = trees or OcBootImageLib.stock_dtbs(image)
    elif kernel:
        lines.append('kernel: not OpenDuet, not an arm64 Linux image')
    else:
        lines.append('kernel: none (a header 3 or 4 image with its kernel elsewhere)')
    if h['version'] == 2 or h['dt_size']:
        trees = OcBootImageLib.stock_dtbs(image)
    table = trees[:4] == OcLkLib.QCDT_MAGIC
    count = len(OcLkLib.trees_of(trees if table else trees[max(trees.find(OcBootImageLib.DTB_MAGIC), 0):]))
    lines.append(f'device trees: {count} ({size_text(len(trees))}' + (
                     f', a QCDT table of {len(OcLkLib.qcdt_entries(trees))} boards, for LK)' if table else ')') if count else
                 'device trees: none' + (' (vendor_boot\'s)' if h['version'] >= 3 else ''))
    try:
        footer = OcAvbLib.read_footer(image)
    except OcAvbLib.AvbError as error:
        return lines + [f'AVB footer: not readable ({error})']
    if footer:
        lines.append(f'AVB footer: partition {size_text(footer["partition_size"])}, image {size_text(footer["image_size"])}')
        lines += [f'  {k} = {v}' for k, v in footer['properties'].items()]
        lines += [f'  kernel cmdline: {c}' for c in footer['kernel_cmdline']]
    else:
        lines.append('AVB footer: none')
    return lines


def payload_of(efi: Path, extra_args: list[str] | None = None, with_loader: bool = True,
               loader: bytes | None = None, base: int | None = None, squeeze: bool = False) -> bytes:
    """The XNUP payload of the EFI folder (without the loader when the resident loader already runs). LOADER/BASE:
    a prebuilt loader and where it looks, when the folder's own address is not free on the phone (chosen_loader).
    SQUEEZE: the ramdisk and resident entries LZ4-squeezed (OcBootImageLib.squeezed) -- the loader in the
    payload must be one that inflates them, so only a compose that needs the room asks (dual, plain)."""
    errors, _ = C.validate(efi, payload_at=base)
    if errors:
        raise Stop('The EFI folder is not ready:\n  ' + '\n  '.join(errors))
    config = C.load(efi)
    kernel = config['Kernel']
    entries = ([('loader.efi', loader if loader is not None
                 else (efi / config['Booter']['Loader']['Path']).read_bytes())] if with_loader else []) + \
        [('kernel', (efi / kernel['Path']).read_bytes())]
    # (the USB recipe OpenDuet offers the loader: without it usb_find finds nothing, no port is
    # offered, and adb is dead at the picker and under Darwin alike -- chenfeng dual 2026-12-20,
    # where only uefi_alone carried it. Every payload carries it, kernel or none)
    driver = OcUsbLib.entry(config['UEFI'].get('Usb', {}))
    if driver:
        entries.append((OcUsbLib.ENTRY, driver))
    ramdisk = C.ramdisk_of(efi, config)
    if ramdisk is not None:
        entries.append(OcBootImageLib.squeezed('ramdisk', ramdisk.read_bytes()) if squeeze
                       else ('ramdisk', ramdisk.read_bytes()))
    if ramdisk is not None and ramdisk == efi / kernel['RootImage'] and (efi / kernel['Identity']).is_file():
        entries.append(('identity', (efi / kernel['Identity']).read_bytes()))
    if kernel['Resident']:
        # (the image the loader copies to its resident place: the root, md0, and the RAM disk md1 -- what was sent over
        # USB to a resident loader, here in the payload: a Darwin system on the phone's flash, its RAM part)
        entries.append(OcBootImageLib.squeezed('resident', (efi / kernel['Resident']).read_bytes()) if squeeze
                       else ('resident', (efi / kernel['Resident']).read_bytes()))
    if kernel['BootLogo']:
        # (the picture iBoot shows, from the builder's own IPSW: the loader draws it and keeps the screen quiet)
        entries.append(('bootlogo', OcBootLogoLib.from_source(efi / kernel['BootLogo'])))
    if kernel['ImportBoard']:
        board, why = C.board_data(efi, config)
        if board is not None:
            entries.append(('board', board))
        else:
            # (validate refuses this first; here too, so no compose path ships a payload with the
            # board silently missing -- chenfeng 2026-12-20)
            raise Stop(f'Kernel > ImportBoard: the board is not put into the image: {why}')
    # (the identity first: one of the same name among the boot arguments wins)
    given = OcSmbiosLib.boot_args(config['PlatformInfo']['Generic']) + C.boot_args(config)
    if config['Misc']['Debug']['ReturnAfter']:
        given.append(f'loader_return_after={config["Misc"]["Debug"]["ReturnAfter"]}')
    # (beside Android, where the picker is what the volume key leads to)
    if LOADER_PICKER and 'dualboot=1' in (extra_args or []):
        given += C.picker_args(efi, config)
    arguments = C.with_bootcpu(C.arguments(given + (extra_args or []),
                                           config['Misc']['Security']['AllowFlashWrite']))
    if not kernel['BootLogo'] and not any(a in ('-v', '-x', '-s') for a in arguments) and LOGO.is_file():
        # (Darwin's own mark for a start that does not ask for the log on the screen: the loader draws it, with the
        # kernel's progress bar under it; Kernel > BootLogo names another)
        entries.append(('bootlogo', OcBootLogoLib.from_source(LOGO)))
    if ramdisk is not None and not any(a.startswith('rd=') for a in arguments):
        arguments.append('rd=md0')
    return OcBootImageLib.payload(entries, ' '.join(arguments))


def screen_of(config: dict) -> tuple[int, ...] | None:
    fb_base, output = config['Booter']['Loader']['FramebufferBase'], config['UEFI']['Output']
    # (an address of 0: OpenDuet takes the one the bootloader tells, where it does)
    return (fb_base, output['Width'], output['Height'], output['Stride'] or output['Width'], *output.get('Layers', [])) \
        if output['Width'] and output['Height'] else None


def duet_of(efi: Path) -> bytes:
    """The folder's UEFI, built first where its sources are newer."""
    uefi = C.load(efi)['UEFI']
    driver = efi / uefi['Driver']
    if uefi['Driver'] == C.DUET and OcDuetLib.stale(driver):
        # (OpenDuet made again when its sources are newer, as opencore build does: a pack after a change to it
        # otherwise sent the one built before)
        say(f'  OpenDuet sources are newer than {driver}: building it again')
        try:
            OcDuetLib.build(driver)
            say(f'  OpenDuet built again: {driver}')
        except OcDuetLib.DuetError as error:
            raise Stop(str(error))
    return driver.read_bytes()


def darwin_of(efi: Path, extra_args: list[str] | None = None, darwin: Path | None = None,
              squeeze: bool = False) -> bytes:
    """OpenDuet with the folder's payload behind it, without a boot image around them (Library/OcDualLib.py)."""
    base, loader = chosen_loader(efi, darwin)
    payload_blob = payload_of(efi, extra_args, loader=loader, base=base, squeeze=squeeze)
    config = C.load(efi)
    try:
        return OcDuetLib.behind(duet_of(efi), payload_blob, screen_of(config), base)
    except OcDuetLib.DuetError as error:
        raise Stop(str(error))


def image_of(efi: Path, payload_blob: bytes, out: Path, base: int | None = None) -> Path:
    """BASE: where the payload goes, when not where the config says (pack_uefi's loaders)."""
    config = C.load(efi)
    uefi = config['UEFI']
    base = base or uefi['PayloadBase']
    fb = screen_of(config)
    duet = duet_of(efi)
    fastboot = config['Booter']['Fastboot']
    try:
        dtb = efi / uefi['DeviceTree']
        trees = dtb.read_bytes() if dtb.is_file() else b''
        given = (fastboot['HeaderVersion'], base, fastboot['OsVersion'], fastboot['Cmdline'],
                 fastboot['PageSize'])
        if C.is_lk(config) and OcLkLib.payload_in_ramdisk(fastboot['HeaderVersion']):
            at = fastboot.get('Addresses', {})
            addresses = OcLkLib.Addresses(at.get('Kernel', 0), at.get('RamDisk', 0), at.get('Tags', 0))
            image = OcDuetLib.lk_image(duet, payload_blob, trees, fb, *given, addresses, fastboot.get('MediaTekHeader', False))
        else:
            image = OcDuetLib.boot_image(duet, payload_blob, trees, fb, *given)
        avb = fastboot['Avb']
        if avb['Footer']:
            image = OcAvbLib.hash_footer(image, avb['PartitionSize'], avb['Properties'], avb['KernelCmdline'])
    except (OcDuetLib.DuetError, OcAvbLib.AvbError, OcBootImageLib.ImageError) as error:
        raise Stop(str(error))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(image)
    return out


def pack(efi: Path, out: Path, extra_args: list[str] | None = None, darwin: Path | None = None) -> Path:
    """The one image fastboot boot takes: the loader starts the kernel from it, once."""
    base, loader = chosen_loader(efi, darwin)
    return image_of(efi, payload_of(efi, extra_args, loader=loader, base=base), out, base)


def pack_resident(efi: Path, out: Path, darwin: Path | None = None) -> Path:
    """The loader alone, told to stay and take commands over USB (fastboot protocol): kernels are then sent to it and
    their logs fetched back, as Darwin's ./bench does."""
    base, loader = chosen_loader(efi, darwin)           # (the folder validated first, as for a boot)
    driver = OcUsbLib.entry(C.load(efi)['UEFI'].get('Usb', {}))
    return image_of(efi, OcBootImageLib.payload(
        [('loader.efi', loader), *([(OcUsbLib.ENTRY, driver)] if driver else [])], usb=True), out, base)


def loaders_of(efi: Path, darwin: Path | None) -> list[tuple[int, bytes]]:
    """(where it looks for its payload, the loader): the folder's, then the ones a kit has for phones whose RAM is not
    free there (prebuilt/loaders/BASE.efi, tools/opencore-kit.py)."""
    config = C.load(efi)
    own = efi / config['Booter']['Loader']['Path']
    found = [(config['UEFI']['PayloadBase'], own.read_bytes())] if own.is_file() else []
    for path in sorted((darwin / 'prebuilt/loaders').glob('*.efi'), reverse=True) if darwin else []:
        found.append((int(path.stem, 16), path.read_bytes()))
    return found


def chosen_loader(efi: Path, darwin: Path | None = None) -> tuple[int, bytes]:
    """(where it looks for its payload, the loader) for an image with the kernel in it: the folder's own, or a kit's
    prebuilt one where the phone's RAM is not free at the config's PayloadBase -- as uefi_alone chooses for the UEFI
    alone. Without this, pack/install refused chenfeng (PayloadBase 0xf0000000 in trust_ui_vm_region) though
    opencore uefi had already fallen back to prebuilt/loaders/d0000000.efi."""
    why: list[str] = []
    loaders = loaders_of(efi, darwin or OcDarwinLib.find(None))
    for base, loader in loaders:
        errors, _ = C.validate(efi, payload_at=base)
        if not errors:
            if base != loaders[0][0]:
                say(f'  the loader for {base:#x}: the phone\'s RAM is not free at {loaders[0][0]:#x}')
            return base, loader
        why += [e for e in errors if e not in why]
    raise Stop('The EFI folder is not ready:\n  ' + '\n  '.join(why or ['there is no loader (BOOT/BOOTAA64.EFI)']))


def uefi_alone(efi: Path, darwin: Path | None = None, free=lambda base: True, cmdline: str = '') -> tuple[int, bytes]:
    """(its address, the payload) of OpenDuet and the loader with no kernel: for a phone Darwin's kernel does not run on,
    or while there is none. The loader shows itself and waits for a kernel over USB. FREE(address): whether the phone's
    RAM is free there."""
    why: list[str] = []
    loaders = loaders_of(efi, darwin)
    for base, loader in loaders:
        errors, _ = C.validate(efi, uefi_at=base)
        if not errors and free(base):
            if base != loaders[0][0]:
                say(f'  the loader for {base:#x}: the phone\'s RAM is not free at {loaders[0][0]:#x}')
            elif base != C.PAYLOAD_BASE:
                # (the folder's own loader is built for PAYLOAD_BASE unless it was made otherwise: at another
                # address it does not find the payload, and the UEFI sits on its logo answering nothing --
                # chenfeng, where 0xf0000000 is reserved and the loader for 0xd0000000 is a kit's prebuilt one)
                say(f'  warning: PayloadBase {base:#x} is not {C.PAYLOAD_BASE:#x}, where the folder\'s loader '
                    'looks for its payload; if it was not built for this address, the UEFI will not answer adb. '
                    'Leave PayloadBase at '
                    f'{C.PAYLOAD_BASE:#x} and give a kit with prebuilt/loaders/{base:x}.efi (--darwin)')
            driver = OcUsbLib.entry(C.load(efi)['UEFI'].get('Usb', {}))
            return base, OcBootImageLib.payload([('loader.efi', loader), *([(OcUsbLib.ENTRY, driver)] if driver else [])],
                                                cmdline, usb=True)
        why += [e for e in errors or [f'the phone\'s RAM is not free at {base:#x}, where this loader looks'] if e not in why]
    raise Stop('The UEFI was not made:\n  ' + '\n  '.join(why or ['there is no loader (BOOT/BOOTAA64.EFI)']))


def pack_uefi(efi: Path, out: Path, darwin: Path | None = None, free=lambda base: True) -> Path:
    base, payload_blob = uefi_alone(efi, darwin, free)
    return image_of(efi, payload_blob, out, base)


def for_place(efi: Path, target: str, stock: bytes, base: int | None, payload_blob: bytes, boot: bytes = b'',
              pick: bytes = b'') -> bytes:
    """What goes into the partition the recovery is started from (OcRecoveryLib.Place), from STOCK, all of what is in it
    now. 'recovery': the UEFI in the recovery's place, packed as BOOT's kernel where the recovery has none. 'boot': PICK
    (OpenPick) before Android and the UEFI."""
    config = C.load(efi)
    base = base or config['UEFI']['PayloadBase']
    lk, screen = C.is_lk(config), screen_of(config)
    try:
        if target == 'boot':
            darwin = OcDuetLib.behind(duet_of(efi), payload_blob, screen, base)
            image = OcDualLib.compose(pick, stock, darwin, versions=(0, 1, 2, 3, 4), lk=lk)
        else:
            image = OcDuetLib.in_place_of(stock, duet_of(efi), payload_blob, screen, base, lk, boot)
        if len(image) > len(stock):
            raise Stop(f'It does not fit: {size_text(len(image))}, and {target} takes {size_text(len(stock))}. Nothing was '
                       'written')
        return OcAvbLib.sealed(image, stock, target)
    except (OcDuetLib.DuetError, OcDualLib.DualError, OcAvbLib.AvbError, OcBootImageLib.ImageError, OcLkLib.LkError) as error:
        raise Stop(f'Nothing was written: {error}')


def check_place(image: bytes, stock: bytes, target: str) -> list[str]:
    """IMAGE, packed for TARGET's place, checked against STOCK before anything is written: the header the
    bootloader reads (version, page, os_version, command line) unchanged, a kernel that decompresses to
    OpenDuet, and an AVB hash footer whose digest is the image's. Stop on any of those; the lines returned
    say what was packed. A ramdisk-only stock recovery (GKI: started with boot's kernel) is named, not
    refused: the image puts OpenDuet in the recovery kernel slot with a dummy ramdisk, so a bootloader that
    always takes the kernel from boot for a recovery start never runs it -- Linux boots with no init and the
    phone drops to fastboot with the misc note still set (chenfeng, 2026-12-20, stock-format image included).
    tools/verify-recovery-install.py compares the whole diff, vbmeta and vendor_boot included, off the phone."""
    try:
        was, now = OcBootImageLib.header_of(stock), OcBootImageLib.header_of(image)
        parts = OcBootImageLib.parts_of(image)
        packing, kernel = OcBootImageLib.unpack_kernel(OcLkLib.mtk_unwrap(parts.kernel))
    except OcBootImageLib.ImageError as error:
        raise Stop(f'Nothing was written: the packed image does not read back ({error})')
    for field in ('version', 'page', 'os_version', 'cmdline'):
        if was[field] != now[field]:
            raise Stop(f'Nothing was written: the packed image changed the header {field} '
                       f'({was[field]!r} to {now[field]!r})')
    if kernel[OcDuetLib.CONFIG_AT:OcDuetLib.CONFIG_AT + 4] != b'ODCF':
        raise Stop('Nothing was written: the packed kernel does not decompress to OpenDuet')
    if len(image) > len(stock):
        raise Stop(f'Nothing was written: {size_text(len(image))} does not fit in {size_text(len(stock))}')
    lines = [f'header v{now["version"]}, kernel {size_text(now["kernel_size"])} '
             f'({packing or "plain"}, {size_text(len(kernel))} unpacked), ramdisk {size_text(now["ramdisk_size"])}']
    try:
        footer = OcAvbLib.read_footer(image)
    except OcAvbLib.AvbError as error:
        raise Stop(f'Nothing was written: the AVB footer does not read back ({error})')
    if footer:
        original, offset, size = struct.unpack_from('>QQQ', image[-64 + 12:])
        for tag, body in OcAvbLib.descriptors(image[offset:offset + size]):
            if tag != OcAvbLib.HASH_TAG:
                continue
            image_size, algorithm, name_len, salt_len, digest_len, _ = struct.unpack_from('>Q32sIIII', body, 16)
            at = 16 + 8 + 32 + 16 + 60
            name = body[at:at + name_len].decode(errors='replace')
            salt = body[at + name_len:at + name_len + salt_len]
            digest = body[at + name_len + salt_len:at + name_len + salt_len + digest_len]
            if algorithm.split(b'\0')[0] == b'sha256' and \
                    hashlib.sha256(salt + image[:image_size]).digest() != digest:
                raise Stop(f'Nothing was written: the AVB hash descriptor for {name!r} does not match the image')
            lines.append(f'AVB footer: hash descriptor for {name!r}, image {size_text(original)}, digest checked')
    else:
        lines.append('AVB footer: none (the stock partition has none either)' if not OcAvbLib.read_footer(stock)
                     else 'AVB footer: none, though the stock partition has one')
    if target == 'recovery' and not was['kernel_size']:
        lines.append('the stock recovery has no kernel of its own (GKI, started with boot\'s kernel): this image '
                     'relies on the bootloader using a kernel placed in recovery. If it always takes boot\'s, '
                     'OpenDuet never runs and the phone loops to fastboot; the copy in Download/Darwin-backup '
                     'goes back with fastboot flash recovery. Compare first: tools/verify-recovery-install.py')
    return lines


def logs_of(efi: Path) -> Path:
    return efi / C.load(efi)['Misc']['Debug']['Logs']


# --- the phone -------------------------------------------------------------------------------
def to_bootloader(device: Device, product: str):
    """The phone into its own bootloader (from Android if it is there), and only if it is this EFI's phone, unlocked."""
    state = device.state()
    if state == 'android':
        say('  restarting the phone into its bootloader')
        device.run('adb', ['reboot', 'bootloader'])
        # (a POCO X5 Pro took over a minute to show up in fastboot on a Mac)
        for _ in range(60):
            if device.state() == 'fastboot':
                break
            time.sleep(2)
        state = device.state()
    if state != 'fastboot':
        raise Stop(HELP.get(state, f'the phone is {state}, not in its bootloader'))
    said = device.getvar('product')
    names = [n.strip() for n in product.split(',') if n.strip()]
    if said not in names:
        raise Stop(f'This phone says it is "{said}", the EFI is for "{product}": nothing was started. If it is the same '
                   f'phone under its bootloader\'s own name, add it: Booter > Fastboot > Product "{product},{said}"')
    unlocked = device.getvar('unlocked').lower()
    if unlocked in ('no', 'false', '0'):
        raise Stop('The bootloader is locked: fastboot boot needs it unlocked')
    if not unlocked:
        say('  the bootloader does not say whether it is unlocked; trying')


def fits(device: Device, image: Path):
    """Stop before sending an image larger than the bootloader takes in one go (fastboot boot does not split it)."""
    said = device.getvar('max-download-size')
    try:
        limit = int(said, 0)
    except ValueError:
        return
    if limit and image.stat().st_size > limit:
        raise Stop(f'{image.name} is {image.stat().st_size >> 20} MiB; this bootloader takes {limit >> 20} MiB at most. '
                   'Booter > Fastboot > Avb > PartitionSize 0 makes the image no larger than it needs to be')


def fastboot(device: Device, args: list[str], timeout: int = 60, what: str = '') -> str:
    status, text = device.run('fastboot', args, timeout)
    if status or 'FAILED' in text:
        raise Stop(f'{what or "fastboot " + args[0]} failed:\n{text.strip()[-500:]}')
    return text


def boot(device: Device, efi: Path, ask, secs: int | None = None) -> int:
    """SECS: the kernel comes back to the loader after that many seconds, and the loader keeps both logs in the phone's
    logdump partition before it resets (opencore log reads them from Android)."""
    config = C.load(efi)
    extra = [f'loader_return_after={secs}', f'epoch={int(time.time())}'] if secs else []
    image = pack(efi, efi.parent / 'boot.img', extra)
    say(f'  {image} ({image.stat().st_size >> 20} MiB)')
    product = config['Booter']['Fastboot']['Product']
    if not yes(ask, f'Boot it on the {product} now, from RAM?'):
        say('Nothing was started.')
        return 0
    to_bootloader(device, product)
    fits(device, image)
    fastboot(device, ['boot', str(image)], 120, 'fastboot boot')
    say('Sent. The phone runs from RAM: the loader\'s frame, then the kernel\'s log. A reboot brings Android back.')
    if secs:
        say(f'In about {secs} s the kernel comes back, the log goes to the logdump partition and the phone restarts; '
            'in Android, "opencore log" brings it here.')
    return 0


def wait_for_loader(device: Device, why: str):
    for _ in range(45):
        if device.state() == 'loader':
            return
        time.sleep(2)
    raise Stop(why)


def run_resident(device: Device, efi: Path, secs: int, log: Path) -> tuple[str, bool]:
    """The kernel through the resident loader for SECS, its log into LOG: (the loader's result, whether a log came)."""
    config = C.load(efi)
    resident = pack_resident(efi, log.parent / 'resident.img')
    payload = log.parent / 'run.payload'
    payload.write_bytes(payload_of(efi, [f'loader_return_after={secs}', f'epoch={int(time.time())}'], with_loader=False))
    to_bootloader(device, config['Booter']['Fastboot']['Product'])
    say('  starting the loader')
    fits(device, resident)
    fastboot(device, ['boot', str(resident)], 120, 'fastboot boot')
    wait_for_loader(device, 'The loader did not come up on USB: this UEFI may not give it a USB device (--via logdump, '
                            'root in Android). Hold power 15 s for Android.')
    said = device.getvar('board')
    name = config['PlatformInfo']['Phone']['Codename']
    if said and said != name:
        say(f'  warning: the loader took the phone for "{said}", not "{name}"')
    fits(device, payload)                               # (the loader's own limit, now)
    fastboot(device, ['stage', str(payload)], 300, 'sending the kernel')
    fastboot(device, ['oem', 'run'], 30, 'starting the kernel')
    say(f'  the kernel runs; it comes back in {secs} s')
    deadline, result = time.time() + secs + 120, ''
    while time.time() < deadline:
        result = device.getvar('result', 15)
        if result and 'running' not in result:
            break
        time.sleep(3)
    fetched = False
    try:
        fastboot(device, ['oem', 'log'], 30)
        fastboot(device, ['get_staged', str(log)], 120)
        log.write_bytes(log.read_bytes().replace(b'\0', b''))
        fetched = log.is_file() and log.stat().st_size > 0
    except Stop:
        pass
    device.run('fastboot', ['reboot'], 20)
    return result, fetched


def run(device: Device, efi: Path, ask, secs: int = 60) -> int:
    """The kernel run through the resident loader, and its log brought back: what the screen showed, as text."""
    product = C.load(efi)['Booter']['Fastboot']['Product']
    if not yes(ask, f'Run the kernel on the {product} for {secs} s from RAM and bring its log back?'):
        say('Nothing was started.')
        return 0
    logs = logs_of(efi)
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / time.strftime('run-%Y%m%d-%H%M%S.log')
    result, fetched = run_resident(device, efi, secs, log)
    say(f'  result: {result or "no answer (the kernel hung, or the phone reset)"}')
    if not fetched:
        say('  no log came back')
        return 1
    lines = log.read_text(errors='replace').splitlines()
    say(f'  log: {log} ({len(lines)} lines); its end:\n')
    for line in lines[-25:]:
        say('    ' + line)
    say('\nThe phone was sent back to Android.')
    return 0


# --- logdump ---------------------------------------------------------------------------------
def fetch_logdump(device: Device) -> str:
    """The loader's and the kernel's log of the last run, as the loader kept them in the logdump partition. Read with
    root, read only."""
    blob = b''
    for where in ('/dev/block/by-name/logdump', '/dev/block/bootdevice/by-name/logdump'):
        blob = device.su_bytes(f'cat {where}', 300)
        if blob:
            break
    if not blob:
        raise Stop('The partition logdump could not be read: no root given, or no such partition')
    text = blob.split(b'\0\0\0\0', 1)[0].replace(b'\0', b'').decode('utf-8', 'replace')
    if not text.strip():
        raise Stop('logdump is empty: no run has kept its log there yet (opencore boot EFI --secs 60)')
    return text


def keep_log(text: str, out: Path, stem: str = 'logdump') -> Path:
    """TEXT kept in OUT as STEM-date-time.log; a second log in the same second gets -2, -3, ..."""
    out.mkdir(parents=True, exist_ok=True)
    base = time.strftime(f'{stem}-%Y%m%d-%H%M%S')
    log, n = out / f'{base}.log', 2
    while log.exists():
        log, n = out / f'{base}-{n}.log', n + 1
    log.write_text(text)
    return log


def read_log(device: Device, out: Path, ask) -> int:
    if device.state() != 'android':
        raise Stop(HELP.get(device.state(), 'The log is read from the phone in Android'))
    if not yes(ask, 'Read the logdump partition with root (read only; the phone may ask to allow it)?'):
        say('Nothing was read.')
        return 0
    text = fetch_logdump(device)
    log = keep_log(text, out)
    lines = text.splitlines()
    say(f'  {log} ({len(lines)} lines); its end:\n')
    for line in lines[-30:]:
        say('    ' + line)
    return 0
