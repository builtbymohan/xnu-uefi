#!/usr/bin/env python3
"""A release kit of HakiOS OpenCore: one zip for macOS, Windows and Linux with the kernel and the loader built, so that
whoever boots a phone needs Python 3.12 and Google's platform-tools and nothing else: no Mac, no SDK, no compiler.

  tools/opencore-kit.py [-o OUT.zip] [--kernel FILE]

The kit is the parts of this checkout that OpenCore reads (as git has them, so nothing of a phone or of Apple's that
lies untracked beside them), and prebuilt/: the kernel (kernel/build.sh's: DEVELOPMENT, or KERNEL_CONFIG's;
--kernel for another), a loader made now with the placeholder identity, whatever identity this checkout's own loader
carries, OpenDuet and the RAM disk's launchd. A phone the kernel was not built with is described in its EFI folder,
and the kernel takes it from the boot image.

Unzip, plug the phone in, and open HakiOS.command (macOS, Linux) or HakiOS.bat (Windows).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'boot/opencore'))
from Library import OcDualLib, OcDuetLib, OcHakiosLib, OcRamDiskLib  # noqa: E402

NAME = 'HakiOS-OpenCore'
# what OpenCore and the tools it runs read of the checkout
PARTS = ('boot/opencore', 'tools', 'device', 'arch/arm64/boot', 'arch/arm64/configs', 'drivers/board/board.h', 'LICENSES',
         'kernel/host/llvm/place-kernel.py', 'NOTICE.md')
# of those, what is kept out of a kit (none: the kernel's build configuration is APSL source and is published)
HELD_BACK = ()
LAUNCHERS = {'HakiOS.command': '#!/bin/sh\nexec "$(dirname "$0")/boot/opencore/HakiOS.command" "$@"\n',
             'HakiOS.bat': '@echo off\r\ncall "%~dp0boot\\opencore\\HakiOS.bat" %*\r\n'}
READ_ME = """HakiOS OpenCore: boot HakiOS on a Snapdragon phone from RAM.

1. Install Python 3.12 or newer (https://www.python.org/downloads/) and Google's platform-tools
   (https://developer.android.com/tools/releases/platform-tools).
2. On the phone: unlock the bootloader, turn on Developer options > USB debugging.
3. Plug it in and open HakiOS.command (macOS, Linux) or HakiOS.bat (Windows). Tap "Allow" on the phone.

Nothing is installed or flashed: the phone is started from RAM, and a restart brings Android back. The one write: the
loader keeps its log in the phone's logdump partition (where crash dumps go), if there is one.
The phone's EFI folder is kept in boot/opencore/out/NAME/EFI; change it and open the launcher again.
More: boot/opencore/README.md
"""


def tracked(parts):
    """The files git has under PARTS (a part that is not there has none)."""
    done = subprocess.run(['git', 'ls-files', '-z', '--', *parts], cwd=ROOT, capture_output=True, check=True)
    return [name for name in done.stdout.decode().split('\0')
            if name and (ROOT / name).is_file() and not any(name.startswith(h + '/') for h in HELD_BACK)]


def build_loader(work: Path) -> Path:
    """The loader with the placeholder identity: a kit is passed around, and carries nothing of an iPhone's."""
    identity = work / 'placeholder.h'
    done = subprocess.run([sys.executable, str(ROOT / 'arch/arm64/boot/mkidentity.py'), '--placeholder'],
                          capture_output=True, check=True)
    identity.write_bytes(done.stdout)
    bash = OcHakiosLib.newer_bash() or 'bash'
    done = subprocess.run([bash, str(ROOT / 'arch/arm64/boot/build.sh')], capture_output=True, text=True,
                          env=dict(os.environ, LOADER_OUT=str(work), LOADER_IDENTITY=str(identity)))
    if done.returncode or not (work / 'loader.efi').is_file():
        raise SystemExit('opencore-kit: the loader did not build:\n' + (done.stderr or done.stdout)[-1500:])
    return work / 'loader.efi'


def launcher(archive: zipfile.ZipFile, name: str, data: bytes, executable: bool = False):
    info = zipfile.ZipInfo(f'{NAME}/{name}', date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3                                  # (Unix, so that the mode is kept)
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    archive.writestr(info, data)


def make(out: Path, kernel: Path, say=print) -> Path:
    if not kernel.is_file():
        raise SystemExit(f'opencore-kit: no kernel at {kernel}: kernel/build.sh, or --kernel FILE')
    # a kernel and a loader that do not read the board from the boot image would know only the phones built into them
    if b'opencore-board' not in kernel.read_bytes():
        raise SystemExit(f'opencore-kit: {kernel} does not read the board from the boot image: build it again')
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        loader = build_loader(work)
        duet = OcDuetLib.build(work / 'OpenDuet')
        pick = OcDualLib.build(work / 'OpenPick')
        launchd = OcRamDiskLib.build_launchd(ROOT, work / 'launchd')
        prebuilt = {'kernel': kernel, 'loader.efi': loader, 'OpenDuet': Path(duet), 'OpenPick': Path(pick), 'launchd': Path(launchd)}
        out.parent.mkdir(parents=True, exist_ok=True)
        partial = out.with_name(out.name + '.partial')
        files = tracked(PARTS)
        with zipfile.ZipFile(partial, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in files:
                mode = (ROOT / name).stat().st_mode
                launcher(archive, name, (ROOT / name).read_bytes(), bool(mode & 0o111))
            for name, path in prebuilt.items():
                launcher(archive, f'prebuilt/{name}', path.read_bytes(), True)
            for name, text in LAUNCHERS.items():
                launcher(archive, name, text.encode(), name.endswith('.command'))
            launcher(archive, 'START-HERE.txt', READ_ME.encode())
        shutil.move(partial, out)
    say(f'{out}: {out.stat().st_size >> 20} MiB, {len(files)} files and the built kernel, loader, OpenDuet, launchd')
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('-o', '--out', type=Path, default=ROOT / 'build' / f'{NAME}.zip')
    parser.add_argument('--kernel', type=Path, help='the kernel (default: kernel/build.sh\'s, of KERNEL_CONFIG or DEVELOPMENT)')
    options = parser.parse_args(argv)
    make(options.out, options.kernel or OcHakiosLib.built_kernel(ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
