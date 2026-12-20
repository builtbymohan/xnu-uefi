"""config.plist: where it is, what it holds, and how it is read and checked, as OpenCorePkg's OcConfigurationLib and
ocvalidate do it. Docs/Configuration.md says what each key means; Docs/Sample.plist has every key.

The sections are OpenCore's, with a phone's contents:

  Booter        how the phone gets to the loader: fastboot, the boot image, the loader
  DeviceTree    the phone's hardware description (on a Mac: ACPI)
  Kernel        the kernel, its RAM disk or Darwin root, and the phone's firmware
  Misc          the boot picker, logs, security, the startup commands (Tools)
  NVRAM         boot-args, under Apple's GUID, as on a Mac
  PlatformInfo  the phone (Phone) and the Apple device whose files Darwin uses (Generic)
  UEFI          OpenDuet, the UEFI the loader runs under: the screen, the payload's place, ABL's device trees

Keys starting with # are comments, as in OpenCore: never read. A missing key takes its failsafe (SCHEMA).
Paths are from the EFI folder.
"""
from __future__ import annotations

import difflib
import hashlib
import plistlib
import re
import subprocess
import sys
from pathlib import Path

from . import OcDarwinLib
from . import OcLkLib as lk
from . import OcSocLib as socs
from . import OcUsbLib

CONFIG = 'OC/config.plist'
OLD_CONFIG = 'DARWIN/config.plist'                   # (a folder made by OpenCore 0.1)
APPLE_GUID = '7C436110-AB2A-4BBB-A880-FE41995C9F82'   # Apple's NVRAM variables, boot-args among them

# the EFI folder (Docs/Configuration.md, "The EFI folder")
LOADER = 'BOOT/BOOTAA64.EFI'
KERNEL = 'OC/Kernel/kernel'
DEVICE_TREE = 'OC/DeviceTree'
RAMDISK = 'OC/RamDisk/root.img'
LAUNCHD = 'OC/RamDisk/launchd'
STARTUP = 'OC/Tools/startup.sh'
FIRMWARE = 'OC/Firmware'
DARWIN_ROOT = 'OC/Darwin/root.apfs'
IDENTITY = 'OC/Darwin/identity.bin'
RESIDENT = 'OC/Darwin/resident.apfs'
UEFI_DIR = 'OC/UEFI'
DUET = 'OC/UEFI/OpenDuet.bin'
BOOT_DTB = 'OC/UEFI/device-tree.dtb'
PAYLOAD_BASE = 0xF0000000           # where Darwin's loader looks for its payload (its conventions.h)
PAYLOAD_ROOM = 0x04000000 - 0x1000  # what OpenDuet keeps for it there (OcDuetLib.PAYLOAD_MAX, less its headers)
LOGS = 'OC/Logs'

# A first boot: the kernel's log and launchd's picker on the screen. thermal=0: Darwin's thermal limiter is on by
# default and writes a line a second, which scrolls launchd's screen away (seen on a POCO X5 Pro)
# console_scale=2: the console's 8 x 16 font drawn at 16 x 32, as OpenCore's UIScale 2 (a Darwin kernel from the
# console-scale change on; an older one ignores it)
DEFAULT_ARGS = ['-v', 'cpus=1', 'console_screen=1', 'console_scale=2', 'launchd_unsecure_cache=1', 'thermal=0']
NEVER = ('ufs_write',)           # the one argument that writes to the phone's storage: only with AllowFlashWrite
# (and then only for a Darwin data volume on the flash: the kernel confines ufs_write=1 to var_apfs's window of its own
# partition, past the system image)
FLASH_WRITE_NEEDS = ('var_apfs=1', 'root_apfs=')

# What each key is, and its failsafe: the value taken when the key is missing, as in OpenCore (a missing key is a
# warning; a key of the wrong type, an error). A dictionary's keys are its own; an array's entries all have the one
# schema in it; '?' after a name: left out, it is simply not there (no failsafe).
SCHEMA = {
    'Booter': {
        'Fastboot': {'Product': (str, ''), 'HeaderVersion': (int, 1), 'OsVersion': (int, 0),
                     'Cmdline': (str, 'opencore'), 'PageSize': (int, 2048),
                     # (an ABL phone's config, and one from before 0.8, has none of these)
                     'Bootloader?': (str, lk.ABL), 'MediaTekHeader?': (bool, False),
                     'Addresses?': {'Kernel': (int, 0), 'RamDisk': (int, 0), 'Tags': (int, 0)},
                     'Avb': {'Footer': (bool, False), 'PartitionSize': (int, 0), 'Properties': (dict, {}),
                             'KernelCmdline': [(str, '')]}},
        'Loader': {'Path': (str, LOADER), 'FramebufferBase': (int, 0)},
    },
    'DeviceTree': {'Board': (str, f'{DEVICE_TREE}/board.dts'), 'SoC': (str, f'{DEVICE_TREE}/soc.dtsi')},
    'Kernel': {'Path': (str, KERNEL), 'RamDisk': (str, RAMDISK), 'RootImage': (str, DARWIN_ROOT),
               'Identity': (str, IDENTITY), 'Resident': (str, ''), 'BootLogo': (str, ''), 'ImportBoard': (bool, True),
               'Add': [{'Comment': (str, ''), 'Driver': (str, ''), 'Enabled': (bool, False)}],
               'Firmware': [{'Comment': (str, ''), 'Path': (str, ''), 'Files': (int, 0)}]},
    'Misc': {
        'Boot': {'PickerMode': (str, 'Builtin'), 'ShowPicker': (bool, True), 'Timeout': (int, 5),
                 'HideAuxiliary': (bool, False), 'Screen?': {'Columns': (int, 0), 'Rows': (int, 0)}},
        'Debug': {'Logs': (str, LOGS), 'ReturnAfter': (int, 0)},
        'Security': {'AllowFlashWrite': (bool, False)},
        'Tools': [{'Comment': (str, ''), 'Enabled': (bool, False), 'Path': (str, '')}],
    },
    'NVRAM': {'Add': {APPLE_GUID: {'boot-args': (str, ' '.join(DEFAULT_ARGS))}}},
    'PlatformInfo': {
        'Generic': {'SystemProductName': (str, 'iPhone12,1'), 'SystemName': (str, 'iPhone 11'),
                    'System': (str, 'iOS'), 'Build': (str, '24B119'),
                    # the identity Darwin is given (OcSmbiosLib.py): left out, the seed's
                    **{f'{k}?': (str, '') for k in ('Seed', 'SystemSerialNumber', 'MLB', 'ECID', 'WiFiAddress',
                                                    'BluetoothAddress', 'ModelNumber', 'Region', 'DeviceName')}},
        'Phone': {k: (str, '') for k in ('Codename', 'Maker', 'Model', 'MarketName', 'Vendor', 'SoC', 'SoCName',
                                         'Android', 'Fingerprint')},
    },
    'UEFI': {'Driver': (str, DUET), 'DeviceTree': (str, BOOT_DTB), 'DeviceTreeFrom': (str, ''),
             'PayloadBase': (int, PAYLOAD_BASE),
             # (Layers: where MediaTek's display says which picture is on the screen; Usb: OcUsbLib)
             'Output': {'Width': (int, 0), 'Height': (int, 0), 'Stride': (int, 0), 'Layers?': [(int, 0)]},
             'Usb?': {'Controller': (str, ''), 'Base': (int, 0), 'Steps': [(str, '')],
                      'Iommu?': (int, 0), 'Stream?': (int, 0)}},
}


def failsafe(schema):
    """The value a missing key takes."""
    if isinstance(schema, dict):
        return {k: failsafe(s) for k, s in schema.items() if not k.endswith('?')}
    if isinstance(schema, list):
        return []
    return schema[1]


def with_failsafes(value, schema):
    """VALUE with every missing key given its failsafe (VALUE itself is left as it is)."""
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            return failsafe(schema)
        out = dict(value)
        for key, sub in schema.items():
            name = key.rstrip('?')
            if name in value:
                out[name] = with_failsafes(value[name], sub)
            elif not key.endswith('?'):
                out[name] = failsafe(sub)
        return out
    if isinstance(schema, list):
        return [with_failsafes(item, schema[0]) for item in value] if isinstance(value, list) else []
    return value


class ConfigError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


# --- read and write --------------------------------------------------------------------------
def read(path: Path) -> dict:
    """config.plist as a dictionary. ConfigError when it is not a plist, or its top is not a dictionary."""
    try:
        with open(path, 'rb') as f:
            config = plistlib.load(f)
    except OSError as error:
        raise ConfigError(f'{path}: {error.strerror or error}') from None
    except Exception as error:                   # (plistlib raises expat's, ValueError, InvalidFileException...)
        raise ConfigError(f'{path}: not a plist OpenCore can read ({type(error).__name__}: {error}); '
                          'Docs/Sample.plist shows one') from None
    if not isinstance(config, dict):
        raise ConfigError(f'{path}: its top is not a dictionary')
    return config


def load(efi: Path) -> dict:
    path = efi / CONFIG
    if not path.is_file():
        if (efi / OLD_CONFIG).is_file():
            raise ConfigError(f'{efi}: made by OpenCore 0.1 (DARWIN/config.plist): build it again (opencore build DUMP)')
        raise ConfigError(f'{path}: no config.plist (opencore build makes one)')
    return with_failsafes(read(path), SCHEMA)


def save(efi: Path, config: dict):
    (efi / CONFIG).parent.mkdir(parents=True, exist_ok=True)
    with open(efi / CONFIG, 'wb') as f:
        plistlib.dump(config, f, sort_keys=False)


def merge(made: dict, current: dict, made_before: dict | None, where: str = '') -> tuple[dict, list[str]]:
    """A config made again (MADE), with what was changed by hand in CURRENT kept: a value that differs from what the
    last build made (MADE_BEFORE) was changed by hand, and stays; keys added by hand stay too. Without MADE_BEFORE
    (a folder from an OpenCore before 0.7.3) nothing can be told apart: MADE is taken. (config, the keys kept)"""
    if made_before is None:
        return made, []
    out, kept = dict(made), []
    for key, value in current.items():
        if key == '#Generated':
            continue
        path = f'{where} > {key}' if where else key
        before = made_before.get(key, _ABSENT) if isinstance(made_before, dict) else _ABSENT
        if key not in made:
            if before is _ABSENT:
                out[key] = value                        # (added by hand: kept)
                kept.append(path)
        elif isinstance(value, dict) and isinstance(made[key], dict):
            out[key], more = merge(made[key], value, before if isinstance(before, dict) else {}, path)
            kept += more
        elif value != before:
            out[key] = value
            if value != made[key]:
                kept.append(path)
    return out, kept


_ABSENT = object()


def record_files(efi: Path, config: dict) -> dict:
    """#Generated > Files: each file's SHA-256 (the logs and the config itself left out), so that validate can tell
    what was changed by hand since."""
    config.setdefault('#Generated', {})['Files'] = {
        path.relative_to(efi).as_posix(): sha256(path) for path in sorted(efi.rglob('*'))
        if path.is_file() and path.name != 'config.plist' and not path.relative_to(efi).as_posix().startswith(LOGS)}
    return config


def changed_by_hand(efi: Path, paths: list[str]) -> list[str]:
    """Those of PATHS (from the EFI folder) changed since opencore build wrote them: their SHA-256 is not the one
    #Generated > Files keeps. A file never recorded is not said to be changed."""
    try:
        generated = read(efi / CONFIG).get('#Generated', {})
    except ConfigError:
        return []
    # (MadeFiles: what the build wrote, even where it kept your file; Files: what was there after it)
    recorded = {**generated.get('Files', {}), **generated.get('MadeFiles', {})}
    return [path for path in paths if path in recorded and (efi / path).is_file()
            and sha256(efi / path) != recorded[path]]


def refresh_files(efi: Path):
    load(efi)                                   # (only to say what is wrong with the folder)
    save(efi, record_files(efi, read(efi / CONFIG)))


# --- values ----------------------------------------------------------------------------------
def arguments(given: list[str], allow_write: bool = False) -> list[str]:
    """One of each name, the later winning, in the order first given; never one of NEVER unless ALLOW_WRITE."""
    found: dict[str, str] = {}
    for argument in given:
        name = argument.split('=', 1)[0]
        if argument and (allow_write or name not in NEVER):
            found[name] = argument
    return list(found.values())


def with_bootcpu(args: list[str]) -> list[str]:
    """ARGS with the kernel on the last core, where they give it more than one and name none.

    Without bootcpu= the kernel starts on the loader's own core: the loader is gone, so nothing
    answers adb, nothing polls the block mailbox (ufs=2), and no kernel log can be had -- chenfeng
    dual 2026-12-20, where the RAM persistent boot (bootcpu=7 from run.sh) worked and the dual
    payload (cpus=8, no bootcpu) panicked with only the picker snapshot in adb log. The loader
    defaults the same way for images composed before this (run.c)."""
    if any(a.startswith('bootcpu=') for a in args):
        return args
    for a in args:
        if a.startswith('cpus=') and a[5:].isdigit() and int(a[5:]) >= 2:
            return args + [f'bootcpu={int(a[5:]) - 1}']
    return args


def boot_args(config: dict) -> list[str]:
    return config.get('NVRAM', {}).get('Add', {}).get(APPLE_GUID, {}).get('boot-args', '').split()


def set_boot_args(config: dict, args: list[str]):
    """Store NVRAM > Add > boot-args cleanly in CONFIG."""
    config.setdefault('NVRAM', {}).setdefault('Add', {}).setdefault(APPLE_GUID, {})['boot-args'] = ' '.join(args)


def console_scale(args: list[str]) -> int:
    """The console's scale the boot arguments ask for: 2 with console_scale=2, else 1."""
    return 2 if 'console_scale=2' in args else 1


def startup_scripts(config: dict) -> list[str]:
    """Misc > Tools: the enabled entries' paths, in order: their commands run at the start."""
    return [t['Path'] for t in config.get('Misc', {}).get('Tools', []) if isinstance(t, dict) and t.get('Enabled')]


def ramdisk_of(efi: Path, config: dict) -> Path | None:
    """What the kernel is booted with: Darwin's root, when there is one, else OpenCore's RAM disk."""
    kernel = config.get('Kernel', {})
    for key in ('RootImage', 'RamDisk'):
        if kernel.get(key) and (efi / kernel[key]).is_file():
            return efi / kernel[key]
    return None


# --- checks ----------------------------------------------------------------------------------
def _types(kind) -> str:
    kinds = kind if isinstance(kind, tuple) else (kind,)
    names = {str: 'a string', int: 'a number', bool: 'true or false', list: 'an array', dict: 'a dictionary'}
    return ' or '.join(names[k] for k in kinds)


def _shown(value) -> str:
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, str):
        return f'"{value}"'
    return 'empty' if value in ([], {}) else str(value)


def check_schema(value, schema, where: str, errors: list, warnings: list):
    """Each key against SCHEMA: missing (a warning: its failsafe is taken), of the wrong type (an error), unknown (a
    warning: it is left as it is)."""
    inside = (where + ' > ') if where else ''
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            errors.append(f'{where}: a dictionary is needed')
            return
        wanted = {k.rstrip('?'): (k.endswith('?'), s) for k, s in schema.items()}
        for key, (optional, sub) in wanted.items():
            if key in value:
                check_schema(value[key], sub, inside + key, errors, warnings)
            elif not optional:
                warnings.append(f'{inside}{key}: missing; its failsafe ({_shown(failsafe(sub))}) is taken')
        for key in value:
            if key not in wanted and not str(key).startswith('#'):
                near = difflib.get_close_matches(str(key), list(wanted), 1, 0.7)
                warnings.append(f'{inside}{key}: not a key OpenCore knows (left as it is)'
                                + (f'; {near[0]}?' if near else ''))
    elif isinstance(schema, list):
        if not isinstance(value, list):
            errors.append(f'{where}: an array is needed')
            return
        for i, item in enumerate(value):
            check_schema(item, schema[0], f'{where}[{i}]', errors, warnings)
    else:
        kind = schema[0]
        # (plist's true is a bool, and Python's bool is an int: neither stands for the other)
        if not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool):
            errors.append(f'{where}: {_types(kind)} is needed')


def check_config(config: dict, kernel: bool = True) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the config alone, as ocvalidate checks a config.plist. KERNEL false: for the UEFI alone."""
    errors, warnings = [], []
    check_schema(config, SCHEMA, '', errors, warnings)
    if errors:
        return errors, warnings
    config = with_failsafes(config, SCHEMA)
    from . import OcSmbiosLib                      # (which reads configs through this module)
    errors += OcSmbiosLib.problems(config['PlatformInfo']['Generic'])
    if not config['Booter']['Fastboot']['Product']:
        errors.append('Booter > Fastboot > Product: empty; nothing is booted on a phone that cannot be told')
    given = boot_args(config)
    allow = config['Misc']['Security']['AllowFlashWrite']
    for argument in given:
        if argument.split('=', 1)[0] in NEVER and not allow:
            errors.append(f'NVRAM > boot-args: {argument} writes to the phone\'s storage; only with Misc > Security > '
                          'AllowFlashWrite')
    if allow and not all(any(a.startswith(n) for a in given) for n in FLASH_WRITE_NEEDS):
        errors.append('Misc > Security > AllowFlashWrite: only for a Darwin data volume on the flash (boot-args with '
                      'var_apfs=1 and root_apfs=, the kernel then writes nowhere else)')
    vendor = config['PlatformInfo']['Phone']['Vendor']
    if kernel and vendor not in socs.SUPPORTED:
        errors.append(f'PlatformInfo > Phone > Vendor: Darwin does not boot {vendor or "unknown"} chips yet (the folder '
                      'is a draft for a port)')
    boot = config['Misc']['Boot']
    if boot['PickerMode'] != 'Builtin':
        errors.append('Misc > Boot > PickerMode: Builtin is the one there is (OpenCore\'s text picker)')
    if boot['Timeout'] < 0:
        errors.append('Misc > Boot > Timeout: 0 or more seconds')
    elif boot['ShowPicker'] and boot['Timeout'] == 0:
        warnings.append('Misc > Boot > Timeout: 0 waits for a choice; a phone has no keyboard, it will wait for ever')
    fastboot = config['Booter']['Fastboot']
    avb = fastboot['Avb']
    avb_version = avb['Footer'] and 'com.android.build.boot.os_version' in avb['Properties']
    if not fastboot['OsVersion'] and not avb_version and not is_lk(config):        # (LK does not look at it)
        (errors if fastboot['HeaderVersion'] >= 3 else warnings).append(
            'Booter > Fastboot > OsVersion: 0, and no AVB footer with com.android.build.boot.os_version; a bootloader '
            'may refuse the image ("missing cmdline or OS version": a Pixel\'s does). opencore dump --root, then '
            'opencore build, takes both from the phone\'s own boot image')
    for key, value in avb['Properties'].items():
        if not isinstance(value, str):
            errors.append(f'Booter > Fastboot > Avb > Properties > {key}: a string is needed')
        elif key.endswith('.os_version') and not re.fullmatch(r'\d+(\.\d+){0,2}', value):
            warnings.append(f'Booter > Fastboot > Avb > Properties > {key}: "{value}"; Android\'s version is A, A.B or '
                            'A.B.C (13, 14.0.1)')
        elif key.endswith('.security_patch') and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            warnings.append(f'Booter > Fastboot > Avb > Properties > {key}: "{value}"; a patch level is YYYY-MM-DD')
    if avb['PartitionSize'] < 0 or avb['PartitionSize'] % 4096:
        errors.append('Booter > Fastboot > Avb > PartitionSize: 0, or the boot partition\'s size (a multiple of 4096)')
    if not fastboot['Cmdline'].strip():
        warnings.append('Booter > Fastboot > Cmdline: empty; a bootloader may refuse the image (a Pixel\'s does)')
    if fastboot['PageSize'] not in (2048, 4096, 16384):
        errors.append('Booter > Fastboot > PageSize: 2048, 4096 or 16384')
    if config['Booter']['Fastboot']['HeaderVersion'] not in (0, 1, 2, 3, 4):
        errors.append('Booter > Fastboot > HeaderVersion: 0 to 4')
    if fastboot.get('Bootloader', lk.ABL) not in lk.BOOTLOADERS:
        errors.append(f'Booter > Fastboot > Bootloader: {" or ".join(lk.BOOTLOADERS)}')
    elif is_lk(config):
        if fastboot['HeaderVersion'] > 2 and config['PlatformInfo']['Phone'].get('Vendor') != 'mediatek':
            errors.append(f'Booter > Fastboot > HeaderVersion: {fastboot["HeaderVersion"]}; LK takes 0 to 2 (MediaTek\'s newer: to 4)')
        if avb['Footer']:
            warnings.append('Booter > Fastboot > Avb > Footer: LK does not read it')
    else:
        for key in ('Addresses', 'MediaTekHeader'):
            if any(fastboot[key].values()) if key == 'Addresses' and key in fastboot else fastboot.get(key):
                warnings.append(f'Booter > Fastboot > {key}: only for Bootloader LK; not used')
    if any(not 0 <= value < 1 << 32 for value in fastboot.get('Addresses', {}).values()):
        errors.append('Booter > Fastboot > Addresses: Kernel, RamDisk and Tags are addresses below 4 GiB')
    for where, path in named_paths(config):
        if path.startswith(('/', '\\')) or ':' in path[:3] or '..' in path.replace('\\', '/').split('/'):
            errors.append(f'{where}: {path} is outside the EFI folder; paths are from it (OC/...)')
    base = config['UEFI']['PayloadBase']
    if base <= 0 or base % 0x200000 or base + 0x04000000 > 1 << 39:
        errors.append(f'UEFI > PayloadBase: {base:#x}; a 2 MiB-aligned address under 512 GiB is needed (Darwin\'s '
                      f'loader looks at {PAYLOAD_BASE:#x})')
    elif base != PAYLOAD_BASE:
        warnings.append(f'UEFI > PayloadBase: {base:#x}; Darwin\'s loader looks for its payload at {PAYLOAD_BASE:#x} '
                        'unless it was built otherwise')
    output = config['UEFI']['Output']
    if config['Booter']['Loader']['FramebufferBase'] and not (output['Width'] and output['Height']):
        warnings.append('UEFI > Output: no width and height; OpenDuet gives the loader no screen (GOP)')
    if output['Stride'] and output['Stride'] < output['Width']:
        errors.append('UEFI > Output > Stride: fewer pixels a line than Width')
    if any(not 0 <= output[k] <= 16384 for k in ('Width', 'Height', 'Stride')):
        errors.append('UEFI > Output: Width, Height and Stride are pixels, 0 to 16384')
    layers = output.get('Layers', [])
    if len(layers) > 4 or any(not 0x1000 <= at < 1 << 40 or at % 0x1000 for at in layers):
        errors.append('UEFI > Output > Layers: the registers of up to 4 of the display\'s units, each on a 4 KiB page')
    try:
        OcUsbLib.entry(config['UEFI'].get('Usb', {}))
    except OcUsbLib.UsbError as error:
        errors.append(f'UEFI > Usb > {error}')
    fb_base = config['Booter']['Loader']['FramebufferBase']
    if fb_base < 0 or fb_base % 4096:
        errors.append(f'Booter > Loader > FramebufferBase: {fb_base:#x}; a framebuffer starts on a 4 KiB page')
    if not config['Booter']['Loader']['FramebufferBase']:
        warnings.append('Booter > Loader > FramebufferBase: unknown; the loader may take the phone for another board')
    if not startup_scripts(config):
        warnings.append('Misc > Tools: none enabled; the phone goes straight to its shell')
    return errors, warnings


def is_lk(config: dict) -> bool:
    """Whether the phone's bootloader is LK (Booter > Fastboot > Bootloader; ABL when it does not say)."""
    return config['Booter']['Fastboot'].get('Bootloader', lk.ABL) == lk.LK


def named_paths(config: dict) -> list[tuple[str, str]]:
    """(where, path) of every path the config names, the empty ones left out."""
    kernel, uefi = config['Kernel'], config['UEFI']
    found = [('Booter > Loader > Path', config['Booter']['Loader']['Path']),
             ('DeviceTree > Board', config['DeviceTree']['Board']), ('DeviceTree > SoC', config['DeviceTree']['SoC']),
             ('Misc > Debug > Logs', config['Misc']['Debug']['Logs']),
             ('UEFI > Driver', uefi['Driver']), ('UEFI > DeviceTree', uefi['DeviceTree'])]
    found += [(f'Kernel > {key}', kernel[key]) for key in ('Path', 'RamDisk', 'RootImage', 'Identity', 'Resident',
                                                           'BootLogo')]
    found += [(f'Kernel > Firmware[{i}] > Path', f['Path']) for i, f in enumerate(kernel['Firmware'])]
    found += [(f'Misc > Tools[{i}] > Path', t['Path']) for i, t in enumerate(config['Misc']['Tools'])]
    return [(where, path) for where, path in found if path]


def check_files(efi: Path, config: dict, kernel: bool = True) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the files the config names. KERNEL false: of those the UEFI alone is made of."""
    errors, warnings = [], []
    uefi = config['UEFI']
    paths = {'Booter > Loader > Path': config['Booter']['Loader']['Path'], 'Kernel > Path': config['Kernel']['Path'],
             'UEFI > Driver': uefi['Driver'], 'DeviceTree > Board': config['DeviceTree']['Board']}
    if not kernel:
        del paths['Kernel > Path'], paths['DeviceTree > Board']
    if config['Booter']['Fastboot']['HeaderVersion'] < 3:       # (v3, v4: ABL takes the trees from vendor_boot)
        paths['UEFI > DeviceTree'] = uefi['DeviceTree']
    for key, path in paths.items():
        if not (efi / path).is_file():
            errors.append(f'{key}: {path} is missing')
    commands = ''
    for path in startup_scripts(config) if kernel else ():
        if not (efi / path).is_file():
            warnings.append(f'Misc > Tools: {path} is missing')
        else:
            commands += (efi / path).read_text(errors='replace')
    if len(commands.encode()) > 16383:
        warnings.append(f'Misc > Tools: the startup commands are {len(commands.encode())} bytes; launchd reads 16 KiB '
                        'of them, the rest is left out')
    for line in commands.splitlines():
        if len(line.encode()) > 255:
            warnings.append(f'Misc > Tools: a command of {len(line.encode())} bytes; launchd runs the first 255')
            break
    # each part what it says it is: a file put in the wrong place boots nothing, and says nothing on the phone
    for key, magic, at, what in (('Booter > Loader > Path', b'MZ', 0, 'a UEFI program (PE)'),
                                 ('Kernel > Path', b'\xcf\xfa\xed\xfe', 0, 'an arm64 Mach-O kernel')):
        path = efi / paths.get(key, '')
        if path.is_file():
            with open(path, 'rb') as f:
                f.seek(at)
                if f.read(len(magic)) != magic:
                    errors.append(f'{key}: {paths[key]} is not {what}')
    driver, dtb = efi / uefi['Driver'], efi / uefi['DeviceTree']
    if driver.is_file():
        head = driver.read_bytes()[:0x48]
        if head[56:60] != b'ARMd' or head[0x40:0x44] != b'ODCF':
            errors.append(f'UEFI > Driver: {uefi["Driver"]} is not OpenDuet (opencore build makes it)')
    if dtb.is_file():
        blob = dtb.read_bytes()
        try:
            trees = lk.trees_of(blob)
        except lk.LkError as error:
            trees = []
            errors.append(f'UEFI > DeviceTree: {uefi["DeviceTree"]}: {error}')
        else:
            if not trees:
                errors.append(f'UEFI > DeviceTree: {uefi["DeviceTree"]} is not a device tree')
        if blob[:4] == lk.QCDT_MAGIC:
            if not is_lk(config):
                errors.append('UEFI > DeviceTree: a QCDT table, which only LK reads (Booter > Fastboot > Bootloader)')
            elif config['Booter']['Fastboot']['HeaderVersion']:
                errors.append('Booter > Fastboot > HeaderVersion: 0 is needed with a QCDT table')
        if trees:
            clash = payload_clash(blob, uefi['PayloadBase'])
            if clash:
                errors.append(f'UEFI > PayloadBase: {uefi["PayloadBase"]:#x} is in the phone\'s reserved region {clash}')
        if uefi['DeviceTreeFrom'] == 'live' and config['Booter']['Fastboot']['HeaderVersion'] < 3:
            warnings.append('UEFI > DeviceTree: the live tree (dtbo\'s overlays already on it): the bootloader may refuse it; '
                            'opencore dump --root reads the boot image\'s own')
    if not kernel:
        return errors, warnings
    name = config['PlatformInfo']['Phone']['Codename']
    # a loader and a kernel that read the board from the boot image need not have been built with it
    imported = False
    data = None
    if config['Kernel']['ImportBoard']:
        data, why = board_data(efi, config)
        built = [efi / paths[key] for key in ('Booter > Loader > Path', 'Kernel > Path')]
        if data is None:
            # (never compose on without it: chenfeng 2026-12-20, a struct field the package named and this
            # tree's board.h lacked dropped the board with a note, and the loader -- storage { } gone with
            # it -- asked for a restart. A built-in table is no substitute for the package as it stands;
            # to compose without the board on purpose, set Kernel > ImportBoard to false)
            errors.append(f'Kernel > ImportBoard: the board is not put into the image: {why}')
        else:
            imported = all(path.is_file() and b'opencore-board' in path.read_bytes() for path in built)
            switches = {e['Driver']: e['Enabled'] for e in config['Kernel']['Add']}
            for driver, listed in drivers_of((efi / config['DeviceTree']['Board']).parent, name)[0]:
                if listed and switches.get(driver) is False:
                    warnings.append(f'Kernel > Add: "{driver}" is switched off here, though board.dts lists it')
    args = boot_args(config)
    if any(a.startswith('root_apfs=ufs_') or a == 'ufs_write=1' for a in args):
        board_file = efi / config['DeviceTree']['Board']
        text = board_file.read_text(errors='replace') if board_file.is_file() else ''
        storage = storage_of(text)
        if storage is None:
            errors.append('DeviceTree > Board: boot-args ask for Darwin on the flash (root_apfs=/ufs_write=1) '
                          'but the board file has no live storage { } with the partition\'s real unique GUID: '
                          'the loader would serve no write and Darwin would panic on its root. Uncomment storage '
                          'with the GUID read from the GPT (a reset discards it: reapply before composing)')
        elif data is not None and not storage_in_data(data, storage):
            # (the file saying it is not the payload carrying it: chenfeng dual 2026-12-20, board and
            # usb-driver entries present, storage wired in the EFI board file, and the loader still said
            # the board file does not say which partition -- its platform came from the payload board
            # data, whose loader.own.* lines are the only storage it reads. Check the generated data,
            # not just the source text, so a boards.py/boarddata drop is a compose error, not a panic)
            errors.append('Kernel > ImportBoard: boot-args ask for Darwin on the flash (root_apfs=/ufs_write=1) '
                          'and the board file has storage { }, but the generated board data does not carry it '
                          '(loader.own.type/unique/first_lba/last_lba/write_first and storage.first_lba/blocks/'
                          'write_first, matching the board file): the loader would serve no write and Darwin '
                          'would panic on its root')
    for key in () if imported else ('Booter > Loader > Path', 'Kernel > Path'):
        path = efi / paths[key]
        if path.is_file() and b'\0' + name.encode() + b'\0' not in path.read_bytes():
            warnings.append(f'{paths[key]} does not name the board "{name}": built before its package was there, it '
                            'will not know the phone (Darwin: tools/device.py add EFI/OC/DeviceTree, then build again)')
    for path, digest in config.get('#Generated', {}).get('Files', {}).items():
        if (efi / path).is_file() and sha256(efi / path) != digest:
            warnings.append(f'{path}: changed since opencore build')
    root = ramdisk_of(efi, config)
    if root is None:
        warnings.append(f'Kernel > RamDisk: {config["Kernel"]["RamDisk"]} is missing: the kernel will start and wait '
                        'for a root (opencore root EFI)')
    elif root.stat().st_size > 60 << 20:
        errors.append(f'{root.relative_to(efi)}: over 60 MiB, it does not fit in a boot image')
    # the payload as opencore pack makes it: the loader, the kernel, the RAM disk, behind OpenDuet in 64 MiB
    parts = [efi / paths['Booter > Loader > Path'], efi / paths['Kernel > Path']] + ([root] if root else [])
    if root is not None and root == efi / config['Kernel']['RootImage'] and (efi / config['Kernel']['Identity']).is_file():
        parts.append(efi / config['Kernel']['Identity'])
    logo = config['Kernel']['BootLogo']
    if logo:
        import zlib
        from Library import OcBootLogoLib
        try:
            OcBootLogoLib.from_source(efi / logo)
        except (OSError, ValueError, IndexError, zlib.error, OcBootLogoLib.LogoError) as e:
            errors.append(f'Kernel > BootLogo: {logo}: {e}')
    resident = config['Kernel']['Resident']
    if resident:
        if not (efi / resident).is_file():
            errors.append(f'Kernel > Resident: {resident} is missing')
        else:
            parts.append(efi / resident)
            with open(efi / resident, 'rb') as f:
                f.seek(32)
                if f.read(4) != b'NXSB':
                    errors.append(f'Kernel > Resident: {resident} is not an APFS image')
            if root is None:
                warnings.append('Kernel > Resident: no RAM disk beside it; the resident image is the root alone (md0)')
    total = sum(p.stat().st_size for p in parts if p.is_file())
    if total > PAYLOAD_ROOM:
        errors.append(f'the loader, kernel and RAM disk are {total >> 20} MiB together; OpenDuet keeps '
                      f'{PAYLOAD_ROOM >> 20} MiB for them')
    if root is not None and root.stat().st_size <= 60 << 20:
        with open(root, 'rb') as f:
            f.seek(32)
            if f.read(4) != b'NXSB':
                errors.append(f'{root.relative_to(efi)}: not an APFS image (opencore root EFI makes the RAM disk)')
    return errors, warnings


# Kernel > Add's comments: what each driver of the kernel is for
DRIVER_NAMES = {
    'cpufreq-epss': 'CPU frequency', 'cpufreq-scmi': 'CPU frequency, asked of the firmware', 'ddr-rpmh': 'Memory speed',
    'battery-uefi': 'Battery', 'buttons-pmic': 'Power and volume keys', 'adsp': 'Audio DSP (sound, battery manager)',
    'display-scan': 'Frames without tearing', 'virtio': 'The emulator\'s devices', 'gpu-a660': 'Graphics (Adreno 6xx)',
    'torch-pm8350c': 'Flashlight', 'touch-goodix': 'Touch screen (Goodix)', 'touch-ft3658u': 'Touch screen (FocalTech)',
    'touch-ft5x06': 'Touch screen (FocalTech, I2C)', 'speaker-aw88261': 'Speaker', 'haptic-aw86927': 'Vibration',
    'camera-sm7325': 'Cameras', 'wifi-wcn6750': 'Wi-Fi', 'mic-wcd938x': 'Microphones', 'modem-sm7325': 'Modem',
    'bluetooth-wcn-uart': 'Bluetooth', 'bluetooth-wcn6750': 'Bluetooth', 'imu-lsm6dso': 'Rotation sensor',
    'imu-bmi160': 'Rotation sensor',
}


def board_tool(arguments: list[str]) -> tuple[bytes | None, str]:
    """Darwin's tools/boards.py with ARGUMENTS: (what it printed, '') or (None, why not)."""
    darwin = OcDarwinLib.find(None)
    tool = darwin / 'tools/boards.py' if darwin else None
    if tool is None or not tool.is_file():
        return None, 'no Darwin checkout here (tools/boards.py)'
    done = subprocess.run([sys.executable, str(tool), *arguments], capture_output=True)
    if done.returncode:
        said = done.stderr.decode(errors='replace').strip().splitlines()
        return None, said[-1] if said else f'tools/boards.py {arguments[0]} failed'
    return done.stdout, ''


def drivers_of(package: Path, name: str) -> tuple[list[tuple[str, bool]], str]:
    """The drivers the package can switch: ([(name, whether board.dts lists it)], '') or ([], why not)."""
    said, why = board_tool(['drivers', name, '--package', str(package)])
    if said is None:
        return [], why
    return [(line.split()[0], line.split()[1] == 'on') for line in said.decode().splitlines()], ''


def kernel_add(package: Path, name: str) -> list[dict]:
    """Kernel > Add as opencore build writes it: a switch for each driver, on where board.dts lists it."""
    return [{'Comment': DRIVER_NAMES.get(driver, ''), 'Driver': driver, 'Enabled': listed}
            for driver, listed in drivers_of(package, name)[0]]


def with_new_switches(kept: list[dict], made: list[dict]) -> list[dict]:
    """Kernel > Add of a folder built again: switches set by hand keep the list as it was (merge), and a driver the
    package has come to have since is added to it."""
    there = {entry.get('Driver') for entry in kept}
    return kept + [entry for entry in made if entry['Driver'] not in there]


def storage_of(board_text: str) -> dict | None:
    """The board file's uncommented storage { } (the partition Darwin may write), or None. A commented-out
    block does not count: chenfeng 2026-12-20, a dual image composed after a reset carried the commented
    template (unique GUID per-phone, in the checkout only), so the loader served no write and Darwin panicked
    on its root. root_apfs=ufs_darwin without this is a compose-time error, not a boot-time panic."""
    live = '\n'.join(line.split('//')[0] for line in board_text.splitlines())
    m = re.search(r'storage\s*\{([^}]*)\}', live)
    if not m:
        return None
    out = {}
    for key in ('type-guid', 'unique-guid'):
        g = re.search(key + r'\s*=\s*"([^"]+)"', m.group(1))
        out[key] = g.group(1) if g else ''
    for key in ('first-lba', 'last-lba', 'write-first'):
        n = re.search(key + r'\s*=\s*<([0-9]+)>', m.group(1))
        out[key] = int(n.group(1)) if n else 0
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', out['unique-guid']) or out['unique-guid'].upper().startswith('READ'):
        return None
    if not (0 < out['first-lba'] < out['last-lba'] and 0 < out['write-first'] < out['last-lba'] - out['first-lba']):
        return None
    return out


def storage_in_data(data: bytes, storage: dict) -> bool:
    """Whether generated board DATA carries STORAGE (storage_of's dict) as the loader and kernel read it:
    loader.own.* (GUIDs as the partition table has them, first three parts little-endian) and the kernel's
    storage.first_lba/blocks/write_first, all matching. tools/boarddata.py writes these from storage { };
    a drop anywhere between board.dts and the payload is what this catches."""
    import uuid
    lines = {}
    for line in data.decode(errors='replace').splitlines():
        key, _, value = line.partition(' ')
        lines[key] = value.strip()
    own = {'loader.own.type': uuid.UUID(storage['type-guid']).bytes_le.hex(),
           'loader.own.unique': uuid.UUID(storage['unique-guid']).bytes_le.hex(),
           'loader.own.first_lba': str(storage['first-lba']),
           'loader.own.last_lba': str(storage['last-lba']),
           'loader.own.write_first': str(storage['write-first']),
           'storage.first_lba': str(storage['first-lba']),
           'storage.blocks': str(storage['last-lba'] - storage['first-lba'] + 1),
           'storage.write_first': str(storage['write-first'])}
    return all(lines.get(key) == value for key, value in own.items())

def board_data(efi: Path, config: dict) -> tuple[bytes | None, str]:
    """The phone of the EFI folder (DeviceTree > Board and the SoC file beside it, with Kernel > Add's switches) as the
    boot data Darwin's loader and kernel read: (data, '') or (None, why not). What OpenCore's config.plist is to a PC:
    the phone is described beside the kernel, and the kernel is not built for it."""
    arguments = ['data', config['PlatformInfo']['Phone']['Codename'], '--package',
                 str((efi / config['DeviceTree']['Board']).parent)]
    for entry in config.get('Kernel', {}).get('Add', []):
        if entry.get('Driver'):
            arguments += ['--on' if entry.get('Enabled') else '--off', entry['Driver']]
    return board_tool(arguments)


def picker_args(efi: Path, config: dict) -> list[str]:
    """The boot arguments by which the loader asks what to start (arch/arm64/boot/src/picker.c), where Misc > Boot >
    ShowPicker is on and the phone's keys are described: spmi { } of the SoC file, buttons { } of the board file."""
    boot, board = config['Misc']['Boot'], config['DeviceTree']['Board']
    darwin = OcDarwinLib.find(None)
    if not boot['ShowPicker'] or boot['Timeout'] <= 0 or not board or darwin is None:
        return []
    sys.path.insert(0, str(darwin / 'tools'))
    try:
        import boardfile
        import boards
        phone = boardfile.parse((efi / board).read_text(), boards.BOARD_SCHEMA)
        soc = boardfile.parse((efi / board).with_name('soc.dtsi').read_text(), boards.SOC_SCHEMA)
        spmi, keys = soc['spmi'], phone['buttons']
        values = (spmi['core'], spmi['cnfg'], spmi['observer'], spmi.get('ee', 0), keys['pon'], keys['volume_up'])
    except (ImportError, OSError, KeyError, ValueError):
        return []
    except Exception as error:                      # (boardfile.FileError: validate says what is wrong with the file)
        if type(error).__name__ != 'FileError':
            raise
        return []
    finally:
        sys.path.remove(str(darwin / 'tools'))
    return [f'picker={boot["Timeout"]}', 'pickerkeys=' + ','.join(f'0x{value:x}' for value in values)]


def validate(efi: Path, uefi_at: int | None = None, payload_at: int | None = None) -> tuple[list[str], list[str]]:
    """(errors, warnings) of an EFI folder: an error stops a boot, a warning does not. UEFI_AT: only of what the UEFI
    alone needs (opencore uefi), its loader's payload at that address. PAYLOAD_AT: all of it, but the payload at
    that address instead of the config's PayloadBase (a prebuilt loader for a phone whose RAM is not free there)."""
    try:
        load(efi)
        config = read(efi / CONFIG)
    except (ConfigError, plistlib.InvalidFileException, ValueError) as error:
        return [str(error)], []
    schema_errors: list[str] = []
    check_schema(config, SCHEMA, '', schema_errors, [])
    kernel = uefi_at is None
    errors, warnings = check_config(config, kernel)
    if schema_errors:
        return errors, warnings                    # (the files cannot be told from a config of the wrong types)
    config = with_failsafes(config, SCHEMA)
    if not kernel:
        config['UEFI']['PayloadBase'] = uefi_at
    elif payload_at is not None:
        config['UEFI']['PayloadBase'] = payload_at
    more_errors, more_warnings = check_files(efi, config, kernel)
    return errors + more_errors, warnings + more_warnings


def payload_clash(dtb: bytes, base: int, size: int = 0x04000000) -> str:
    """The name of a reserved region of the device tree(s) DTB that [BASE, BASE + SIZE) falls in, or ''."""
    from . import OcDeviceTreeLib as fdt, OcProfileLib
    for tree in lk.trees_of(dtb):
        try:
            root = fdt.parse_dtb(tree)
            for name, b, s in OcProfileLib.reserved(root, OcProfileLib.regs_by_path(root)):
                if b < base + size and b + s > base:
                    return f'{name} ({b:#x}, {s:#x} bytes)'
        except fdt.TreeError:
            pass                                    # (a damaged tree: nothing said of its regions)
    return ''
