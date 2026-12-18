"""The Darwin kernel checkout OpenCore takes its parts from: the built loader and kernel, a known port's UEFI, the
board tool, the RAM disk's tools. Nothing is ever written into it."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

PLACES = ('hakios-gpu', 'hackios-xnu-kernel', 'hakios-xnu-kernel', 'xnu-kernel-sm7325', 'xnu-kernel-qcom', 'darwin')    # beside OpenCore's folder, or
                                                                                 # in the home folder
BESIDE = Path(__file__).resolve().parents[2]
# the checkout this kit is part of (boot/opencore/Library/this file), when it is
EMBEDDED_ROOT = Path(__file__).resolve().parents[3] if len(Path(__file__).resolve().parents) > 3 else None


def find(given: Path | None) -> Path | None:
    """A Darwin kernel checkout: the one given (and only it), else the enclosing checkout or one in the usual places."""
    if given:
        candidates = [given]
    else:
        candidates = ([EMBEDDED_ROOT] if EMBEDDED_ROOT else []) + [
            where / name for where in (BESIDE, Path.home()) for name in PLACES
        ]
    found = [c for c in candidates if (c / 'arch/arm64/boot').is_dir()]
    if not given and EMBEDDED_ROOT and EMBEDDED_ROOT in found:
        return EMBEDDED_ROOT.resolve()
    # (one with its loader built first, the most recently built of them: a fresh clone beside a working one is not the
    # one to take, nor an old checkout beside the one being worked on)
    def built(c: Path) -> float:
        loader = c / 'arch/arm64/boot/loader.efi'
        return loader.stat().st_mtime if loader.is_file() else 0.0
    found.sort(key=lambda c: (built(c) == 0.0, -built(c)))
    return found[0].resolve() if found else None


def device_manifest(darwin: Path | None, name: str) -> dict:
    """Load device/<vendor>/<name>/product.json (or device/<name>/product.json) when present."""
    if darwin is None or not name:
        return {}
    candidates = [darwin / 'device' / name / 'product.json']
    device_root = darwin / 'device'
    if device_root.is_dir():
        candidates.extend(sorted(device_root.glob(f'*/{name}/product.json')))
    for path in candidates:
        if path.is_file():
            try:
                data = json.loads(path.read_text())
                if isinstance(data, dict):
                    return data
            except ValueError:
                pass
    return {}


def built_kernel(darwin: Path, env=None) -> Path:
    """Where kernel/build.sh leaves the kernel: the tree XNU_SRC names, and KERNEL_CONFIG's name for it."""
    env = os.environ if env is None else env
    xnu_src = Path(env['XNU_SRC']) if env.get('XNU_SRC') else darwin.parent / 'xnu-12377-darwin'
    return xnu_src / f"BUILD/obj/mach.{(env.get('KERNEL_CONFIG') or 'DEVELOPMENT').lower()}.bcm2837"


def parts(darwin: Path | None, name: str) -> dict[str, Path]:
    """What the checkout has for the phone NAME: built loader, kernel, device-tree, and Arcturus runtime helpers."""
    if darwin is None:
        return {}
    xnu = Path(os.environ['BENCH_KERNEL']) if os.environ.get('BENCH_KERNEL') else built_kernel(darwin)
    loader = Path(os.environ['BENCH_LOADER']) if os.environ.get('BENCH_LOADER') else (
        darwin / 'arch/arm64/boot/loader.efi'
    )
    ios_dir = Path(os.environ['IOS']) if os.environ.get('IOS') else darwin.parent / 'ios27'
    # (a release kit has no build: its kernel and loader are in prebuilt/, tools/opencore-kit.py)
    if not xnu.is_file() and not os.environ.get('BENCH_KERNEL'):
        xnu = darwin / 'prebuilt/kernel'
    if not loader.is_file() and not os.environ.get('BENCH_LOADER'):
        loader = darwin / 'prebuilt/loader.efi'
    found = {
        'loader': loader,
        'kernel': xnu,
        'device-tree.dtb': darwin / 'firmware' / name / 'uefi' / 'device-tree.dtb',
        'arcturus-helper': darwin / 'graphics/arcturus/helper/target/release/arcturus-helper',
        'arcturus-bundle': ios_dir / 'root26-darwin-tree/lib/ArcturusEngine.bundle/ArcturusEngine',
    }
    return {k: v for k, v in found.items() if v.is_file()}


def first(*candidates: str) -> str | None:
    for candidate in candidates:
        found = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if found:
            return found
    return None


def python312() -> str | None:
    """Darwin's tools need Python 3.12 or newer (OpenCore itself runs on 3.9)."""
    for name in ('python3.14', 'python3.13', 'python3.12', '/opt/homebrew/bin/python3.12', 'python3'):
        found = first(name)
        if found and subprocess.run([found, '-c', 'import sys; sys.exit(sys.version_info < (3, 12))']).returncode == 0:
            return found
    return None


def newer_bash() -> str | None:
    """A bash of version 4 or newer (macOS's own is 3.2, with which Darwin's QEMU script fails), or None."""
    for candidate in ('/opt/homebrew/bin/bash', '/usr/local/bin/bash', shutil.which('bash')):
        if candidate and Path(candidate).is_file():
            try:
                done = subprocess.run([candidate, '-c', 'echo ${BASH_VERSINFO[0]}'], capture_output=True, text=True,
                                      timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if done.stdout.strip().isdigit() and int(done.stdout.strip()) >= 4:
                return candidate
    return None
