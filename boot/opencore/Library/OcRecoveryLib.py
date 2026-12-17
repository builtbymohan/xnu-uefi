"""OpenCore started from a custom recovery (TWRP, OrangeFox) by Platform/OpenRecovery/update-binary: the phone is this
machine, as in OcLocalLib, and every shell is root's already. Android does not run: what its properties would say is
read from its own build.prop files. Read-only on the phone, but for the folder the result is put in."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from .OcDumpLib import PRIVATE_WORDS
from .OcLocalLib import LocalDevice

FOLDER = 'Darwin-OpenCore'
IN_RAM = Path('/tmp') / FOLDER              # the result's place when there is no storage
# what a recovery's own properties say of itself and Android's say of the phone
OF_ANDROID = re.compile(r'ro\.(product|build|board|soc|vendor\.(product|build|mediatek\.platform|qti\.soc_name))[._]'
                        r'|ro\.(product|soc|board|build)\b')
BUILD_PROPS = ('system/build.prop', 'system/system/build.prop', 'system/product/etc/build.prop', 'product/etc/build.prop',
               'odm/etc/build.prop', 'vendor/odm/etc/build.prop', 'vendor/build.prop')      # (the later ones win)
# where the result may go, the first that keeps it past a restart
STORAGE = ('/sdcard', '/data/media/0', '/external_sd', '/sdcard1', '/usb-otg', '/usb_otg', '/usbotg')


def build_prop(text: str) -> dict[str, str]:
    found = {}
    for line in text.splitlines():
        key, equals, value = line.strip().partition('=')
        if equals and not key.startswith('#'):
            found[key.strip()] = value.strip()
    return found


class RecoveryDevice(LocalDevice):
    """The phone in its recovery. ANDROID: the folders Android's partitions may be mounted in, the likeliest last."""

    def __init__(self, sh: str | None = None, android: tuple[str, ...] = ('/', '/system_root', '/android_root')):
        super().__init__(sh or shutil.which('sh') or '/sbin/sh')
        mounted = os.environ.get('OPENCORE_ANDROID')               # (update-binary's own read-only mounts)
        self.android = android + ((mounted,) if mounted else ())

    def props(self) -> dict[str, str]:
        props = super().props()
        for root in self.android:
            for name in BUILD_PROPS:
                said = build_prop(self.su(f'cat {root.rstrip("/")}/{name} 2>/dev/null'))
                props.update({k: v for k, v in said.items() if v and OF_ANDROID.match(k)})
        # (a recovery older than the phone's bootloader may not turn the kernel's arguments into properties)
        for key, value in re.findall(r'androidboot\.([\w.]+)\s*=\s*"?([^\s"]+)',
                                     self.su('cat /proc/cmdline /proc/bootconfig 2>/dev/null')):
            if not f'androidboot.{key}='.startswith(PRIVATE_WORDS):
                props.setdefault(f'ro.boot.{key}', value)
        if props.get('ro.boot.slot') and not props.get('ro.boot.slot_suffix'):
            props['ro.boot.slot_suffix'] = '_' + props['ro.boot.slot'].lstrip('_')
        return props


def kept(folder: Path) -> bool:
    """Whether FOLDER is on storage: in a recovery /sdcard is there without it too, empty, in RAM."""
    try:
        here = folder.stat().st_dev
    except OSError:
        return False
    in_ram = set()
    for path in ('/', '/tmp'):
        try:
            in_ram.add(os.stat(path).st_dev)
        except OSError:
            pass
    return here not in in_ram


def storage(flashed: Path | None, places: tuple[str, ...] = STORAGE, is_kept=kept) -> Path | None:
    """The folder for the result: beside the ZIP that was FLASHED where that is storage, else the first of PLACES that
    takes a file. None: only RAM is there (encrypted, or sent with adb sideload and nothing mounted)."""
    for place in ([flashed.parent] if flashed else []) + [Path(p) for p in places]:
        folder = place / FOLDER
        if not is_kept(place):
            continue
        try:
            folder.mkdir(exist_ok=True)
            probe = folder / '.probe'
            probe.write_bytes(b'opencore')
            probe.unlink()
        except OSError:                          # (read only, or encrypted: names can be listed, none can be made)
            continue
        return folder
    return None


def hand_over(folder: Path):
    """FOLDER and what is in it given the owner and the SELinux label of the folder it lies in: files root's recovery
    made are otherwise not Android's to open."""
    above = folder.parent
    try:
        owner = above.stat()
    except OSError:
        return
    try:
        label = os.getxattr(above, 'security.selinux')
    except (OSError, AttributeError):            # (FAT has none; nor has the system the tests run on)
        label = None
    for path in (folder, *folder.rglob('*')):
        try:
            os.chown(path, owner.st_uid, owner.st_gid)
            path.chmod(0o775 if path.is_dir() else 0o664)
            if label:
                os.setxattr(path, 'security.selinux', label)
        except OSError:
            return                               # (a card's file system keeps neither)
