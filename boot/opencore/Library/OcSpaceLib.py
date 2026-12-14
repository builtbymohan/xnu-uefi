"""Room on the phone for HakiOS's system image, without partitioning anything: Android's own Dynamic System Updates
(DSU) keep an image as a file inside userdata, and HakiOS's loader hands that file to the kernel as the partition "dsu"
(arch/arm64/boot/src/ufs_service.c; boot-args ufs=2 root_apfs=ufs_dsu). Nothing of the partition table or of the
phone's data is touched, and removing it gives the room back.

Android would boot an installed DSU as its own system. It is told not to the moment the image is in, and when that
cannot be confirmed the image is removed again."""
from __future__ import annotations

import re
import shlex
from pathlib import Path

from .OcAdbLib import Device, DeviceError
from .OcInstallLib import unlocked

# gsi_tool gives the DSU a data partition of its own, 8 GiB unless told: HakiOS uses none, so the smallest it takes
USERDATA = 1 << 30
# left free besides, for Android to go on working
SPARE = 4 << 30


def free_bytes(device: Device) -> int:
    for line in reversed(device.su('df -k /data').splitlines()):
        parts = line.split()
        if len(parts) >= 4 and parts[3].isdigit():
            return int(parts[3]) * 1024
    raise DeviceError('how much room /data has could not be read (df -k /data)')


def status(device: Device) -> str:
    """gsi_tool's first word: normal (no DSU), installed or running."""
    said = device.su('gsi_tool status').strip().splitlines()
    word = said[0].strip() if said else ''
    if word not in ('normal', 'installed', 'running'):
        raise DeviceError('this Android has no DSU, or gsi_tool did not answer: ' + (said[0] if said else 'no answer'))
    return word


# (the image is looked at as root: the app has no right to the Download folder it lies in)
def is_apfs(device: Device, image: Path) -> bool:
    """An APFS container, as darwin/tools/mkimage26.py makes: its superblock's magic."""
    return device.su(f'dd if={shlex.quote(str(image))} bs=1 skip=32 count=4 2>/dev/null') == 'NXSB'


def size_of(device: Device, image: Path) -> int:
    said = device.su(f'wc -c < {shlex.quote(str(image))}').strip()
    return int(said) if said.isdigit() else 0


def check(device: Device, image: Path) -> int:
    """Everything that has to hold before IMAGE is installed: its size. A DeviceError that says what does not."""
    if not device.has_root():
        raise DeviceError('root is needed')
    if not is_apfs(device, image):
        raise DeviceError(f'{image}: not a HakiOS system image (an APFS container, made from your own IPSW: '
                          'Documentation/darwin26-boot.md)')
    size = size_of(device, image)
    if size == 0 or size % 4096:
        raise DeviceError(f'{image}: not whole 4096-byte blocks: the file is cut short')
    if not unlocked(device):
        raise DeviceError('the bootloader is locked: unlock it first')
    if status(device) != 'normal':
        raise DeviceError('a DSU is installed already. It is left alone: remove it first, if it is not needed')
    usage = device.su('gsi_tool --help 2>&1; gsi_tool 2>&1')
    # (--no-reboot is not in every usage text: a gsi_tool without it stops at the option, before anything is made)
    missing = [flag for flag in ('--gsi-size', '--userdata-size') if flag not in usage]
    if missing:
        raise DeviceError(f'this Android\'s gsi_tool does not take {", ".join(missing)}: nothing was done')
    free = free_bytes(device)
    if free < size + USERDATA + SPARE:
        raise DeviceError(f'{(size + USERDATA + SPARE) >> 20} MiB of room are needed, /data has {free >> 20} MiB')
    return size


def add(device: Device, image: Path, say=print):
    size = check(device, image)
    say(f'  installing {image.name} ({size >> 20} MiB) as a DSU: a file inside userdata')
    out = device.su(f'gsi_tool install --no-reboot --gsi-size {size} --userdata-size {USERDATA} '
                    f'< {shlex.quote(str(image))} 2>&1; echo "exit=$?"', 3600)
    # (before anything else is looked at: Android must not boot it)
    disabled = device.su('gsi_tool disable 2>&1; echo "exit=$?"')
    ended_well = re.compile(r'exit=0\s*$')
    if not (ended_well.search(out) and ended_well.search(disabled) and 'installed' in device.su('gsi_tool status')):
        device.su('gsi_tool wipe 2>&1', 600)
        raise DeviceError('the install did not finish as it should; what it made was removed. gsi_tool said:\n' + out[-800:])
    say('  installed. Android is told not to boot it; HakiOS finds it with ufs=2 root_apfs=ufs_dsu')


def remove(device: Device, say=print):
    if not device.has_root():
        raise DeviceError('root is needed')
    if status(device) == 'running':
        raise DeviceError('the phone is running the DSU now: restart it into its own system first')
    device.su('gsi_tool wipe 2>&1', 600)
    if status(device) != 'normal':
        raise DeviceError('the DSU is still there (gsi_tool status)')
    say('  removed: the room is Android\'s again')
