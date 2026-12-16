"""One EFI folder's settings as a program shows and changes them (the Darwin app): the drivers of Kernel > Add, the
boot arguments, and files of one's own in place of the built ones (a UEFI, a loader, a kernel)."""
from __future__ import annotations

import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from . import OcConfigurationLib as C

PARTS = ('uefi', 'loader', 'kernel', 'devicetree', 'root', 'identity', 'resident')


def settings(efi: Path) -> dict:
    config = C.load(efi)
    return {'product': config['Booter']['Fastboot']['Product'],
            'boot_args': ' '.join(C.boot_args(config)),
            'drivers': [{'name': d['Driver'], 'comment': d.get('Comment', ''), 'enabled': bool(d.get('Enabled'))}
                        for d in config['Kernel']['Add']]}


def change(efi: Path, enable: list[str] = (), disable: list[str] = (), boot_args: str | None = None):
    C.load(efi)                                         # (says what is wrong with the folder)
    config = C.read(efi / C.CONFIG)
    added = config.get('Kernel', {}).get('Add', [])
    unknown = set(enable) | set(disable)
    unknown -= {d.get('Driver') for d in added}
    if unknown:
        raise C.ConfigError(f'no such driver in Kernel > Add: {", ".join(sorted(unknown))}')
    for driver in added:
        if driver.get('Driver') in enable:
            driver['Enabled'] = True
        if driver.get('Driver') in disable:
            driver['Enabled'] = False
    if boot_args is not None:
        C.set_boot_args(config, boot_args.split())
        # the arguments are the owner's word on the flash write, as in `configure` (OpenCoreSetup): ufs_write=1 typed
        # here turns AllowFlashWrite on, removing it turns it off; the validator still wants var_apfs=1 and root_apfs=
        config['Misc']['Security']['AllowFlashWrite'] = any(
            a.startswith('ufs_write=') and a != 'ufs_write=0' for a in boot_args.split())
    C.save(efi, config)


def part_of(efi: Path, part: str) -> Path:
    config = C.load(efi)
    return efi / {'uefi': config['UEFI']['Driver'], 'loader': config['Booter']['Loader']['Path'],
                  'kernel': config['Kernel']['Path'], 'devicetree': config['UEFI']['DeviceTree'],
                  # (Darwin's own: the small image the kernel starts from, and the iPhone's device tree it takes its
                  # identity from -- both from the builder's IPSW, so there is none in a build until one is given)
                  'root': config['Kernel']['RootImage'], 'identity': config['Kernel']['Identity'],
                  # (the boot volume of a boot from the flash: the kernel's root, md0, with the small image beside it)
                  'resident': config['Kernel']['Resident'] or C.RESIDENT}[part]


def looks_right(part: str, data: bytes) -> bool:
    if part == 'loader':
        return data[:2] == b'MZ'                        # (an EFI program)
    if part == 'kernel':
        return data[:4] == b'\xcf\xfa\xed\xfe'          # (a 64-bit Mach-O)
    if part == 'devicetree':
        return data[:4] == b'\xd0\x0d\xfe\xed'
    if part == 'identity':
        return data[:4] == IDENTITY_MAGIC
    if part in ('root', 'resident'):
        return data[32:36] == b'NXSB'                  # (an APFS container)
    return len(data) >= 4096                            # (a UEFI firmware: no one magic)


def own_files(efi: Path) -> dict[str, bytes]:
    """The parts put there with replace(), to be put back after a build made the folder again."""
    if not (efi / C.CONFIG).is_file():
        return {}
    found = {}
    for part in PARTS:
        target = part_of(efi, part)
        if target.is_file() and target.with_name(target.name + '.built').is_file():
            found[part] = target.read_bytes()
    return found


def use_resident(efi: Path):
    """Kernel > Resident names the file, once there is one (the config says '' until then)."""
    config = C.load(efi)
    if not config['Kernel']['Resident']:
        config['Kernel']['Resident'] = C.RESIDENT
        C.save(efi, config)


def put_back(efi: Path, own: dict[str, bytes]):
    for part, data in own.items():
        target = part_of(efi, part)
        kept = target.with_name(target.name + '.built')
        if target.is_file():
            shutil.copy2(target, kept)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if not kept.exists():
            kept.write_bytes(b'')                       # (nothing was there: the mark that this one is ours)
        if part == 'resident':
            use_resident(efi)


IDENTITY_MAGIC = b'IDNT'


def board_of(ipsw: zipfile.ZipFile, product: str) -> str | None:
    """The board an IPSW's BuildManifest gives a product type (iPhone12,1: n104ap), or None when it does not say."""
    try:
        manifest = plistlib.loads(ipsw.read('BuildManifest.plist'))
    except (KeyError, ValueError, plistlib.InvalidFileException):
        return None
    for each in manifest.get('BuildIdentities', []):
        info = each.get('Info', {})
        if info.get('DeviceClass') and product in manifest.get('SupportedProductTypes', []):
            return info['DeviceClass']
    return None


def identity_of(file: Path, model: str | None = None) -> bytes:
    """What the loader takes as Darwin's identity (an IDNT blob), made of FILE: a blob as it is, an iPhone's device tree
    (DeviceTree.bin), its IM4P from an IPSW, or the IPSW itself (MODEL: which of its iPhones, n104ap)."""
    data = file.read_bytes()
    if data[:4] == IDENTITY_MAGIC:
        return data
    maker = Path(__file__).resolve().parents[3] / 'arch/arm64/boot/mkidentity.py'
    if not maker.is_file():
        raise C.ConfigError('no identity can be made here (arch/arm64/boot/mkidentity.py is not in this copy)')
    with tempfile.TemporaryDirectory() as work:
        source = file
        if zipfile.is_zipfile(file):
            with zipfile.ZipFile(file) as ipsw:
                trees = sorted(n for n in ipsw.namelist() if re.fullmatch(r'Firmware/all_flash/DeviceTree\.[a-z0-9]+\.im4p', n))
                board = board_of(ipsw, model) if model and re.fullmatch(r'iP[a-z]+\d+,\d+', model) else model
                chosen = [n for n in trees if board is None or n.split('.')[1] == board.lower()]
                if len(chosen) != 1:
                    raise C.ConfigError(f'{file.name}: which iPhone? it has {", ".join(n.split(".")[1] for n in trees) or "none"}')
                source = Path(work) / Path(chosen[0]).name
                source.write_bytes(ipsw.read(chosen[0]))
        out = Path(work) / 'identity.bin'
        done = subprocess.run([sys.executable, str(maker), '--blob', str(out), str(source)], capture_output=True, text=True)
        if done.returncode != 0 or not out.is_file():
            raise C.ConfigError(f'{file.name}: no identity made of {source.name}: {(done.stderr or done.stdout).strip()[-200:]}')
        return out.read_bytes()


def replace(efi: Path, part: str, file: Path, model: str | None = None):
    """FILE as the folder's PART from now on; the one it replaces is kept beside it as NAME.built."""
    if part not in PARTS:
        raise C.ConfigError(f'what can be replaced: {", ".join(PARTS)}')
    data = identity_of(file, model) if part == 'identity' else file.read_bytes()
    if not looks_right(part, data):
        raise C.ConfigError(f'{file.name}: not a {part}')
    target = part_of(efi, part)
    kept = target.with_name(target.name + '.built')
    if not kept.exists():
        if target.is_file():
            shutil.copy2(target, kept)
        else:
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(b'')                       # (nothing was there: the mark that this one is ours)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    if part == 'resident':
        use_resident(efi)
