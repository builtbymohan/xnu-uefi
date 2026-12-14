#!/usr/bin/env python3
"""One command from a checkout to the zip a phone is started with, as LineageOS's `brunch` is.

  tools/brunch.py CODENAME                      the phone's package, the loader, the kernel, the zip
  tools/brunch.py CODENAME --check              say what is there and what is missing; build nothing
  tools/brunch.py CODENAME --prepare            the phone's package only (what `breakfast` does)
  tools/brunch.py CODENAME --kernel FILE        a kernel already built: no kernel build, no Apple SDK needed
  tools/brunch.py CODENAME --release            the same with an XNU RELEASE kernel (faster; Documentation/building.md)
  tools/brunch.py CODENAME [...] -- ARGS        ARGS go to tools/package.py (--arg X=1, --profile bringup, ...)

Two things come from outside the code, and both are looked for before the long build starts:

  the phone's package (board.dts, soc.dtsi)   arch/arm64/boot/dts/CODENAME; else --from SOURCE, else the source
                                              device/*/CODENAME/product.json names ("board_package"), else the
                                              devices branch, else drafted from a dump of the phone itself
  the maker's device trees                    --dtb FILE, firmware/CODENAME/uefi/device-tree.dtb, or a dump

A dump is made once, with the phone connected and rooted: boot/opencore/opencore dump --root
"""
from __future__ import annotations

import argparse
import contextlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 12):
    # (macOS's own python3 is 3.9: a newer one beside it is taken without being asked for)
    for newer in ('python3.14', 'python3.13', 'python3.12', '/opt/homebrew/bin/python3.12', '/usr/local/bin/python3.12'):
        found = shutil.which(newer)
        if found and __name__ == '__main__':
            os.execv(found, [found, *sys.argv])
    sys.exit('brunch.py: Python 3.12 or newer is needed (macOS: brew install python@3.12)')

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'boot/opencore'))

import boards  # noqa: E402
import device  # noqa: E402
import package  # noqa: E402
from Library import OcBoardLib, OcConfigurationLib, OcHakiosLib, OcProfileLib  # noqa: E402

HOMEBREW = ('/opt/homebrew/opt/llvm/bin', '/opt/homebrew/opt/lld/bin', '/opt/homebrew/bin', '/usr/local/opt/llvm/bin')


class BrunchError(Exception):
    pass


def say(text):
    print(f'brunch: {text}', flush=True)


def missing_tools(build_kernel: bool, system: str | None = None, env=None) -> list[str]:
    """What is not installed that the build needs, each with how to get it."""
    env = os.environ if env is None else env
    system = system or platform.system()
    path = env.get('PATH', '')
    mac = system == 'Darwin'
    llvm = 'brew install llvm lld' if mac else 'sudo apt install clang lld llvm'
    wanted = [('git', 'xcode-select --install' if mac else 'sudo apt install git'), ('clang', llvm),
              ('ld.lld', llvm), ('ld64.lld', llvm), ('lld-link', llvm)]
    if build_kernel:
        wanted.append(('gawk', 'brew install gawk' if mac else 'sudo apt install gawk'))
    missing = [f'{tool}  ({how})' for tool, how in wanted if not shutil.which(tool, path=path)]
    if build_kernel and mac:
        found = subprocess.run(['/usr/bin/xcrun', '--sdk', 'iphoneos', '--show-sdk-path'], capture_output=True) \
            if Path('/usr/bin/xcrun').exists() else None
        if found is None or found.returncode:
            missing.append('the iPhoneOS SDK  (install Xcode, then xcode-select -s /Applications/Xcode.app/Contents/Developer)')
    elif build_kernel:
        theos = Path(env.get('THEOS') or Path.home() / 'theos')
        sdk = Path(env.get('DARWIN_SDK') or theos / 'sdks/iPhoneOS16.5.sdk')
        if not (sdk / 'usr/include').is_dir():
            missing.append(f'the iPhoneOS 16.5 SDK at {sdk}  (theos\' sdks, or DARWIN_SDK=DIR; Documentation/building.md)')
    return missing


def have_package(codename: str) -> bool:
    return (boards.DEVICES / codename / 'board.dts').is_file()


def add_package(codename: str, source: str | None) -> str | None:
    """tools/device.py add; None when it is in, else what it said. A package that was not here before and is not
    right is taken out again: one left in arch/arm64/boot/dts/ stops the loader's build for every other phone."""
    was_here = have_package(codename)
    arguments = ['add', codename] + (['--from', source] if source else [])
    try:
        with contextlib.redirect_stdout(sys.stderr):
            status = device.main(arguments)
            if status and not was_here and have_package(codename):
                device.main(['remove', codename])
    except SystemExit as stop:
        return str(stop.code)
    except (OSError, subprocess.CalledProcessError) as error:
        return str(error)
    return None if not status and have_package(codename) else 'tools/device.py did not take it (what it said above)'


def package_from_dump(codename: str, dump: Path, work: Path) -> str | None:
    """A package drafted from the phone's own tree (what `opencore build --add-board` does); None when it is in."""
    profile = OcProfileLib.profile(dump)
    if profile['codename'] != codename:
        return f'the dump in {dump} is of "{profile["codename"]}", not "{codename}"'
    out = work / 'board'
    shutil.rmtree(out, ignore_errors=True)
    args = profile.get('portable_bootargs') or (OcConfigurationLib.DEFAULT_ARGS + profile['known'].get('bootargs', []))
    OcBoardLib.make(profile, ROOT, dump / 'dtb/android.dts', out, list(args))
    return add_package(codename, str(out))


def board_package(codename: str, source: str | None, dump: Path | None, work: Path):
    """The phone's package into arch/arm64/boot/dts/, from the first place that has it."""
    if have_package(codename) and not source:
        say(f'package: arch/arm64/boot/dts/{codename}')
        return
    said = []
    manifest = OcHakiosLib.device_manifest(ROOT, codename)
    named = (manifest.get('board_package') or {}).get('from')
    # (a source that was asked for is the only one tried: another's package would be built unasked)
    tries = [source] if source else ([named] if named else []) + [None]
    for where in tries:
        why = add_package(codename, where)
        if why is None:
            say(f'package: brought in from {where or "the devices branch"}')
            return
        said.append(f'{where or "devices branch"}: {why}')
    if dump and not source:
        why = package_from_dump(codename, dump, work)
        if why is None:
            say(f'package: drafted from the phone\'s own tree ({dump}). No driver is on yet: check it with '
                f'tools/boards.py status {codename} (Documentation/porting.md)')
            return
        said.append(f'{dump}: {why}')
        if (work / 'board/board.dts').is_file():
            said.append(f'the draft is in {work / "board"}: fill in what is missing, then --from that folder')
    raise BrunchError(f'no device package for "{codename}".\n  ' + '\n  '.join(said) + '\n'
                      'Get one of these:\n'
                      f'  - the phone connected, USB debugging and root on:  boot/opencore/opencore dump --root\n'
                      f'    then: tools/brunch.py {codename}\n'
                      f'  - somebody\'s package:  tools/brunch.py {codename} --from DIR_OR_GIT_URL')


def device_trees(codename: str, dtb: Path | None, dump: Path | None) -> Path:
    """The maker's device trees, which the boot image carries for the phone's bootloader to choose from."""
    if dtb:
        if not dtb.is_file():
            raise BrunchError(f'{dtb}: not there')
        return dtb
    candidates = [ROOT / 'firmware' / codename / 'uefi/device-tree.dtb']
    if dump:
        candidates += [dump / 'dtb/stock.dtb', dump / 'dtb/android.dtb']
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise BrunchError(f'no device trees for "{codename}". They are the maker\'s own and are read from the phone:\n'
                      '  boot/opencore/opencore dump --root        (once, with the phone connected)\n'
                      'or give them: --dtb FILE')


def build_kernel(jobs: int | None, release: bool = False) -> Path:
    command = ['bash', str(ROOT / 'kernel/build.sh')] + ([f'-j{jobs}'] if jobs else [])
    env = dict(os.environ, KERNEL_CONFIG='RELEASE') if release else dict(os.environ)
    if subprocess.run(command, env=env).returncode:
        raise BrunchError('the kernel did not build (the messages above; Documentation/building.md)')
    built = OcHakiosLib.built_kernel(ROOT, env)
    if not built.is_file():
        raise BrunchError('kernel/build.sh ended well but there is no kernel where it should be (XNU_SRC)')
    return built


def parse(argv):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if '--' in argv:
        at = argv.index('--')
        argv, extra = argv[:at], argv[at + 1:]
    ap = argparse.ArgumentParser(prog='brunch.py', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('codename', help='the phone\'s codename (redwood); tools/package.py --list-devices')
    ap.add_argument('--check', action='store_true', help='say what is there and what is missing; build nothing')
    ap.add_argument('--prepare', action='store_true', help='the phone\'s package only')
    ap.add_argument('--from', dest='source', metavar='SOURCE', help='the package from this directory or repository')
    ap.add_argument('--dump', type=Path, help='an OpenCore dump of the phone (found in boot/opencore/out otherwise)')
    ap.add_argument('--dtb', type=Path, help='the maker\'s device trees')
    ap.add_argument('--kernel', type=Path, help='a kernel already built, with this phone\'s package there')
    ap.add_argument('--release', action='store_true',
                    help='an XNU RELEASE kernel: faster system calls, no kernel self tests (Documentation/building.md)')
    ap.add_argument('-j', dest='jobs', type=int, help='the kernel build\'s jobs')
    return ap.parse_args(argv), extra


def brunch(argv=None) -> int:
    options, extra = parse(argv)
    codename = OcProfileLib.slug(options.codename)
    if not codename:
        raise BrunchError('which phone?')
    work = ROOT / 'out/obj' / codename
    dump = package.find_dump(codename, options.dump)
    if options.dump and not dump:
        raise BrunchError(f'{options.dump}: not a dump (no props.json)')

    if options.prepare:
        board_package(codename, options.source, dump, work)
        return 0

    missing = missing_tools(build_kernel=options.kernel is None)
    if options.check:
        say('tools: ' + ('all here' if not missing else 'missing\n  ' + '\n  '.join(missing)))
        say(f'package: {"here" if have_package(codename) else "not here yet"}')
        say(f'dump: {dump or "none"}')
        try:
            say(f'device trees: {device_trees(codename, options.dtb, dump)}')
            trees = True
        except BrunchError as error:
            say(str(error))
            trees = False
        return 0 if not missing and have_package(codename) and trees else 1
    if missing:
        raise BrunchError('not installed:\n  ' + '\n  '.join(missing))
    if options.kernel and options.release:
        raise BrunchError('--release says how to build the kernel, and --kernel gives one already built: one of the two')
    if options.kernel and not options.kernel.is_file():
        raise BrunchError(f'{options.kernel}: not there')

    board_package(codename, options.source, dump, work)
    trees = device_trees(codename, options.dtb, dump)
    say('loader (placeholder identity)')
    loader = package.open_loader(work / 'loader')
    kernel = options.kernel or build_kernel(options.jobs, options.release)

    arguments = ['--device', codename, '--kernel', str(kernel), '--loader', str(loader), '--dtb', str(trees)]
    if dump:
        arguments += ['--dump', str(dump)]
    if not OcHakiosLib.device_manifest(ROOT, codename) and codename not in OcProfileLib.DEVICES:
        # (a phone nothing is written down about but its package: the chip's name is in it)
        soc = boards.usable(codename, 'brunch.py')[1].get(codename, {}).get('soc')
        if soc:
            arguments += ['--soc', soc]
    status = package.main(arguments + extra)
    if not status:
        say(f'done: out/target/product/{codename}/ -- unpack the zip on the computer the phone is plugged into and run '
            'start.sh (start.bat on Windows)')
    return status


def main(argv=None) -> int:
    # (Homebrew keeps llvm and lld off PATH; they are looked for there too, after what PATH has)
    here = os.environ.get('PATH', '')
    os.environ['PATH'] = os.pathsep.join([here, *(d for d in HOMEBREW if Path(d).is_dir() and d not in here)])
    try:
        return brunch(argv)
    except (BrunchError, package.PackageError, OcProfileLib.ProfileError) as error:
        print(f'brunch: {error}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
