"""opencore: the phone's EFI folder for Darwin, from the phone itself.

  opencore                          the whole of it, asking at each step: find the phone, dump it, read the dump,
                                    build the EFI folder, check it, boot it
  opencore doctor                   what this computer has (Python, adb, fastboot, dtc) and how to get what it lacks
  opencore devices                  the phones Darwin has a port for
  opencore dump [--root]            read the phone over adb into out/NAME/dump (read-only on the phone)
  opencore here [-o DIR]            on the phone itself, with root (the Darwin app): read it, build its EFI folder and
                                    pack out/NAME/Darwin-NAME.img
  opencore recovery [ZIP]           in TWRP (the flashable ZIP runs it): as here, and the UEFI alone (OpenDuet and the
                                    loader) where the kernel is missing or cannot run. --install: put it into the
                                    partition the recovery is started from, a copy made first
  opencore space [IMAGE|--remove]   on the phone itself: room for Darwin's system image as an Android DSU, with
                                    nothing partitioned; alone, says what there is
  opencore settings EFI             the drivers and boot arguments (--enable, --disable, --set-boot-args, --json)
  opencore replace EFI PART FILE    your own uefi, loader, kernel or devicetree in the folder
  opencore smbios EFI               the identity Darwin is given (--set KEY=VALUE, --generate, --json)
  opencore install EFI --target T   on the phone, or over adb: Darwin into its recovery or boot partition, a copy made first
  opencore once EFI                 on the phone, or over adb: the next restart starts Darwin, the one after it Android
  opencore dual EFI                 on the phone, or over adb: Android and Darwin both in boot; Darwin starts where recovery
                                    would (volume up + power). --boot FILE -o OUT: only make the image, anywhere
  opencore darwin                   on the phone itself: restart into Darwin
  opencore state                    on the phone, or over adb: what boot holds (--json)
  opencore backup --target T        on the phone, or over adb: that copy alone
  opencore parts                    on the phone, or over adb: its partitions; behind userdata they can be shared out
                                    (--delete NAME, --make NAME --size MIB [--shrink-userdata], --restore FILE; --i-have-a-copy)
  opencore restore                  on the phone, or over adb: the copies back
  opencore firmware [DUMP]          the phone's own firmware for Darwin's drivers (touch, GPU, Wi-Fi, Bluetooth, DSP),
                                    read straight from its partitions through this UEFI (no Android, no root), or from
                                    a dump; into out/NAME/firmware (fw/ for the small image, touch/ for the kernel)
  opencore info DUMP                what the dump says: chip, memory, screen, boot, and what is missing
  opencore info EFI                 the EFI folder in a few lines: the phone, the boot, the payload's parts
  opencore info boot.img            what an image holds: header, OpenDuet's config, payload, device trees, AVB footer
  opencore build DUMP               the EFI folder (out/NAME/EFI) and its OC/config.plist
  opencore configure EFI            apply presets (--profile bringup|smp|arcturus|save, --hz, --picker, --save-data)
  opencore apple [EFI]              the iPhone Darwin is told it is (--model iPhone12,1, --identity IPSW|DeviceTree.bin;
                                    alone: the iPhones, --width W --height H: the nearest one to a screen)
  opencore init-device NAME         scaffold device/<vendor>/<NAME>/ for any Snapdragon phone (--soc sm8550)
  opencore validate EFI             the folder held to its config.plist (Utilities/ocvalidate)
  opencore pack EFI [-o boot.img]   the image fastboot boot takes
  opencore uefi EFI [-o uefi.img]   the same without a kernel: OpenDuet and the loader, for a phone the kernel does not
                                    run on yet
  opencore boot EFI [--secs N]      pack it and boot it from RAM (asks first; nothing is written to the phone);
                                    --secs: the kernel comes back after N s and its log is kept in logdump
  opencore run EFI [--secs N]       run the kernel through the resident loader for N s and bring its log back
  opencore log [out/NAME]           the logdump log, read from Android (root, read only)
  opencore root EFI                 the RAM disk made again (after OC/Tools/startup.sh or Misc > Boot changed)
  opencore shell EFI                a terminal here for the phone: its commands (ls, cd, cat, ps, ...) run on the
                                    phone's screen, their output comes back here
  opencore exec EFI CMD...          the same for commands given at once
  opencore qemu EFI                 the EFI's kernel and RAM disk in QEMU, its shell live on this terminal
  opencore qemu EFI --duet          the phone's own boot in QEMU: OpenDuet as ABL starts it, the loader, the kernel

Options of build: --darwin DIR (a Darwin kernel checkout: its built kernel and loader, its board tool), --kernel FILE,
--loader FILE, --dtb FILE (the device trees for ABL), --root-image FILE, --identity FILE,
--arg ARG (a boot argument, again for more), --add-board (a phone Darwin does not know: its package into the
Darwin checkout, the kernel and loader built with it). Docs/Install.md walks through it.
"""
from __future__ import annotations

import argparse
import errno
import json
import shutil
import re
import sys
import time
from pathlib import Path

from Library import __version__, OcBootImageLib, OcDuetLib, OcDarwinLib, OcProfileLib, OcRamDiskLib, OcSpaceLib
from Library import OcAppleLib, OcAvbLib, OcDualLib, OcEntryLib, OcInstallLib, OcPartitionLib, OcSmbiosLib
from Library import OcConfigurationLib as C
from Library.OcAdbLib import HELP, Device, DeviceError, find_tool
from Library.OcDumpLib import Dump
from Library.OcLocalLib import NEEDS_ROOT, LocalDevice
from Library import OcDeviceTreeLib, OcRecoveryLib
from Library.OcDarwinLib import find, newer_bash, python312

from . import OpenCoreBoot, OpenCoreSetup, OpenCoreShell
from .OpenCoreBuild import BuildError, build, teach_darwin
from .OpenCoreUi import Stop, say, step, yes

HERE = Path(__file__).resolve().parents[2]


def doctor() -> int:
    step(f'Darwin OpenCore {__version__}')
    bad = 0
    say(f'  ok      Python {sys.version.split()[0]}')
    hints = {'adb': 'platform-tools: brew install --cask android-platform-tools / sudo apt install adb fastboot / '
                    'winget install Google.PlatformTools',
             'fastboot': 'the same platform-tools',
             'dtc': 'only for a readable phone.dts with a Darwin checkout: brew install dtc / sudo apt install '
                    'device-tree-compiler'}
    for tool in ('adb', 'fastboot', 'dtc'):
        found = find_tool(tool)
        hard = tool != 'dtc'
        bad += 0 if found or not hard else 1
        say(f'  {"ok     " if found else "MISSING" if hard else "-      "} {tool:9} {found or hints[tool]}')
    kit = find(None)
    if kit and all((kit / 'prebuilt' / name).is_file() for name in ('OpenDuet', 'launchd')):
        say('  ok      LLVM      not needed: OpenDuet and launchd are built (prebuilt/)')
    else:
        try:
            OcDuetLib.tools()
            say('  ok      LLVM      clang, ld.lld, llvm-objcopy (OpenDuet is built with them)')
        except OcDuetLib.DuetError as error:
            bad += 1
            say(f'  MISSING LLVM      {error}')
    python = python312()
    say(f'  {"ok     " if python else "-      "} {"python3":9} {python or "for the RAM disk and Darwin tools: brew install python@3.12 / sudo apt install python3"}')
    qemu = find_tool('qemu-system-aarch64') or shutil.which('qemu-system-aarch64')
    say(f'  {"ok     " if qemu else "-      "} {"qemu":9} {qemu or "only for opencore qemu: brew install qemu / sudo apt install qemu-system-arm"}')
    bash = newer_bash()
    hint = 'only for opencore qemu (the Darwin script it runs): brew install bash'
    say(f'  {"ok     " if bash else "-      "} {"bash 4+":9} {bash or hint}')
    darwin = find(None)
    say(f'  {"ok     " if darwin else "-      "} Darwin    {darwin or "no kernel checkout found (--darwin DIR)"}')
    if darwin:
        built = OcDarwinLib.parts(darwin, '')
        for part, how in (('loader', 'arch/arm64/boot/build.sh'), ('kernel', 'kernel/build.sh')):
            say(f'  {"ok     " if part in built else "MISSING"}   {part:7} {built.get(part) or "not built: " + how}')
            bad += 0 if part in built else 1
    return 1 if bad else 0


def devices() -> int:
    step('Phones with a Darwin port')
    for name, entry in OcProfileLib.DEVICES.items():
        if name.startswith('_'):
            continue
        seen = ', '.join(OcProfileLib.BUILDS.get(b, b) for b in entry.get('darwin', {}).get('seen', []))
        system = entry.get('apple', {}).get('system', 'iOS')
        say(f'  {name:9} {entry["soc"]:8} {entry["title"]:22} {system} {seen + " seen" if seen else "not seen yet"}')
    say('  Any other Snapdragon phone: plug it in and run opencore; OpenDuet boots it, nothing per phone is needed.')
    say('  One from before the Snapdragon 845 (LK, or an early ABL): OpenDuet and the loader; the kernel needs ARMv8.2 and GICv3.')
    say('  A MediaTek, Samsung (Exynos) or Pixel (Tensor) phone: it is dumped and reported, for testers; Darwin does not boot '
        'those chips yet.')
    return 0


def efi_summary(efi: Path) -> list[str]:
    """An EFI folder in a few lines: the phone, how it is booted, what goes into the payload, whether it is ready."""
    config = C.load(efi)
    phone, fastboot, uefi = config['PlatformInfo']['Phone'], config['Booter']['Fastboot'], config['UEFI']
    lines = [f'{phone["Maker"]} {phone["MarketName"] or phone["Model"]} ({phone["Codename"]}), {phone["SoC"]} '
             f'{phone["SoCName"]}'.strip(),
             f'fastboot product {fastboot["Product"]}, {"LK" if C.is_lk(config) else "ABL"}, header v{fastboot["HeaderVersion"]}, page {fastboot["PageSize"]}, '
             f'os_version {OcBootImageLib.os_version_text(fastboot["OsVersion"]) or "none"}'
             + (f', AVB footer ({len(fastboot["Avb"]["Properties"])} properties)' if fastboot['Avb']['Footer'] else ''),
             f'payload at {uefi["PayloadBase"]:#x}; screen ' + (f'{uefi["Output"]["Width"]}x{uefi["Output"]["Height"]} at '
                                                                f'{config["Booter"]["Loader"]["FramebufferBase"]:#x}'
                                                                if config['Booter']['Loader']['FramebufferBase'] else 'none'),
             'boot-args: ' + ' '.join(C.boot_args(config))]
    for what, path in (('loader', config['Booter']['Loader']['Path']), ('kernel', config['Kernel']['Path']),
                       ('RAM disk', config['Kernel']['RamDisk']), ('OpenDuet', uefi['Driver']),
                       ('device trees', uefi['DeviceTree'])):
        found = efi / path
        lines.append(f'  {what:13} ' + (f'{OpenCoreBoot.size_text(found.stat().st_size):10} {path}' if found.is_file()
                                         else f'{"missing":10} {path}'))
    errors, warnings = C.validate(efi)
    lines.append('ready to boot' if not errors else f'not ready: {len(errors)} error(s)'
                 + (f', {len(warnings)} warning(s)' if warnings else '') + ' (opencore validate EFI)')
    return lines


def stock_image_text(p: dict) -> str:
    """What the phone's own boot image says: its header, page, OS version and AVB footer."""
    boot = p['boot']
    if boot.get('header_version') is None and not boot.get('avb'):
        return 'not read (dump --root, or the stock boot.img at DUMP/boot/boot.img)'
    parts = []
    if boot.get('header_version') is not None:
        parts.append(f'header v{boot["header_version"]}' + (f', page {boot["page"]}' if boot.get('page') else ''))
    version = OcBootImageLib.os_version_text(boot.get('os_version') or 0)
    parts.append(f'os_version {version}' if version else 'no os_version')
    avb = boot.get('avb')
    if avb:
        said = avb['properties'].get('com.android.build.boot.os_version')
        parts.append(f'AVB footer ({len(avb["properties"])} properties' + (f', OS {said}' if said else '') + ')')
    return ', '.join(parts)


def show(p: dict, efi: Path | None = None):
    step(f'{p["maker"]} {p["marketname"] or p["model"]} ({p["codename"]})')
    rows = [('Chip', f'{p["soc"] or "?"} {p["soc_name"]}'.strip() + f'  ({p["soc_from"]})'),
            ('Android', f'{p["android"]} (first API {p["first_api"]})'),
            ('Bootloader', {True: 'unlocked', False: 'LOCKED', None: 'unknown'}[p['boot']['unlocked']] +
             (f' (the bootloader says {p["boot"]["verified_boot"]}; Android\'s properties say '
              f'{p["boot"]["android_says"]}: rewritten by the ROM)' if p['boot'].get('android_says') else '') +
             (' (Android\'s properties; fastboot getvar unlocked decides)'
              if p['boot']['unlocked'] is False and not p['boot'].get('unlocked_from') else '') +
             (f', slot {p["boot"]["slot"]}' if p['boot']['slot'] else '') +
             (f', boot header v{p["boot"]["header_version"]}' if p['boot'].get('header_version') is not None else '') +
             f', {p["boot"]["bootloader"]} ({p["boot"]["bootloader_from"]})'),
            ('Cores', f'{p["cpus"].get("cores", "?")}' + (f', small mask {p["cpus"]["small_cores"]:#x}'
                                                         if 'small_cores' in p['cpus'] else '')),
            ('Memory', f'{p["memory"]["total"] / (1 << 30):.1f} GiB' if 'total' in p['memory'] else '?'),
            ('Screen', ' '.join(filter(None, [
                f'{p["display"]["width"]}x{p["display"]["height"]}' if 'width' in p['display'] else '',
                f'panel {p["display"]["panel"]}' if 'panel' in p['display'] else '',
                f'framebuffer {p["display"]["framebuffer"]:#x}' if 'framebuffer' in p['display'] else ''])) or '?'),
            ('Boot', 'OpenDuet, with ' + ('the stock boot image\'s device trees' if p['files'].get('stock_dtb')
                                         else 'the live device tree (dump --root for the stock ones)')),
            ('Boot image', stock_image_text(p)),
            ('Darwin', f'{p["apple"].get("system", "iOS")} with the files of the {p["apple"]["name"]} '
                       f'({p["apple"]["model"]}), build 24B119')]
    for key, value in rows:
        say(f'  {key:11} {value}')
    step('Checklist')
    for state, what, how in OcProfileLib.checklist(p, efi):
        say(f'  {state:8} {what}' + (f'\n           -> {how}' if how else ''))


def show_validation(efi: Path) -> bool:
    errors, warnings = C.validate(efi)
    for line in errors:
        say(f'  ERROR   {line}')
    for line in warnings:
        say(f'  warning {line}')
    if not errors:
        say('  ok      ready to boot' + (' (with the warnings above)' if warnings else ''))
    return not errors


def product_names(config: Path) -> list[str]:
    """The names Booter > Fastboot > Product gives the phone, in a config.plist (none when it cannot be read)."""
    try:
        product = C.read(config).get('Booter', {}).get('Fastboot', {}).get('Product', '')
    except C.ConfigError:
        return []
    return [n.strip() for n in product.split(',') if n.strip()] if isinstance(product, str) else []


def reuse_dump(dump: Path, ask) -> bool:
    """A dump of this phone already there: used again when asked (reading the phone again takes minutes)."""
    try:
        manifest = json.loads((dump / 'manifest.json').read_text())
    except (OSError, ValueError):
        return False
    made = manifest.get('date', '?').replace('T', ' ')
    how = 'with root' if manifest.get('root') else 'without root'
    if yes(ask, f'A dump of this phone from {made} ({how}) is here. Use it, rather than read the phone again?'):
        say(f'  using {dump}')
        return True
    return False


def wait_for_phone(device: Device, seconds: int = 600, pause=time.sleep) -> None:
    """Until a phone is there in Android or in its bootloader, saying what to do whenever that changes."""
    for tool in ('adb', 'fastboot'):
        if not device.has(tool):
            device.tool(tool)           # (raises, saying where to get it)
    said = None
    for _ in range(seconds // 2):
        state = device.state()
        if state in ('android', 'fastboot'):
            return
        if state != said:
            say('  ' + HELP.get(state, f'the phone is {state}'))
            say('  waiting for the phone (Ctrl-C ends it)')
            said = state
        pause(2)
    raise Stop('No phone in ten minutes: nothing was done.')


def wizard(a, device: Device, ask) -> int:
    out_root = (a.out or HERE / 'out').resolve()
    step('Phone')
    state = device.state()
    if state != 'android':
        existing = sorted(out_root.glob('*/EFI/' + C.CONFIG))
        if state == 'fastboot' and existing:
            product = device.getvar('product')
            match = next((c for c in existing if c.parents[2].name == product or product in product_names(c)), None)
            if match and yes(ask, f'An EFI for {product} is here. Boot it?'):
                return OpenCoreBoot.boot(device, match.parents[1], ask)
        raise Stop(HELP.get(state, f'the phone is {state}') +
                   ('' if state == 'absent' else '\nA dump is made with the phone in Android.'))
    props = device.props()
    name = OcProfileLib.codename(props)
    say(f'  {props.get("ro.product.manufacturer", "")} {props.get("ro.product.model", "")} ({name}), '
        f'Android {props.get("ro.build.version.release", "?")}')
    out = out_root / name
    if not reuse_dump(out / 'dump', ask):
        # (asked before su is tried: trying it is what makes Magisk ask on the phone)
        root = a.root or not a.yes and yes(ask, 'Use root, if the phone has it, to read the live device tree, the partitions and the '
                                  'stock boot image (its device trees and AVB footer; read only)?')
        step(f'Dump into {out / "dump"}')
        Dump(device, out / 'dump', say).run(root=root, firmware=not a.no_firmware)
    p = OcProfileLib.profile(out / 'dump')
    if p.get('vendor') not in OcProfileLib.socs.RECOGNISED:
        show(p)
        raise Stop(f'This phone has a {p.get("vendor") or "unknown"} chip: Darwin runs on Qualcomm Snapdragon phones, '
                   'and OpenCore drafts the MediaTek, Exynos and Tensor ones; this one it cannot.')
    step('EFI folder')
    efi = build(out / 'dump', out, a.darwin, a.kernel, a.loader, a.dtb, a.root_image, a.identity, a.arg, say,
                a.resident)
    offer_board(efi, a, p['codename'], ask)
    show(OcProfileLib.profile(out / 'dump'), efi)
    step('Validate')
    if show_validation(efi):
        return OpenCoreBoot.boot(device, efi, ask)
    say(f'\nThe EFI folder is at {efi}; what it lacks is above and in {out / "REPORT.md"}.')
    if p.get('vendor') in OcProfileLib.socs.TESTED:
        say('This is a tester\'s run: Darwin has no platform for this chip yet. Send REPORT.md (it holds the phone\'s model, '
            'chip, Android and this checklist, and no serial numbers); Docs/Testing.md says what else helps.')
    return 0


def offer_board(efi: Path, a, name: str, ask, asked: bool = False) -> bool:
    """When the built kernel or loader does not know this phone: its package into the Darwin checkout, both built
    again (asked first, or --add-board)."""
    darwin = find(a.darwin)
    unknown = any('does not name the board' in w for w in C.validate(efi)[1])
    if not unknown or darwin is None:
        return False
    if a.yes and not (asked or a.add_board):
        return False                    # (building the kernel again needs a Mac and an SDK: never without being asked)
    if not (asked or a.add_board or yes(ask, f'Darwin\'s kernel and loader do not know the {name} yet. Add its package to '
                                            f'{darwin} and build them with it (a few minutes)?')):
        say('  the kernel and loader were left as they are: the phone would not be known')
        return False
    step(f'The {name} brought into Darwin')
    return teach_darwin(efi, darwin, say)


COMMANDS = ('all', 'auto', 'doctor', 'devices', 'dump', 'info', 'build', 'configure', 'setup', 'init-device',
            'validate', 'pack', 'boot', 'run', 'log', 'root', 'shell', 'exec', 'qemu', 'here', 'space',
            'settings', 'replace', 'apple', 'install', 'backup', 'restore', 'once', 'dual', 'darwin', 'smbios', 'parts', 'state',
            'recovery', 'uefi', 'firmware')
# what is run on the phone itself, read and written with its own root
ON_PHONE = ('here', 'recovery', 'space', 'install', 'backup', 'restore', 'once', 'dual', 'darwin', 'parts', 'state')
# of those, the ones that also work from a computer over adb (root in Android there):
# everything they ask the phone is a root-shell command, and files made here are
# staged onto the phone first (Device.stage). Run on a computer without this they
# would take the computer for the phone and fail on its su.
OVER_ADB = ('install', 'backup', 'restore', 'once', 'dual', 'parts', 'state')


def device_for(command: str, serial: str | None = None, boot=None) -> Device:
    on_phone = Path('/dev/block/by-name').exists()
    if command in ON_PHONE and not boot and (on_phone or command not in OVER_ADB):
        return LocalDevice()
    return Device(serial)


def firmware(a, device) -> int:
    """The phone's own firmware for Darwin's drivers: read straight from its partitions through this UEFI's loader, or
    from a dump (DUMP/firmware), chosen by the phone's board and device tree. Read only."""
    from Library import OcFirmwareLib as F
    tree, board_name = None, a.board
    if a.path:
        folder = a.path / 'firmware' if (a.path / 'firmware').is_dir() else a.path
        step(f'The firmware in {folder}')
        source = F.Folder(folder)
        dtb = a.path / 'dtb' / 'android.dtb'
        if dtb.is_file():
            tree = OcDeviceTreeLib.parse_dtb(dtb.read_bytes())
        if board_name is None and (a.path / 'profile.json').is_file():
            board_name = json.loads((a.path / 'profile.json').read_text()).get('codename')
    else:
        listed = device.run('adb', ['devices', '-l'])[1] if device.has('adb') else ''
        sizes = F.adb_partitions(device) if 'product:UEFI' in listed else {}
        if sizes:
            # (this UEFI on adb, with "read": the device tree and the partitions both through adb, the port left as it is)
            step('The phone is in this UEFI: its device tree and its partitions, through adb')
            try:
                tree = OcDeviceTreeLib.parse_dtb(device.raw(['exec-out', 'tree'], 60))
            except Exception:
                tree = None
            if board_name is None:
                # (the loader's "platform NAME" line, the board it took itself for)
                said = re.findall(r'^platform ([a-z][a-z0-9_-]*) *$', device.run('adb', ['shell', 'log'], 60)[1], re.M)
                board_name = said[0] if said else None
            source = F.Phone(F.AdbDisk(device, sizes), say=say)
        elif 'product:UEFI' in listed:
            # (this UEFI on adb: its copy of the phone's device tree first, then its port is the loader's fastboot)
            step('The phone is in this UEFI: its device tree, then its fastboot')
            blob = device.raw(['exec-out', 'tree'], 60)
            try:
                tree = OcDeviceTreeLib.parse_dtb(blob)
            except Exception:                       # (an older UEFI without "tree": the board's features are enough)
                tree = None
            device.run('adb', ['shell', 'fastboot'])
            for _ in range(15):
                time.sleep(2)
                if device.state() == 'loader':
                    break
        if not sizes:
            state = device.state()
            if state != 'loader':
                raise Stop('The firmware is read through this UEFI (OpenDuet and the loader): start the phone into it, or '
                           'give a dump ("opencore dump", then "opencore firmware out/NAME/dump"). ' + HELP.get(state, ''))
            board_name = board_name or device.getvar('board')
            step(f'The partitions of {board_name or "the phone"}, read through the loader')
            source = F.Phone(F.LoaderDisk(device), say=say)
    board = {}
    darwin = OcDarwinLib.find(a.darwin)
    if board_name and darwin is not None:
        sys.path.insert(0, str(darwin / 'tools'))
        try:
            import boards
            board = boards.usable(board_name, 'opencore')[1].get(board_name, {})
        except (ImportError, SystemExit) as error:
            say(f'  {board_name}: no package read ({error}); the device tree alone says what to take')
    say(f'  the phone has: {F.describe(F.hardware(tree))}' if tree is not None else
        '  no device tree: the board\'s package alone says what to take')
    wanted = F.wants(board, tree, a.modem)
    if a.list:
        # the payload's "firmware" entry (tools/ios/run.sh): the loader reads these itself, each start
        Path(a.list).write_text(''.join(p + '\n' for p in F.patterns(wanted)))
        say(f'  {len(F.patterns(wanted))} patterns into {a.list}: the loader reads what they match from the partitions')
        return 0
    files = source.files()
    say(f'  {sum(len(v) for v in files.values())} files in the firmware folders')
    taken, missing = F.choose(files, wanted)
    out = a.out or HERE / 'out' / (board_name or 'phone') / 'firmware'
    step(f'What Darwin\'s drivers take, into {out}')
    report = F.write(taken, out, say)
    for want in missing:
        say(f'  {want.part:7} nothing found for {want.why} ({", ".join(want.patterns[:3])}...)')
    (out / 'firmware.json').write_text(json.dumps({'board': board_name, 'files': report,
                                                   'missing': [w.why for w in missing]}, indent=1))
    say('These files are the maker\'s: keep them to yourself (never in a kit, a ZIP or a repository).')
    return 0


def here(a, device) -> int:
    """The whole of it on the phone itself: read, build, check, pack. The last line is the image's path."""
    if not device.has_root():
        raise Stop(NEEDS_ROOT)
    props = device.props()
    name = OcProfileLib.codename(props) or 'phone'
    out = (a.out or HERE / 'out') / name
    step('Reading the phone (nothing is written to it)')
    Dump(device, out / 'dump', say).run(root=True, firmware=not a.no_firmware)
    step('Building the EFI folder')
    own = OcEntryLib.own_files(out / 'EFI')
    efi = build(out / 'dump', out, a.darwin, a.kernel, a.loader, a.dtb, a.root_image, a.identity, a.arg, say,
                a.resident, a.defconfig)
    if own:
        OcEntryLib.put_back(efi, own)
        say(f'  your own {", ".join(own)} kept')
    show(OcProfileLib.profile(out / 'dump'), efi)
    step('Validate')
    if not show_validation(efi):
        raise Stop('the image was not made: see the errors above')
    step('Packing the image')
    image = OpenCoreBoot.pack(efi, out / f'Darwin-{name}.img')
    say(f'  {OpenCoreBoot.size_text(image.stat().st_size)}: fastboot boot {image.name}')
    say(f'RESULT {image}')
    return 0


def usb_lines(p: dict) -> list[str]:
    """What came of the phone's USB controller: the driver put together for it, or why there is none."""
    usb = p.get('usb') or {'why': 'the device tree could not be read'}
    if usb.get('why'):
        return [f'USB: no driver: {usb["why"]}.', '  The UEFI starts, but does not answer adb']
    return [f'USB: {usb["controller"]} at {usb["base"]:#x}' + (f', {usb["state"]} now' if usb.get('state') else ''),
            f'  Its driver was put together from the phone ({len(usb["steps"])} steps): the UEFI answers adb',
            *([] if usb.get('clocks') else [f'  (which clock bits are the port\'s on {usb["chip"]} is not known here: they stay as '
                                            'the bootloader left them)'])]


def free_ram(dump: Path):
    """FREE(address) of pack_uefi: by the phone's own tree, as its bootloader filled it in."""
    try:
        root = OcDeviceTreeLib.parse_dtb((dump / 'dtb/android.dtb').read_bytes())
    except (OSError, OcDeviceTreeLib.TreeError):
        return lambda base: True                 # (not known: what the config says is taken)
    regs = OcProfileLib.regs_by_path(root)
    return lambda base: not OcProfileLib.payload_room(root, regs, base)


def no_kernel(p: dict, efi: Path) -> list[str]:
    """Why the image is to be the UEFI alone, or []: no kernel here, or one this phone cannot run."""
    if not (efi / C.load(efi)['Kernel']['Path']).is_file():
        return ['this kit has no kernel in it']
    why = []
    if p['cpus'].get('atomics') is False:
        why.append('the cores are ARMv8.0, the kernel needs ARMv8.2')
    if p['blocks'].get('gic_v2') and not p['blocks'].get('gic'):
        why.append('the phone has a GICv2, the kernel needs a GICv3')
    return why or C.validate(efi)[0]


def recovery(a, device) -> int:
    """opencore recovery [ZIP]: from a custom recovery (Platform/OpenRecovery), to files on the phone's storage. No
    partition is written but, with --install, the one this recovery is started from: the UEFI takes its place."""
    if not device.has_root():
        raise Stop('the recovery gave no root shell')
    root = a.out or OcRecoveryLib.storage(a.path)
    if root is None and a.install:
        raise Stop('there is no storage to keep the copy of the recovery on (encrypted?): nothing was written')
    if root is None:
        # (not TMPDIR, which update-binary clears behind this)
        root = OcRecoveryLib.IN_RAM
        say(f'  note: no storage to keep it on (encrypted?): it stays in RAM. Before a restart: adb pull {root}')
    props = device.props()
    name = OcProfileLib.codename(props) or 'phone'
    out = root / name
    step('1. Reading the phone')
    Dump(device, out / 'dump', say).run(root=True, firmware=False)
    p = OcProfileLib.profile(out / 'dump')
    say(f'  {p["maker"]} {p["marketname"] or p["model"]} ({p["codename"]}), {p["soc_name"] or p["soc"] or "chip not known"}')
    place = cannot = None
    if a.install:
        try:
            place = OcRecoveryLib.place_of(device, props, say)
            say(f'  {place.found}')
        except DeviceError as error:
            cannot = error                       # (the image is made all the same: it can be started from a computer)
    step('2. Building its EFI folder')
    darwin = find(a.darwin)
    efi = build(out / 'dump', out, a.darwin, a.kernel, a.loader, a.dtb, None, None, a.arg, say)
    why = no_kernel(p, efi)
    for old in out.glob('*.img'):
        old.unlink()                             # (an earlier flash's: one image is there, this one's)
    if why:
        step('3. Making the UEFI (OpenDuet and the loader, no kernel)')
        for each in why:
            say(f'  {each}')
        for each in usb_lines(p):
            say(f'  {each}')
        # (dualboot=1, in recovery's place: the loader clears misc's "start recovery" where it can reach it)
        base, payload = OpenCoreBoot.uefi_alone(efi, darwin, free_ram(out / 'dump'), 'dualboot=1' if a.install else '')
        image = OpenCoreBoot.image_of(efi, payload, out / f'UEFI-{name}.img', base)
    else:
        step('3. Making the image (OpenDuet, the loader, the kernel)')
        base, loader = OpenCoreBoot.chosen_loader(efi, darwin)
        payload = OpenCoreBoot.payload_of(efi, ['dualboot=1'] if a.install else None, loader=loader, base=base)
        image = OpenCoreBoot.image_of(efi, payload, out / f'Darwin-{name}.img', base)
    if not p['display'].get('framebuffer'):
        say('  note: the screen\'s address is not in the phone\'s tree: the image starts with a dark screen')
    if p['maker'].lower() == 'samsung':
        say('  note: a Samsung has no fastboot: it can only be started from a partition, at your own risk')
    if cannot:
        OcRecoveryLib.hand_over(root)
        raise Stop(f'The UEFI was made, but cannot take the recovery\'s place: {cannot}.\nNothing was written. From a computer: '
                   f'fastboot boot, with {image}')
    if place:
        step('4. Putting it in the recovery\'s place')
        folder, name = OcRecoveryLib.copies(out), Path(place.block).name
        record, stock = OcRecoveryLib.stock_of(device, place, folder, say)
        boot = OcInstallLib.partition(device, 'boot') if place.target == 'recovery' else None
        written = OpenCoreBoot.for_place(efi, place.target, stock, base, payload, Path(boot).read_bytes() if boot else b'',
                                         pick_of(a, efi.parent) if place.target == 'boot' else b'')
        if place.target == 'boot':
            say(f'  {name}: Android\'s kernel and RAM disk as they were, the UEFI beside them')
        OcRecoveryLib.take_place(device, written, place.block, record, folder, out, say)
        OcRecoveryLib.hand_over(Path(folder))
        OcRecoveryLib.hand_over(root)
        say()
        say('  The UEFI is in the recovery\'s place. Android starts as before.')
        say('  The UEFI again: the phone off, then volume up + power.')
        say(f'  What was in {name}: {record["file"]}')
        say(f'  To have the recovery back: fastboot flash {name}, and that file')
        say(f'RESULT {image}')
        return 0
    OcRecoveryLib.hand_over(root)
    say()
    say(f'  {OpenCoreBoot.size_text(image.stat().st_size)}: {image}')
    say(f'  Start it from a computer: fastboot boot {image.name}')
    say('  Nothing was written to a partition.')
    say(f'RESULT {image}')
    return 0


def space(a, device) -> int:
    if not device.has_root():
        raise Stop(NEEDS_ROOT)
    if a.remove:
        OcSpaceLib.remove(device, say)
    elif a.path:
        OcSpaceLib.add(device, a.path.absolute(), say)
    else:
        word = OcSpaceLib.status(device)
        say({'normal': '  no system image is installed', 'installed': '  a DSU image is installed',
             'running': '  the phone is running a DSU'}[word])
        say(f'  free in /data: {OcSpaceLib.free_bytes(device) >> 20} MiB')
    return 0


def entry(a) -> int:
    efi = need(a.path, 'EFI folder')
    if a.command == 'replace':
        if len(a.commands) != 2:
            raise Stop(f'usage: opencore replace EFI {{{"|".join(OcEntryLib.PARTS)}}} FILE')
        OcEntryLib.replace(efi, a.commands[0], Path(a.commands[1]))
        say(f'  your own {a.commands[0]} is in')
        show_validation(efi)
        return 0
    if a.enable or a.disable or a.set_boot_args is not None:
        OcEntryLib.change(efi, a.enable, a.disable, a.set_boot_args)
    if a.command == 'smbios':
        if a.set or a.generate:
            if any('=' not in each for each in a.set):
                raise Stop('--set KEY=VALUE')
            OcSmbiosLib.change(efi, dict(each.split('=', 1) for each in a.set), a.generate)
        found = OcSmbiosLib.show(efi)
        if a.json:
            print(json.dumps(found, indent=1))
            return 0
        say(f'  Seed {found["Seed"] or "none: random at every start"} ({found["SystemProductName"]})')
        for field in found['fields']:
            say(f'  {field["key"]:18} {field["value"] or field["derived"] or "-"}{"  (yours)" if field["value"] else ""}')
        return 0
    found = OcEntryLib.settings(efi)
    if a.json:
        print(json.dumps(found, indent=1))
        return 0
    say(f'  boot-args: {found["boot_args"]}')
    for driver in found['drivers']:
        say(f'  [{"x" if driver["enabled"] else " "}] {driver["name"]}  {driver["comment"]}')
    return 0


def apple(a) -> int:
    """opencore apple [EFI] [--model iPhone12,1] [--identity IPSW|DeviceTree.bin]: which iPhone Darwin is told it is."""
    table = OcAppleLib.models()
    if a.path is None:
        for model, each in table.items():
            say(f'  {model:11} {each["name"]:18} {each["width"]}x{each["height"]}' + ('  (seen to boot)' if each.get('tested') else ''))
        if a.width and a.height:
            say(f'  nearest a {a.width}x{a.height} screen: {OcAppleLib.nearest(a.width, a.height)}')
        return 0
    efi = need(a.path, 'EFI folder')
    model = a.model or OcAppleLib.current(efi)['model']
    if a.model or a.identity:
        say('  ' + OcAppleLib.choose(efi, model, a.identity))
        show_validation(efi)
        return 0
    found = OcAppleLib.current(efi)
    screen = C.load(efi)['UEFI']['Output']
    near = OcAppleLib.nearest(screen['Width'], screen['Height']) if screen.get('Width') and screen.get('Height') else ''
    if a.json:
        print(json.dumps({**found, 'nearest': near,
                          'models': [{'model': m, **each} for m, each in table.items()]}, indent=1))
        return 0
    say(f'  {found["name"]} ({found["model"]})')
    if near:
        say(f'  the nearest to this phone\'s screen: {near}')
    return 0


def pick_of(a, work: Path) -> bytes:
    """OpenPick: a release kit's, or built here."""
    # (the kit's own, where this runs from a kit -- the app's case -- or in a checkout: nothing to build on a phone)
    kit = find(a.darwin)
    ready = kit / 'prebuilt/OpenPick' if kit else None
    if ready and ready.is_file():
        return ready.read_bytes()
    try:
        return OcDualLib.build(work / 'OpenPick').read_bytes()
    except (OcDualLib.DualError, OcDuetLib.DuetError) as error:
        raise Stop(str(error))


def dual(a, device) -> int:
    efi = need(a.path, 'EFI folder')
    # darwin.pick= is OpenPick's, not Darwin's: OpenPick scans the tree ABL hands it, which carries the boot
    # image's own command line, so the pick goes there (compose's cmdline, the offline RAM-try image) and
    # never into the payload behind the picker. On the phone there is no such image to carry it, so a pick
    # given there is simply not forwarded.
    pick_args = [arg for arg in (a.arg or []) if arg.startswith('darwin.pick=')]
    # darwin.keys=1: OpenPick reads volume up itself (v2: volume up held after the logo starts Darwin,
    # anything else Android). darwin.keys=invert (v3): no key or volume down starts Darwin's UEFI menu,
    # volume up held after the logo starts Android. The key addresses are pickerkeys= from EFI.
    keys = None
    invert_keys = 'darwin.keys=invert' in (a.arg or [])
    if 'darwin.keys=1' in (a.arg or []) or invert_keys:
        words = OcEntryLib.settings(efi)['boot_args'].split() + C.picker_args(efi, C.load(efi))
        given = next((w[11:] for w in words if w.startswith('pickerkeys=')), '')
        try:
            keys = tuple(int(v, 16) for v in given.split(','))
            assert len(keys) == 6
        except (ValueError, AssertionError):
            raise Stop('darwin.keys= requires pickerkeys=CORE,CNFG,OBSERVER,EE,PON,UP in the EFI folder: '
                       'OpenPick would have no keys to read')
        if invert_keys:
            say('  OpenPick reads the keys (inverted): no key or volume down starts Darwin menu, volume up held after the logo starts Android')
        else:
            say('  OpenPick reads the keys: volume up held after the logo starts Darwin, anything else Android')
    # (dualboot=1: the loader clears the "start recovery" note Android may have left, so the next start is Android)
    darwin_args = [*[arg for arg in (a.arg or [])
                     if not arg.startswith(('darwin.pick=', 'darwin.keys='))], 'dualboot=1']
    darwin = OpenCoreBoot.darwin_of(efi, darwin_args, find(a.darwin))
    if a.boot:
        try:
            stock = a.boot.read_bytes()
            # Header 4 too, offline: making the image writes nothing, and a v4 phone (chenfeng, GKI: recovery
            # ramdisk-only, started with boot's kernel) is exactly the one whose pair has to be looked at
            # before any flash. Plain first; gzip where the pair does not fit the partition the stock file
            # came from (chenfeng: 99 MiB plain in 96 MiB). The on-phone dual keeps its own guards (a recovery
            # partition of its own, no force_normal_boot mark: refused), so this image is for a RAM try and
            # tools/verify-dual-install.py, not a flash by itself.
            pick = pick_of(a, efi.parent)
            image = OcDualLib.compose(pick, stock, darwin, cmdline=' '.join(pick_args), versions=(3, 4),
                                      keys=keys, invert_keys=invert_keys)
            if len(image) > len(stock):
                # Plain squeezed before gzip: chenfeng's ABL inflates the pair from RAM (both picks proven
                # 2026-12-20) but would not start it flashed gzip, rollback index preserved and vbmeta
                # verification off, still fastboot -- so the boot kernel stays plain as stock's is and the
                # room is found inside Darwin's payload (ramdisk/resident LZ4, the loader inflates them).
                squeezed = OpenCoreBoot.darwin_of(efi, darwin_args, find(a.darwin), squeeze=True)
                image = OcDualLib.compose(pick, stock, squeezed, cmdline=' '.join(pick_args),
                                          versions=(3, 4), keys=keys, invert_keys=invert_keys)
                if len(image) <= len(stock):
                    say(f'  the pair plain does not fit {len(stock) >> 20} MiB unsqueezed: ramdisk/resident '
                        f'LZ4-squeezed in the payload, the boot kernel plain, {len(image) >> 20} MiB -- '
                        f'the loader in it must be one that inflates them (rebuilt from this tree)')
            if len(image) > len(stock):
                image = OcDualLib.compose(pick, stock, darwin, cmdline=' '.join(pick_args), versions=(3, 4),
                                          pack='gzip', keys=keys, invert_keys=invert_keys)
                say(f'  the pair plain does not fit {len(stock) >> 20} MiB even squeezed: packed gzip, '
                    f'{len(image) >> 20} MiB -- whether ABL inflates a flashed boot kernel is for a RAM try to say')
            # (the partition's own footer, if the file is the whole partition: a bootloader wants one to start it)
            image = OcAvbLib.sealed(image, stock)
        except (OcDualLib.DualError, OcAvbLib.AvbError) as error:
            raise Stop(str(error))
        out = a.out or efi.parent / 'dual.img'
        out.write_bytes(image)
        say(f'{out}: {OpenCoreBoot.size_text(len(image))}, Android from {a.boot.name} and Darwin')
        return 0
    if not device.has_root():
        raise Stop(NEEDS_ROOT)
    OcInstallLib.dual(device, pick_of(a, efi.parent), darwin, product_names(efi / C.CONFIG), efi.parent,
                      a.i_have_a_copy, say=say)
    return 0


def parts(a, device) -> int:
    work = a.out or HERE / 'out'
    work.mkdir(parents=True, exist_ok=True)
    if a.copy:
        table, _ = OcPartitionLib.table_of(device)
        say(f'RESULT {OcPartitionLib.keep_copy(device, table, work, OcInstallLib.BACKUPS, say)}')
    elif a.delete:
        OcPartitionLib.remove(device, a.delete, work, a.i_have_a_copy, say=say)
    elif a.make:
        OcPartitionLib.make(device, a.make, a.size, work, a.i_have_a_copy, say=say,
                                shrink_userdata=a.shrink_userdata)
    elif a.restore:
        OcPartitionLib.restore(device, a.restore, work, a.i_have_a_copy, say=say)
    else:
        found = OcPartitionLib.listing(device)
        if a.json:
            print(json.dumps(found))
            return 0
        for p in found['partitions']:
            say(f'  {"*" if p["yours"] else " "} {p["number"]:3} {p["name"]:24} {p["mib"]:8} MiB')
        say(f'  free behind userdata: {", ".join(f"{m} MiB" for m in found["free_mib"]) or "none"}'
            f'   (* can be removed; {found["disk"]})')
    return 0


def install(a, device) -> int:
    if not device.has_root():
        raise Stop(NEEDS_ROOT)
    if a.command == 'restore':
        OcInstallLib.restore(device, say=say)
        return 0
    if a.command == 'once':
        efi = need(a.path, 'EFI folder')
        say('  packing the image (kernel, small image, resident, gzip)')
        image = OpenCoreBoot.pack(efi, efi.parent / 'install.img', darwin=find(a.darwin))
        say(f'  packed {image} ({image.stat().st_size >> 20} MiB)')
        OcInstallLib.once(device, image, product_names(efi / C.CONFIG), a.i_have_a_copy, say=say)
        if a.reboot:
            say('  restarting')
            device.su('reboot')
        return 0
    if not a.target:
        raise Stop(f'which partition? --target {" or ".join(OcInstallLib.targets(device))}')
    if a.command == 'backup':
        record = OcInstallLib.backup(device, a.target, say=say)
        say(f'RESULT {record["file"]}')
        return 0
    efi = need(a.path, 'EFI folder')
    if a.target == 'recovery':
        # Not pack(): that is the RAM image (header as the config says, no AVB footer, no dualboot=1).
        # Flashed into recovery_a on chenfeng (2026-12-20) ABL would not start it, misc's recovery
        # note was never cleared, and every start dropped to fastboot with the slot marked
        # unbootable. The recovery's place takes for_place(), as the on-phone recovery flow does:
        # the stock recovery's own header/page/os_version/trees, kernel packed as theirs, AVB
        # sealed for 'recovery', and dualboot=1 so the loader clears the recovery note.
        record = OcInstallLib.backup(device, 'recovery', say=say)
        stock_file = efi.parent / 'stock-recovery.img'
        say('  reading the recovery that is there, to pack Darwin in its place')
        if not device.pull(record['file'], stock_file) or not stock_file.is_file():
            raise Stop(f'the copy of the recovery ({record["file"]}) could not be read back: nothing was written')
        # A GKI recovery has no kernel of its own (chenfeng: ramdisk only, the kernel is boot's):
        # for_place packs OpenDuet as boot's kernel is packed, in the recovery's own structure.
        boot_record = OcInstallLib.backup(device, 'boot', say=say)
        boot_file = efi.parent / 'stock-boot.img'
        say('  reading boot too, for how its kernel is packed')
        if not device.pull(boot_record['file'], boot_file) or not boot_file.is_file():
            raise Stop(f'the copy of boot ({boot_record["file"]}) could not be read back: nothing was written')
        base, loader = OpenCoreBoot.chosen_loader(efi, find(a.darwin))
        payload = OpenCoreBoot.payload_of(efi, ['dualboot=1'], loader=loader, base=base)
        image = efi.parent / 'install.img'
        stock = stock_file.read_bytes()
        packed = OpenCoreBoot.for_place(efi, 'recovery', stock, base, payload, boot_file.read_bytes())
        # Checked against the stock recovery before the write: header unchanged, kernel decompresses to
        # OpenDuet, AVB digest the image's. A ramdisk-only (GKI) stock recovery is named there: chenfeng's
        # stock-format image still looped to fastboot (2026-12-20), so what ABL does with a kernel placed
        # in recovery is not assumed -- tools/verify-recovery-install.py shows the whole diff first.
        for line in OpenCoreBoot.check_place(packed, stock, 'recovery'):
            say(f'  {line}')
        image.write_bytes(packed)
        say(f'  packed {image} ({image.stat().st_size >> 20} MiB), in the stock recovery\'s format')
    else:
        say('  packing the image (kernel, small image, resident, gzip)')
        image = OpenCoreBoot.pack(efi, efi.parent / 'install.img', darwin=find(a.darwin))
        say(f'  packed {image} ({image.stat().st_size >> 20} MiB)')
    OcInstallLib.install(device, str(image), product_names(efi / C.CONFIG), a.target, a.i_have_a_copy, say=say)
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog='opencore', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', action='version', version=f'Darwin OpenCore {__version__}')
    ap.add_argument('-s', '--serial', help='the phone, when more than one is plugged in')
    ap.add_argument('command', nargs='?', default='all', choices=COMMANDS)
    ap.add_argument('path', nargs='?', type=Path, help='DUMP or EFI, as the command says')
    ap.add_argument('commands', nargs='*', help='exec: the commands, each one argument ("ls /")')
    ap.add_argument('--via', choices=('logdump', 'usb'), default='logdump',
                    help='shell, exec: how the output comes back (logdump: root in Android; usb: the resident loader)')
    ap.add_argument('--type', dest='typed', help='qemu: type these commands (; between them) instead of a live shell')
    ap.add_argument('--screenshot', type=Path, help='qemu: the screen as a PNG when it is done')
    ap.add_argument('--until', help='qemu: stop once the log shows this text (with --screenshot: the screen then)')
    ap.add_argument('--no-picker', action='store_true', help='qemu: straight past the boot picker')
    ap.add_argument('--duet', action='store_true', help='qemu: the phone\'s own boot, OpenDuet and all, on the serial port')
    ap.add_argument('-o', '--out', type=Path)
    ap.add_argument('--root', action='store_true', help='dump: read with root as well (read only)')
    ap.add_argument('--yes', action='store_true', help='all: ask nothing: read the phone (without root unless --root), '
                    'build the EFI folder and boot it from RAM (auto is this, and waits for the phone)')
    ap.add_argument('--install', action='store_true', help='recovery: put the UEFI where this phone\'s recovery is started '
                                                           'from, a copy of what is there first')
    ap.add_argument('--no-firmware', action='store_true', help='dump, here: leave the firmware out')
    ap.add_argument('--board', help='firmware: the phone\'s package (default: the one the loader names)')
    ap.add_argument('--modem', action='store_true', help='firmware: the modem\'s too (some 100 MB)')
    ap.add_argument('--list', metavar='FILE', help='firmware: only the patterns, for the loader to read the files itself')
    ap.add_argument('--remove', action='store_true', help='space: give the room back')
    ap.add_argument('--enable', action='append', default=[], help='settings: switch a driver of Kernel > Add on')
    ap.add_argument('--disable', action='append', default=[], help='settings: switch a driver of Kernel > Add off')
    ap.add_argument('--set-boot-args', help='settings: the boot arguments, all of them')
    ap.add_argument('--target', choices=OcInstallLib.TARGETS, help='install, backup: which partition')
    ap.add_argument('--set', action='append', default=[], help='smbios: KEY=VALUE (empty: the seed\'s again)')
    ap.add_argument('--generate', action='store_true', help='smbios: another identity')
    ap.add_argument('--copy', action='store_true', help='parts: keep a copy of the table, change nothing')
    ap.add_argument('--delete', metavar='NAME', help='parts: remove a partition behind userdata')
    ap.add_argument('--make', metavar='NAME', help='parts: a new partition behind userdata')
    ap.add_argument('--size', type=int, default=0, help='parts --make: MiB (0: all the free room)')
    ap.add_argument('--shrink-userdata', action='store_true',
                    help='parts --make: take the room from userdata\'s tail (erases Android\'s data: format in recovery after)')
    ap.add_argument('--restore', metavar='FILE', help='parts: the table from a copy')
    ap.add_argument('--boot', type=Path, help='dual: the phone\'s boot image, to make the image without writing it')
    ap.add_argument('--i-have-a-copy', action='store_true',
                    help='install --target boot, once: the copy of boot is off the phone')
    ap.add_argument('--reboot', action='store_true', help='once: restart the phone when it is ready')
    ap.add_argument('--darwin', type=Path)
    ap.add_argument('--kernel', type=Path)
    ap.add_argument('--loader', type=Path)
    ap.add_argument('--dtb', type=Path, help='build: the device trees ABL is given (default: the dump\'s)')
    ap.add_argument('--root-image', type=Path)
    ap.add_argument('--identity', type=Path, help='build, apple: the iPhone\'s device tree (DeviceTree.bin, an IM4P, or the '
                    'IPSW itself): the identity Darwin is given')
    ap.add_argument('--model', help='apple, init-device: the iPhone this phone is made to be (iPhone12,1; opencore apple lists them)')
    ap.add_argument('--resident', type=Path, help='build: an image the loader puts at its resident place as the root '
                    '(md0), the RAM disk then md1: the RAM part of a Darwin boot whose system is on the phone (flashboot.apfs)')
    ap.add_argument('--defconfig', help='build: merge kernel boot-args from arch/arm64/configs/NAME_defconfig')
    ap.add_argument('--device', help='build: synthesize EFI from device/*/<NAME>/product.json when no ADB dump exists')
    ap.add_argument('--arg', action='append')
    ap.add_argument('--add-board', action='store_true', help='build: a phone Darwin does not know yet: its package '
                    'into the Darwin checkout, the kernel and loader built again with it')
    ap.add_argument('--json', action='store_true', help='info: the profile as JSON; validate: the errors and warnings '
                    'as JSON')
    ap.add_argument('--secs', type=int, help='run, boot: seconds the kernel runs before it comes back to the loader (run: 60); '
                    'qemu --duet --until: seconds to wait for the text (300)')
    ap.add_argument('--profile', choices=tuple(OpenCoreSetup.PRESET_ARGS),
                    help='configure: apply a named boot preset (bringup, smp, arcturus, save)')
    ap.add_argument('--hz', type=int, choices=(60, 120), help='configure: panel refresh rate (60 or 120)')
    ap.add_argument('--cpus', type=int, help='configure/init-device: CPU core count (1..16)')
    ap.add_argument('--scale', type=int, choices=(1, 2), help='configure: console font scale (1 or 2)')
    ap.add_argument('--picker', dest='picker', action='store_true', default=None, help='configure: show boot picker')
    ap.add_argument('--hide-picker', dest='picker', action='store_false', help='configure: hide boot picker')
    ap.add_argument('--timeout', type=int, help='configure: OpenCore boot picker timeout seconds')
    ap.add_argument('--save-data', dest='save_data', action='store_true', default=None,
                    help='configure: enable persistent /private/var + AllowFlashWrite')
    ap.add_argument('--no-save-data', dest='save_data', action='store_false',
                    help='configure: keep /private/var in RAM (AllowFlashWrite=False)')
    ap.add_argument('--drop-arg', action='append', help='configure: remove boot-arg key')
    ap.add_argument('--soc', help='init-device: Qualcomm SoC identifier (e.g. sm8550, sm7325)')
    ap.add_argument('--vendor', default='qcom', help='init-device: device vendor folder (default: qcom)')
    ap.add_argument('--title', help='init-device: human-readable device name')
    ap.add_argument('--width', type=int, help='init-device: screen width (default: 1080); apple: the phone\'s, to find the nearest iPhone')
    ap.add_argument('--height', type=int, help='init-device: screen height (default: 2400); apple: the same')
    ap.add_argument('--framebuffer', default='', help='init-device: splash framebuffer hex address')
    return ap


def located(path: Path | None) -> Path | None:
    """PATH as given, from where opencore was run; a relative one not there but in OpenCore's own folder (out/NAME/...,
    as Darwin's tools/opencore.sh gives it) is taken from there."""
    if path is None or path.is_absolute() or path.exists() or not (HERE / path).exists():
        return path
    return HERE / path


def need(path: Path | None, what: str) -> Path:
    if path is None or not path.exists():
        raise Stop(f'which {what}? opencore {"build" if what == "dump" else "validate"} PATH ("opencore --help")')
    return path.resolve()


def main(argv=None, device: Device | None = None, ask=input) -> int:
    a = parser().parse_args(argv)
    a.path = located(a.path)
    if a.path and a.path.is_file() and a.path.name == 'config.plist' and a.path.parent.name == 'OC':
        a.path = a.path.parents[1]                  # (EFI/OC/config.plist given: its EFI folder)
    if a.command == 'recovery' and device is None:
        device = OcRecoveryLib.RecoveryDevice()
    device = device or device_for(a.command, a.serial, a.boot)
    try:
        if a.command == 'here':
            return here(a, device)
        if a.command == 'recovery':
            return recovery(a, device)
        if a.command == 'space':
            return space(a, device)
        if a.command in ('settings', 'replace', 'smbios'):
            return entry(a)
        if a.command == 'apple':
            return apple(a)
        if a.command in ('install', 'backup', 'restore', 'once'):
            return install(a, device)
        if a.command == 'parts':
            return parts(a, device)
        if a.command == 'dual':
            return dual(a, device)
        if a.command == 'darwin':
            OcInstallLib.darwin_reboot(device, a.i_have_a_copy, say=say)
            return 0
        if a.command == 'state':
            found = OcInstallLib.boot_state(device)
            if a.json:
                print(json.dumps(found))
            else:
                say(f'  boot: {found["boot"]}' + (f'  (the copy from before: {found["copy"]})' if found['copy'] else ''))
            return 0
        if a.command == 'auto':
            a.yes = True
            step('Plug the phone in')
            wait_for_phone(device)
        if a.command in ('all', 'auto'):
            return wizard(a, device, (lambda question: 'y') if a.yes else ask)
        if a.command == 'doctor':
            return doctor()
        if a.command == 'devices':
            return devices()
        if a.command == 'firmware':
            return firmware(a, device)
        if a.command == 'dump':
            props = device.props() if device.state() == 'android' else {}
            name = OcProfileLib.codename(props) or 'phone'
            out = a.out or HERE / 'out' / name / 'dump'
            step(f'Dump into {out}')
            Dump(device, out, say).run(root=a.root, firmware=not a.no_firmware)
            show(OcProfileLib.profile(out))
            return 0
        if a.command == 'info' and a.path and a.path.is_file():
            for line in OpenCoreBoot.describe(a.path.read_bytes()):
                say(line)
            return 0
        if a.command == 'info' and a.path and (a.path / C.CONFIG).is_file():
            for line in efi_summary(a.path):
                say(line)
            return 0
        if a.command == 'info':
            p = OcProfileLib.profile(need(a.path, 'dump'))
            if a.json:
                print(json.dumps(p, indent=1, default=str))
            else:
                show(p)
            return 0
        if a.command == 'build':
            if a.device and a.path is None:
                p = OcProfileLib.profile_from_product(a.device, a.darwin)
                out = a.out or HERE / 'out' / p['codename']
                step(f'EFI folder in {out / "EFI"}')
                efi = build(None, out, a.darwin, a.kernel, a.loader, a.dtb, a.root_image, a.identity, a.arg, say,
                            a.resident, a.defconfig, profile_data=p)
                if a.add_board:
                    offer_board(efi, a, p['codename'], ask, asked=True)
                show(p, efi)
            else:
                dump = need(a.path, 'dump')
                out = a.out or dump.parent
                step(f'EFI folder in {out / "EFI"}')
                efi = build(dump, out, a.darwin, a.kernel, a.loader, a.dtb, a.root_image, a.identity, a.arg, say,
                            a.resident, a.defconfig)
                if a.add_board:
                    offer_board(efi, a, OcProfileLib.profile(dump)['codename'], ask, asked=True)
                show(OcProfileLib.profile(dump), efi)
            step('Validate')
            show_validation(efi)
            return 0
        if a.command in ('configure', 'setup'):
            efi = need(a.path, 'EFI folder')
            picker_val = False if a.no_picker else a.picker
            OpenCoreSetup.configure_efi(
                efi,
                profile=a.profile,
                hz=a.hz,
                cpus=a.cpus,
                scale=a.scale,
                picker=picker_val,
                timeout=a.timeout,
                save_data=a.save_data,
                add_args=a.arg,
                drop_args=a.drop_arg,
                darwin=a.darwin,
                ask=ask,
            )
            return 0
        if a.command == 'init-device':
            codename = str(a.path or a.device or '')
            if not codename or not a.soc:
                raise Stop('usage: opencore init-device CODENAME --soc sm8550 [--vendor xiaomi] [--title "Xiaomi 13"]')
            dev_dir = OpenCoreSetup.init_device(
                codename,
                soc=a.soc,
                vendor=a.vendor,
                title=a.title,
                width=a.width or 1080,
                height=a.height or 2400,
                framebuffer=a.framebuffer,
                cpus=a.cpus or 8,
                defconfig=a.defconfig or 'qcom_generic',
                darwin=a.darwin,
                model=a.model,
            )
            say(f'device scaffolded: {dev_dir}')
            return 0
        if a.command == 'validate' and a.json:
            errors, warnings = C.validate(need(a.path, 'EFI folder'))
            print(json.dumps({'ready': not errors, 'errors': errors, 'warnings': warnings}, indent=1))
            return 1 if errors else 0
        if a.command == 'validate':
            step('Validate')
            return 0 if show_validation(need(a.path, 'EFI folder')) else 1
        if a.command == 'pack':
            efi = need(a.path, 'EFI folder')
            image = OpenCoreBoot.pack(efi, a.out or efi.parent / 'boot.img', a.arg, find(a.darwin))
            say(f'{image}: {OpenCoreBoot.size_text(image.stat().st_size)}')
            for line in OpenCoreBoot.describe(image.read_bytes())[:2]:
                say(f'  {line}')
            return 0
        if a.command == 'uefi':
            efi = need(a.path, 'EFI folder')
            dump = efi.parent / 'dump'
            image = OpenCoreBoot.pack_uefi(efi, a.out or efi.parent / 'uefi.img', find(a.darwin), free_ram(dump))
            say(f'{image}: {OpenCoreBoot.size_text(image.stat().st_size)}')
            return 0
        if a.command == 'boot':
            return OpenCoreBoot.boot(device, need(a.path, 'EFI folder'), ask, a.secs)
        if a.command == 'run':
            return OpenCoreBoot.run(device, need(a.path, 'EFI folder'), ask, a.secs or 60)
        if a.command == 'log':
            target = a.out or (a.path / 'logs' if a.path else HERE / 'out' / 'logs')
            return OpenCoreBoot.read_log(device, target, ask)
        if a.command == 'root':
            image = OcRamDiskLib.make(need(a.path, 'EFI folder'), a.darwin, say=say)
            if image is None:
                return 1
            say(f'{image}: {image.stat().st_size >> 10} KiB')
            return 0
        if a.command in ('shell', 'exec'):
            if a.command == 'exec' and not a.commands:
                raise Stop('which commands? opencore exec EFI "ls /" "df"')
            return OpenCoreShell.shell(device, need(a.path, 'EFI folder'), ask, a.via, a.secs or 45,
                                       a.commands if a.command == 'exec' else None, a.darwin)
        if a.command == 'qemu' and a.duet:
            return OpenCoreShell.qemu_duet(need(a.path, 'EFI folder'), a.until, a.secs or 300)
        if a.command == 'qemu':
            return OpenCoreShell.qemu(need(a.path, 'EFI folder'), a.screenshot,
                                      a.typed.replace(';', '\n') if a.typed else None, a.until, not a.no_picker,
                                      a.darwin)
    except (Stop, DeviceError, BuildError, C.ConfigError, OcDuetLib.DuetError, OcBootImageLib.ImageError,
            OcProfileLib.ProfileError) as why:
        say(f'\n{why}')
        return 1
    except (KeyboardInterrupt, EOFError):
        say('\nStopped.')
        return 1
    except OSError as error:
        if error.errno != errno.ENOSPC:
            raise
        say(f'\nNo room left for {error.filename or "what was being written"}')
        return 1
    return 0
