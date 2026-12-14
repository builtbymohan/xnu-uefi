#!/usr/bin/env python3
"""Package HakiOS for a phone into out/target/product/<codename>/: a zip somebody can unpack and start.

  tools/package.py [--device redwood] [--mode open|full] [--profile arcturus|smp|bringup|save]
  tools/package.py --list-devices

open (the default): the zip to pass around. The loader, the kernel, OpenDuet and OpenCore's own launchd in one
boot.img, with start.sh, start.bat and INSTALL.md. The EFI folder is made anew each time, in obj/, so nothing
left by an earlier build gets in; a loader built with an identity from an IPSW is not used (one is built here
with the placeholder identity); and boot.img is read back before it is zipped: anything of Apple's in it, or a
system image other than the launchd built here, and there is no zip. The boot image does carry the device trees
of the phone's maker (fastboot boot needs them): manifest.json says where they came from.

full: your own build, with the Darwin images beside the repository ($IOS, ../ios27) and whatever the loader was
built with. The zip is named PRIVATE: it holds Apple's files and is not to be passed around.

In out/target/product/<codename>/:
  boot.img                 what `fastboot boot` takes
  start.sh, start.bat      check the file and the phone, then boot from RAM (device/common/installer)
  INSTALL*.md              the same for a person, in English, Russian and Chinese
  manifest.json, build_info.txt, SHA256SUMS
  hakios-*.zip             all of it, with a .sha256sum beside it
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPENCORE_DIR = ROOT / 'boot/opencore'
sys.path.insert(0, str(OPENCORE_DIR))
sys.path.insert(0, str(ROOT / 'tools'))

import image  # noqa: E402  (what may be published, judged by the bytes)
from Library import OcConfigurationLib as C  # noqa: E402
from Library import OcHakiosLib, OcProfileLib  # noqa: E402
from Platform.OpenCore import OpenCoreBoot, OpenCoreBuild, OpenCoreSetup  # noqa: E402

VERSION = '27.2'
INSTALLER = ROOT / 'device/common/installer'
INSTALL_DOCS = ('INSTALL.md', 'INSTALL.ru.md', 'INSTALL.zh.md')


class PackageError(Exception):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def git_rev(path: Path) -> str:
    try:
        out = subprocess.run(['git', '-C', str(path), 'rev-parse', '--short', 'HEAD'],
                             capture_output=True, text=True)
        return out.stdout.strip() if out.returncode == 0 else 'unknown'
    except OSError:
        return 'unknown'


def discover_devices() -> list[dict]:
    found: dict[str, dict] = {}
    for p in sorted((ROOT / 'device').glob('*/*/product.json')):
        try:
            data = json.loads(p.read_text())
        except ValueError:
            continue
        code = data.get('codename') or p.parent.name
        found[code] = {
            'codename': code,
            'vendor': data.get('vendor') or p.parent.parent.name,
            'product': data.get('product') or f'hakios_{code}',
            'title': data.get('title') or code,
            'soc': data.get('soc') or 'qcom',
            'default_defconfig': data.get('default_defconfig') or 'qcom_generic',
            'source': str(p.relative_to(ROOT)),
        }
    for code, entry in OcProfileLib.DEVICES.items():
        if code.startswith('_') or code in found:
            continue
        found[code] = {
            'codename': code,
            'vendor': entry.get('vendor', 'qcom'),
            'product': f'hakios_{code}',
            'title': entry.get('title', code),
            'soc': entry.get('soc', 'qcom'),
            'default_defconfig': 'qcom_generic',
            'source': 'boot/opencore/Include/Devices.json',
        }
    return [found[k] for k in sorted(found)]


def find_dump(codename: str, explicit: Path | None) -> Path | None:
    if explicit:
        return explicit if (explicit / 'props.json').is_file() else None
    for candidate in sorted((OPENCORE_DIR / 'out').glob(f'{codename}*/dump')):
        if (candidate / 'props.json').is_file():
            return candidate
    return None


def copy_artifact(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink() or dst.exists():
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)
    return dst


def knows(path: Path, codename: str) -> bool:
    """Whether a built loader or kernel has the board in its table (each is built with the packages there then)."""
    return b'\0' + codename.encode() + b'\0' in path.read_bytes()


def open_loader(out: Path) -> Path:
    """A loader with the placeholder identity, built into OUT: the developer's own loader.efi, and the identity.h
    it was made with, are left as they are."""
    out.mkdir(parents=True, exist_ok=True)
    header = out / 'identity-placeholder.h'
    done = subprocess.run([sys.executable, str(ROOT / 'arch/arm64/boot/mkidentity.py'), '--placeholder'],
                          capture_output=True, text=True)
    if done.returncode:
        raise PackageError(f'mkidentity.py --placeholder failed:\n{done.stderr[-1500:]}')
    header.write_text(done.stdout)
    # (gen_headers.py and mkidentity.py want this Python, not whatever "python3" is first)
    shim = out / 'bin'
    shim.mkdir(exist_ok=True)
    link = shim / 'python3'
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(sys.executable)
    env = dict(os.environ, PATH=f'{shim}{os.pathsep}{os.environ.get("PATH", "")}', IDENTITY=os.devnull,
               LOADER_IDENTITY=str(header), LOADER_OUT=str(out))
    done = subprocess.run(['bash', str(ROOT / 'arch/arm64/boot/build.sh')], env=env, capture_output=True, text=True)
    if done.returncode:
        raise PackageError(f'the loader did not build (clang and lld-link):\n{(done.stderr or done.stdout)[-1500:]}')
    return out / 'loader.efi'


def render(name: str, values: dict[str, str]) -> str:
    text = (INSTALLER / name).read_text()
    for key, value in values.items():
        text = text.replace(f'@{key}@', value)
    return text


def write_installer(out: Path, title: str, products: str, boot_img: Path) -> list[Path]:
    """start.sh, start.bat and INSTALL*.md beside boot.img, told which phone and which file."""
    # (the values go into shell and batch scripts: nothing in them may end a string or start a command)
    for what, value in (('title', title), ('fastboot product', products)):
        if any(c in value for c in '"\'`$\\%!^&|<>\n\r'):
            raise PackageError(f'the {what} {value!r} has a character the start scripts cannot take')
    values = {'TITLE': title, 'PRODUCT': products, 'SHA256': sha256_file(boot_img)}
    made = []
    script = out / 'start.sh'
    script.write_text(render('start.sh', values))
    script.chmod(0o755)
    made.append(script)
    batch = out / 'start.bat'
    batch.write_bytes(render('start.bat', values).replace('\n', '\r\n').encode())
    made.append(batch)
    for name in INSTALL_DOCS:
        (out / name).write_text(render(name, values))
        made.append(out / name)
    return made


def write_zip(zip_path: Path, members: list[tuple[str, Path]]) -> list[str]:
    """ZIP_PATH of [(name in the zip, file)] with SHA256SUMS of exactly those names, so `shasum -c` in the unpacked
    folder checks every file; the lines of it."""
    lines = [f'{sha256_file(path)}  {name}' for name, path in members]
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name, path in members:
            zf.write(path, name)
        zf.writestr('SHA256SUMS', '\n'.join(lines) + '\n')
    Path(f'{zip_path}.sha256sum').write_text(f'{sha256_file(zip_path)}  {zip_path.name}\n')
    return lines


def main(argv=None) -> int:
    try:
        return package(argv)
    except (PackageError, OpenCoreBuild.BuildError, OpenCoreBoot.Stop, OcProfileLib.ProfileError) as error:
        print(f'package.py: {error}', file=sys.stderr)
        return 1


def package(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--device', '-d', default='redwood', help='Device codename (default: redwood)')
    ap.add_argument('--soc', help='Qualcomm SoC override when packaging an unported device (e.g. sm8550)')
    ap.add_argument('--dump', type=Path, help='Optional OpenCore ADB dump directory')
    ap.add_argument('--defconfig', help='Kernel boot-arg defconfig under arch/arm64/configs/')
    ap.add_argument('--profile', choices=tuple(OpenCoreSetup.PRESET_ARGS),
                    help='Optional OpenCore preset (bringup, smp, arcturus, save) applied to generated EFI')
    ap.add_argument('--variant', default='userdebug', choices=('user', 'userdebug', 'eng'))
    ap.add_argument('--mode', default='open', choices=('open', 'full'),
                    help='open = the zip to pass around (default); full = your own, with the Darwin images, not for sharing')
    ap.add_argument('--kernel', type=Path, help='Override XNU kernel binary path')
    ap.add_argument('--loader', type=Path, help='Override loader.efi path')
    ap.add_argument('--dtb', type=Path, help='Override stock device-tree.dtb path')
    ap.add_argument('--arg', action='append', default=[], help='Extra boot argument (repeatable)')
    ap.add_argument('--out', type=Path, help='Override output product directory')
    ap.add_argument('--no-zip', action='store_true', help='Skip creating the product .zip archive')
    ap.add_argument('--list-devices', action='store_true', help='List available device targets')
    args = ap.parse_args(argv)

    if args.list_devices:
        for item in discover_devices():
            print(f"{item['product']:18} {item['codename']:10} {item['soc']:8} {item['title']} ({item['source']})")
        return 0

    codename = OcProfileLib.slug(args.device)
    product_dir = (args.out or ROOT / 'out/target/product' / codename).resolve()
    product_dir.mkdir(parents=True, exist_ok=True)

    dev_manifest = OcHakiosLib.device_manifest(ROOT, codename)
    defconfig = args.defconfig or dev_manifest.get('default_defconfig') or 'qcom_generic'
    dump = find_dump(codename, args.dump)
    profile = OcProfileLib.profile(dump) if dump else OcProfileLib.profile_from_product(
        codename, ROOT, soc_override=args.soc
    )

    print(f'package.py: target {codename} ({profile.get("soc") or "qcom"}, variant={args.variant}, defconfig={defconfig})')
    print(f'package.py: output {product_dir}')

    # an earlier run's image and zip are not left to be taken for this one's
    for stale in [product_dir / 'boot.img', *product_dir.glob('hakios-*.zip'), *product_dir.glob('hakios-*.sha256sum')]:
        stale.unlink(missing_ok=True)

    full = args.mode == 'full'
    found_parts = OcHakiosLib.parts(ROOT, codename)
    kernel = args.kernel or found_parts.get('kernel')
    loader = args.loader or found_parts.get('loader')
    dtb = args.dtb or found_parts.get('device-tree.dtb')
    if not kernel or not Path(kernel).is_file():
        raise PackageError('no kernel: kernel/build.sh (or make kernel), or --kernel FILE')
    kernel = Path(kernel)
    if not full:
        if args.loader:
            if image.loader_identity(Path(args.loader).read_bytes()) != 'placeholder':
                raise PackageError(f'{args.loader}: {image.LOADER_REFUSED}')
        elif not loader or image.loader_identity(Path(loader).read_bytes()) != 'placeholder' \
                or not knows(Path(loader), codename):
            print('package.py: building a loader with the placeholder identity (obj/loader)')
            loader = open_loader(product_dir / 'obj/loader')
    if not loader or not Path(loader).is_file():
        raise PackageError('no loader: arch/arm64/boot/build.sh (or make loader), or --loader FILE')
    loader = Path(loader)
    for what, path, how in (('kernel', kernel, 'kernel/build.sh'), ('loader', loader, 'arch/arm64/boot/build.sh')):
        if not knows(path, codename):
            raise PackageError(f'the {what} {path} does not know "{codename}": it was built without the phone\'s '
                               f'package. tools/brunch.py {codename} does it in order, or tools/device.py add '
                               f'{codename}, then {how}')

    ios_dir = Path(os.environ['IOS']) if os.environ.get('IOS') else ROOT.parent / 'ios27'
    resident = root_image = identity = None
    if full:
        if (ios_dir / 'flashboot.apfs').is_file():
            resident = ios_dir / 'flashboot.apfs'
        if (ios_dir / 'root26-darwin.apfs').is_file():
            root_image = ios_dir / 'root26-darwin.apfs'
        for candidate in (ROOT / 'firmware' / codename / 'identity.bin', ios_dir / 'DeviceTree.bin'):
            if candidate.is_file():
                identity = candidate
                break
        efi_out = product_dir
    else:
        efi_out = product_dir / 'obj/open'
        shutil.rmtree(efi_out, ignore_errors=True)

    efi = OpenCoreBuild.build(
        dump=dump,
        out=efi_out,
        hakios=ROOT,
        kernel=kernel,
        loader=loader,
        dtb=dtb,
        root_image=root_image,
        identity=identity,
        resident=resident,
        defconfig=defconfig,
        profile_data=profile if dump is None else None,
        say=print,
    )
    if args.profile:
        OpenCoreSetup.configure_efi(efi, profile=args.profile, hakios=ROOT)

    errors, warnings = C.validate(efi)
    for w in warnings:
        print(f'  warning: {w}')
    if errors:
        for e in errors:
            print(f'  error:   {e}')
        raise PackageError('no boot.img: the EFI folder is missing what the errors above name. The device trees come '
                           'from the phone (boot/opencore/opencore dump --root) or --dtb FILE')

    cfg = C.load(efi)
    # --arg adds to the board's arguments, the later of one name winning (pack() does the same with them)
    boot_args = C.arguments(C.boot_args(cfg) + args.arg, cfg['Misc']['Security']['AllowFlashWrite'])
    boot_img = product_dir / 'boot.img'
    OpenCoreBoot.pack(efi, boot_img, args.arg or None)
    print(f'  packed boot.img ({boot_img.stat().st_size} bytes)')

    ramdisk = C.ramdisk_of(efi, cfg)
    if not full:
        # OpenCore's launchd, made just now in the fresh folder from this repository's sources, is the one RAM disk
        # an open image may carry
        own = {image.sha256(ramdisk.read_bytes())} if ramdisk == efi / cfg['Kernel']['RamDisk'] else set()
        refused = image.file_refusal('boot.img', boot_img.read_bytes(), own)
        if refused:
            boot_img.unlink()
            raise PackageError(refused)

    products = cfg['Booter']['Fastboot']['Product']
    title = profile.get('marketname') or profile.get('model') or codename
    installer = write_installer(product_dir, title, products, boot_img)

    today = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d')
    build_info = (
        f'PRODUCT={dev_manifest.get("product") or f"hakios_{codename}"}\n'
        f'DEVICE={codename}\n'
        f'SOC={profile.get("soc") or "qcom"}\n'
        f'VARIANT={args.variant}\n'
        f'MODE={args.mode}\n'
        f'DEFCONFIG={defconfig}\n'
        f'BOOT_ARGS={" ".join(boot_args)}\n'
        f'GIT_COMMIT={git_rev(ROOT)}\n'
        f'BUILD_DATE={today}\n'
    )
    info_file = product_dir / 'build_info.txt'
    info_file.write_text(build_info)

    members = [('boot.img', boot_img)] + [(p.name, p) for p in installer] + [('META/build_info.txt', info_file)]
    if full:
        extra = [(cfg['Booter']['Loader']['Path'], 'IMAGES/loader.efi'), (cfg['Kernel']['Path'], 'IMAGES/kernel'),
                 (cfg['Kernel']['RamDisk'], 'IMAGES/ramdisk.img')]
        members += [(name, efi / source) for source, name in extra if (efi / source).is_file()]
        members += [(f'IMAGES/{p.name}', p) for p in (resident, root_image) if p]
        helper = ROOT / 'graphics/arcturus/helper/target/release/arcturus-helper'
        if helper.is_file():
            members.append(('system/bin/arcturus-helper', helper))
        bundle = ios_dir / 'root26-darwin-tree/lib/ArcturusEngine.bundle'
        if bundle.is_dir():
            members += [(f'system/lib/ArcturusEngine.bundle/{p.relative_to(bundle).as_posix()}', p)
                        for p in sorted(bundle.rglob('*')) if p.is_file()]
        members += [(f'EFI/{p.relative_to(efi).as_posix()}', p) for p in sorted(efi.rglob('*')) if p.is_file()]

    manifest = {
        'name': 'hakios',
        'version': VERSION,
        'date': today,
        'codename': codename,
        'title': title,
        'fastboot_product': products,
        'soc': profile.get('soc'),
        'soc_family': profile.get('soc_family'),
        'variant': args.variant,
        'mode': args.mode,
        'shareable': not full,
        'device_trees_from': cfg['UEFI']['DeviceTreeFrom'],
        'defconfig': defconfig,
        'git_commit': git_rev(ROOT),
        'boot_args': boot_args,
        'efi_warnings': warnings,
        'artifacts': {name: {'bytes': path.stat().st_size, 'sha256': sha256_file(path)} for name, path in members},
    }
    manifest_file = product_dir / 'manifest.json'
    manifest_file.write_text(json.dumps(manifest, indent=2) + '\n')
    members.append(('META/manifest.json', manifest_file))

    sums = [f'{sha256_file(path)}  {name}' for name, path in members]
    if not args.no_zip:
        kind = f'{codename}-PRIVATE' if full else codename
        zip_path = product_dir / f'hakios-{VERSION}-{today}-UNOFFICIAL-{kind}.zip'
        sums = write_zip(zip_path, members)
        print(f'  package: {zip_path} ({zip_path.stat().st_size} bytes)')
    (product_dir / 'SHA256SUMS').write_text('\n'.join(sums) + '\n')

    if full:
        print('  PRIVATE: this package holds files made from an IPSW. Do not pass it around.')
    else:
        print(f'  the boot image carries the phone maker\'s device trees ({cfg["UEFI"]["DeviceTreeFrom"] or "none"}): '
              'whether you may share them is yours to decide')
        if str(Path.home()).encode() + b'/' in kernel.read_bytes():
            print(f'  note: the kernel names this machine\'s folders and user ({Path.home().name}), as Apple\'s build '
                  'writes them: build it as another user, or elsewhere, if that is not to be published')
    return 0


if __name__ == '__main__':
    sys.exit(main())
