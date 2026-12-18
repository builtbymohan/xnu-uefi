#!/usr/bin/env python3
"""OpenDuet's Swift (boot/opencore/Platform/OpenDuet/Swift) made into Board.S, the assembly the build takes, so that building
OpenDuet needs no Swift. Run it after a change there; Utilities/tests says when that was forgotten.

  tools/mk-duetboard.py                Board.S made again
  tools/mk-duetboard.py --check        whether it was made from the sources as they are
  tools/mk-duetboard.py --native OUT   the same Board.swift against Swift's own standard library, a program for this computer:
                                       OUT TREE prints what it finds in a device tree

Any swiftc of version 6 will do, the one of Apple's command line tools too (xcode-select --install): what it lacks for a
machine without an operating system, a standard library, is Core.swift.
"""
import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DUET = Path(__file__).resolve().parents[1] / 'boot/opencore/Platform/OpenDuet'
SOURCES = [DUET / 'Swift/Core.swift', DUET / 'Swift/Board.swift']
OUT = DUET / 'Board.S'
# (aligned accesses: it runs with the MMU off. No floating point registers: OpenDuet's C has none either)
FLAGS = ['-target', 'aarch64-none-none-elf', '-enable-experimental-feature', 'Embedded', '-parse-stdlib', '-module-name',
         'Swift', '-parse-as-library', '-wmo', '-Osize', '-Xcc', '-mstrict-align', '-Xcc', '-mgeneral-regs-only']
MAIN = '''
import Foundation
@main struct Print {
  static func main() {
    let tree = [UInt8](FileManager.default.contents(atPath: CommandLine.arguments[1])!)
    let found = UnsafeMutablePointer<UInt64>.allocate(capacity: Found.count)
    let memory = UnsafeMutablePointer<UInt64>.allocate(capacity: Level.depth * Level.columns)
    tree.withUnsafeBufferPointer { duetBoard($0.baseAddress!, $0.count, found, memory) }
    print((0..<Found.count).map { String(found[$0], radix: 16) }.joined(separator: " "))
  }
}
'''


def digest() -> str:
    return hashlib.sha256(b''.join(path.read_bytes() for path in SOURCES)).hexdigest()


def compiler() -> str:
    found = shutil.which('swiftc')
    if not found:
        raise SystemExit('mk-duetboard: no swiftc (xcode-select --install, or swift.org)')
    return found


def make() -> str:
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / 'board.s'
        done = subprocess.run([compiler(), *FLAGS, '-emit-assembly', *map(str, SOURCES), '-o', str(out)], capture_output=True,
                              text=True)
        if done.returncode:
            raise SystemExit(f'mk-duetboard: it did not compile:\n{done.stderr[-3000:]}')
        text = out.read_text()
    version = subprocess.run([compiler(), '--version'], capture_output=True, text=True).stdout
    version = re.search(r'Swift version ([\d.]+)', version)
    # (only the code and its strings: not the compiler's notes for a linker of Swift's)
    text = re.sub(r'\t\.type\t\.L_swift1_autolink_entries.*', '', text, flags=re.S)
    text = re.sub(r'^\t\.(file|ident|addrsig.*|protected)\b.*\n', '', text, flags=re.M)
    # (a module's own functions are global to LLVM: local here, but for the one that is called)
    text = re.sub(r'^\t\.(globl|hidden)\t(?!duet_board$).*\n', '', text, flags=re.M)
    if text.count('\t.globl\tduet_board\n') != 1:
        raise SystemExit('mk-duetboard: there is no duet_board in it')
    calls = set(re.findall(r'\tbl?\t\(?([$\w.]+)\)?', text)) - set(re.findall(r'^"?([$\w.]+)"?:', text, flags=re.M))
    if calls - {'memset', 'memcpy', 'memmove'}:
        raise SystemExit(f'mk-duetboard: it needs what OpenDuet has not got: {", ".join(sorted(calls))}')
    if re.search(r'^\t\S+\t.*\b[qdsv]\d+\b', text, flags=re.M):
        raise SystemExit('mk-duetboard: it uses floating point registers')
    return (f'/*\n * Swift/Board.swift as Swift {version[1] if version else "?"} compiled it. Made by tools/mk-duetboard.py, not by '
            f'hand.\n * sources {digest()}\n */\n{text.rstrip()}\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--native', type=Path, metavar='OUT')
    a = parser.parse_args()
    if a.check:
        if not OUT.is_file() or digest() not in OUT.read_text():
            raise SystemExit('mk-duetboard: Board.S is not of these sources: run tools/mk-duetboard.py')
        print('Board.S is of these sources')
    elif a.native:
        with tempfile.TemporaryDirectory() as work:
            main_file = Path(work) / 'Print.swift'
            main_file.write_text(MAIN)
            sys.exit(subprocess.run([compiler(), '-parse-as-library', '-O', str(SOURCES[1]), str(main_file), '-o',
                                     str(a.native)]).returncode)
    else:
        OUT.write_text(make())
        print(f'{OUT}: {len(OUT.read_text().splitlines())} lines')


if __name__ == '__main__':
    main()
