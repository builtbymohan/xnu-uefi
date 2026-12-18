#!/usr/bin/env python3
"""A release kit of Darwin OpenCore: one zip for macOS, Windows and Linux with the kernel and the loader built, so that
whoever boots a phone needs Python 3.12 and Google's platform-tools and nothing else: no Mac, no SDK, no compiler.

  tools/opencore-kit.py [-o OUT.zip] [--kernel FILE]
  tools/opencore-kit.py --twrp [--install] --python FILE [-o OUT.zip] [--kernel FILE]

The kit is the parts of this checkout that OpenCore reads (as git has them, so nothing of a phone or of Apple's that
lies untracked beside them), and prebuilt/: the kernel (kernel/build.sh's: DEVELOPMENT, or KERNEL_CONFIG's;
--kernel for another), a loader made now with the placeholder identity, whatever identity this checkout's own loader
carries, OpenDuet and the RAM disk's launchd. A phone the kernel was not built with is described in its EFI folder,
and the kernel takes it from the boot image.

Unzip, plug the phone in, and open Darwin.command (macOS, Linux) or Darwin.bat (Windows).

--twrp makes the ZIP a custom recovery flashes instead (boot/opencore/Docs/TWRP.md): the same kit with a Python that
runs on the phone, which reads the phone and makes its EFI folder and UEFI there. It is the Python of
PYTHON_URL below, given with --python: the archive, or its unpacked folder. Without a kernel the ZIP makes the UEFI alone
(OpenDuet and the loader), on every phone. --install: a ZIP that also puts the UEFI in place of the recovery that flashed
it, in its partition or beside Android in boot (a copy is kept on the phone), and restarts into it.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'boot/opencore'))
from Library import OcDualLib, OcDuetLib, OcDarwinLib, OcRamDiskLib  # noqa: E402

NAME = 'Darwin-OpenCore'
# the phone's Python: static, so that it needs nothing of the recovery's
PYTHON_URL = ('https://github.com/astral-sh/python-build-standalone/releases/download/20261215/'
              'cpython-3.12.16%2B20261215-aarch64-unknown-linux-musl-lto%2Bstatic-full.tar.zst')
PYTHON_SHA256 = 'b716d364a0e3e9fb58ae3cecbf2aec018f501ee2cde40106086ce2df0c5f15f9'
PYTHON_LIB = 'lib/python3.12'
# of its library, what OpenCore never imports
PYTHON_LEFT_OUT = ('test', 'idlelib', 'ensurepip', 'site-packages', 'tkinter', 'turtledemo', 'lib2to3', 'pydoc_data', 'sqlite3',
                   'unittest', 'asyncio', 'multiprocessing', 'distutils', 'venv', 'curses', 'dbm', 'wsgiref', 'xmlrpc',
                   '__pycache__', 'config-3.12-aarch64-linux-musl')
# where else a loader looks for its payload, for phones whose RAM is not free at 0xF0000000 (the UEFI alone)
OTHER_BASES = (0xB0000000, 0xD0000000, 0x90000000, 0x70000000, 0x50000000)
UPDATER = 'boot/opencore/Platform/OpenRecovery/update-binary'
REBOOT = 'boot/opencore/Platform/OpenRecovery/reboot.c'
# what OpenCore and the tools it runs read of the checkout
PARTS = ('boot/opencore', 'tools', 'device', 'arch/arm64/boot', 'arch/arm64/configs', 'drivers/board/board.h', 'LICENSES',
         'kernel/host/llvm/place-kernel.py', 'NOTICE.md')
# of those, what is kept out of a kit (none: the kernel's build configuration is APSL source and is published)
HELD_BACK = ()
LAUNCHERS = {'Darwin.command': '#!/bin/sh\nexec "$(dirname "$0")/boot/opencore/Darwin.command" "$@"\n',
             'Darwin.bat': '@echo off\r\ncall "%~dp0boot\\opencore\\Darwin.bat" %*\r\n'}
READ_ME = """Darwin OpenCore: boot Darwin on a Snapdragon phone from RAM.

1. Install Python 3.12 or newer (https://www.python.org/downloads/) and Google's platform-tools
   (https://developer.android.com/tools/releases/platform-tools).
2. On the phone: unlock the bootloader, turn on Developer options > USB debugging.
3. Plug it in and open Darwin.command (macOS, Linux) or Darwin.bat (Windows). Tap "Allow" on the phone.

Nothing is installed or flashed: the phone is started from RAM, and a restart brings Android back. The one write: the
loader keeps its log in the phone's logdump partition (where crash dumps go), if there is one.
The phone's EFI folder is kept in boot/opencore/out/NAME/EFI; change it and open the launcher again.
More: boot/opencore/README.md
"""


def tracked(parts):
    """The files git has under PARTS (a part that is not there has none)."""
    # (a new file git was not told of would be missing in the kit, and the kit stop at its first import)
    new = subprocess.run(['git', 'ls-files', '-z', '--others', '--exclude-standard', '--', *parts], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode().split('\0')[:-1]
    if new:
        raise SystemExit('git does not know these, and they would not be in the kit (git add -N):\n  ' + '\n  '.join(new))
    done = subprocess.run(['git', 'ls-files', '-z', '--', *parts], cwd=ROOT, capture_output=True, check=True)
    return [name for name in done.stdout.decode().split('\0')
            if name and (ROOT / name).is_file() and not any(name.startswith(h + '/') for h in HELD_BACK)]


def build_loader(work: Path, base: int = 0) -> Path:
    """The loader with the placeholder identity: a kit is passed around, and carries nothing of an iPhone's. BASE: one
    that looks for its payload there."""
    work.mkdir(exist_ok=True)
    identity = work / 'placeholder.h'
    done = subprocess.run([sys.executable, str(ROOT / 'arch/arm64/boot/mkidentity.py'), '--placeholder'],
                          capture_output=True, check=True)
    identity.write_bytes(done.stdout)
    bash = OcDarwinLib.newer_bash() or 'bash'
    done = subprocess.run([bash, str(ROOT / 'arch/arm64/boot/build.sh')], capture_output=True, text=True,
                          env=dict(os.environ, LOADER_OUT=str(work), LOADER_IDENTITY=str(identity),
                                   **({'LOADER_CFLAGS': f'-DPAYLOAD_BASE={base:#x}ULL'} if base else {})))
    if done.returncode or not (work / 'loader.efi').is_file():
        raise SystemExit('opencore-kit: the loader did not build:\n' + (done.stderr or done.stdout)[-1500:])
    return work / 'loader.efi'


def build_reboot(out: Path) -> Path:
    """The program that restarts the phone into its recovery partition, once (its source says why there is one)."""
    clang, lld, _ = OcDuetLib.tools()
    obj = out.with_suffix('.o')
    for command in ([clang, '--target=aarch64-linux-none', '-Os', '-ffreestanding', '-fno-stack-protector', '-fno-pic', '-Wall',
                     '-Wextra', '-Werror', '-c', str(ROOT / REBOOT), '-o', str(obj)],
                    [lld, '-static', '-e', '_start', '-o', str(out), str(obj)]):
        done = subprocess.run(command, capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f'opencore-kit: reboot.c was not built:\n{done.stderr[-1500:]}')
    return out


def unpacked_python(given: Path, work: Path) -> Path:
    """The install/ folder of PYTHON_URL's archive, or of its folder when that is GIVEN."""
    if given.is_file():
        if hashlib.sha256(given.read_bytes()).hexdigest() != PYTHON_SHA256:
            raise SystemExit(f'opencore-kit: {given} is not the Python this was made with (SHA-256): {PYTHON_URL}')
        tar, zstd = work / 'python.tar', shutil.which('zstd')
        if not zstd:
            raise SystemExit('opencore-kit: zstd is needed to unpack it (brew install zstd / sudo apt install zstd)')
        subprocess.run([zstd, '-dqf', str(given), '-o', str(tar)], check=True)
        with tarfile.open(tar) as archive:
            archive.extractall(work, filter='data', members=[
                m for m in archive if m.name.startswith((f'python/install/{PYTHON_LIB}/', 'python/install/bin/python3.12',
                                                         'python/licenses/'))])
        given = work / 'python'
    for folder in (given / 'install', given):
        if (folder / 'bin/python3.12').is_file() and (folder / PYTHON_LIB / 'os.py').is_file():
            return folder
    raise SystemExit(f'opencore-kit: no python3.12 in {given}: {PYTHON_URL}')


def phone_python(given: Path, work: Path) -> dict[str, Path]:
    """The files of the phone's Python, by their names under python/."""
    root = unpacked_python(given, work)
    program = work / 'python3.12'
    strip = OcDarwinLib.first('llvm-strip', '/opt/homebrew/opt/llvm/bin/llvm-strip', '/usr/local/opt/llvm/bin/llvm-strip')
    if strip:                                    # (its debug information is half of it)
        subprocess.run([strip, '-o', str(program), str(root / 'bin/python3.12')], check=True)
    else:
        shutil.copy2(root / 'bin/python3.12', program)
    if program.read_bytes()[:20] != b'\x7fELF\x02\x01\x01' + bytes(9) + b'\x02\x00\xb7\x00':
        raise SystemExit('opencore-kit: that Python is not a static arm64 Linux one')
    found = {'bin/python3.12': program}
    library = root / PYTHON_LIB
    for path in sorted(library.rglob('*.py')):
        parts = path.relative_to(library).parts
        if not set(parts) & set(PYTHON_LEFT_OUT):
            found[f'{PYTHON_LIB}/{"/".join(parts)}'] = path
    for path in sorted((root.parent / 'licenses').glob('*.txt')):
        found[f'licenses/{path.name}'] = path
    return found


def launcher(archive: zipfile.ZipFile, name: str, data: bytes, executable: bool = False, top: str = NAME + '/'):
    info = zipfile.ZipInfo(top + name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3                                  # (Unix, so that the mode is kept)
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    archive.writestr(info, data)


def make(out: Path, kernel: Path | None, say=print, python: Path | None = None, install: bool = False) -> Path:
    """PYTHON: the phone's, for the ZIP a recovery flashes; only that one may be without a kernel (None),
    and only it can INSTALL the UEFI in the recovery's place."""
    if kernel is None and python:
        say('opencore-kit: no kernel (kernel/build.sh, or --kernel FILE): this ZIP makes the UEFI alone')
    elif kernel is None or not kernel.is_file():
        raise SystemExit(f'opencore-kit: no kernel at {kernel}: kernel/build.sh, or --kernel FILE')
    # a kernel and a loader that do not read the board from the boot image would know only the phones built into them
    if kernel and b'opencore-board' not in kernel.read_bytes():
        raise SystemExit(f'opencore-kit: {kernel} does not read the board from the boot image: build it again')
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        loader = build_loader(work)
        duet = OcDuetLib.build(work / 'OpenDuet')
        pick = OcDualLib.build(work / 'OpenPick')
        launchd = OcRamDiskLib.build_launchd(ROOT, work / 'launchd')
        prebuilt = {'loader.efi': loader, 'OpenDuet': Path(duet), 'OpenPick': Path(pick), 'launchd': Path(launchd)}
        if kernel:
            prebuilt['kernel'] = kernel
        for base in OTHER_BASES if python else ():
            prebuilt[f'loaders/{base:x}.efi'] = build_loader(work / f'{base:x}', base)
        if install:
            prebuilt['reboot-recovery'] = build_reboot(work / 'reboot-recovery')
        of_phone = phone_python(python, work) if python else {}
        out.parent.mkdir(parents=True, exist_ok=True)
        partial = out.with_name(out.name + '.partial')
        files = tracked(PARTS)
        with zipfile.ZipFile(partial, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in files:
                mode = (ROOT / name).stat().st_mode
                launcher(archive, name, (ROOT / name).read_bytes(), bool(mode & 0o111))
            for name, path in prebuilt.items():
                launcher(archive, f'prebuilt/{name}', path.read_bytes(), True)
            for name, path in of_phone.items():
                launcher(archive, f'python/{name}', path.read_bytes(), name.startswith('bin/'))
            if python:
                # (unpacked, and as much again for what is made of it)
                needs = sum(info.file_size for info in archive.infolist()) * 2 >> 20
                updater = (ROOT / UPDATER).read_text().replace('@NEEDS_MIB@', str(needs)) \
                    .replace('@INSTALL@', '--install' if install else '')
                where = 'META-INF/com/google/android/'
                launcher(archive, where + 'update-binary', updater.encode(), True, '')
                launcher(archive, where + 'updater-script', b'# Darwin OpenCore: update-binary does it all\n', False, '')
            else:
                for name, text in LAUNCHERS.items():
                    launcher(archive, name, text.encode(), name.endswith('.command'))
                launcher(archive, 'START-HERE.txt', READ_ME.encode())
        shutil.move(partial, out)
    say(f'{out}: {out.stat().st_size >> 20} MiB, {len(files)} files and the built '
        f'{"kernel, " if kernel else ""}loader, OpenDuet, launchd')
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('-o', '--out', type=Path, help=f'default: build/{NAME}.zip, build/{NAME}-TWRP.zip or build/{NAME}-TWRP-install.zip')
    parser.add_argument('--kernel', type=Path, help='the kernel (default: kernel/build.sh\'s, of KERNEL_CONFIG or DEVELOPMENT)')
    parser.add_argument('--twrp', action='store_true', help='the ZIP a custom recovery flashes')
    parser.add_argument('--install', action='store_true', help='--twrp: the ZIP puts the UEFI in the recovery\'s place')
    parser.add_argument('--python', type=Path, help=f'--twrp: the phone\'s Python: {PYTHON_URL.replace("%", "%%")}')
    options = parser.parse_args(argv)
    if options.twrp and (options.python is None or not options.python.exists()):
        raise SystemExit(f'opencore-kit: --twrp needs --python FILE, the archive from {PYTHON_URL}')
    kernel = options.kernel or OcDarwinLib.built_kernel(ROOT)
    if options.twrp and not options.kernel and not kernel.is_file():
        kernel = None
    if options.install and not options.twrp:
        raise SystemExit('opencore-kit: --install goes with --twrp')
    ending = ('-TWRP-install' if options.install else '-TWRP') if options.twrp else ''
    out = options.out or ROOT / 'build' / f'{NAME}{ending}.zip'
    make(out, kernel, python=options.python if options.twrp else None, install=options.install)
    return 0


if __name__ == '__main__':
    sys.exit(main())
