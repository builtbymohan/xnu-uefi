"""OpenCore running on the phone itself (the Darwin app, or a root shell): the phone is this machine, read with su
where adb would be asked. Read-only, as over adb."""
from __future__ import annotations

import os
import shlex
import shutil
import struct
import subprocess
from pathlib import Path

from .OcAdbLib import Device, DeviceError, without_linker

NEEDS_ROOT = ('Root is needed to read the phone from itself: allow it for Darwin in Magisk or KernelSU. Without root, '
              'plug the phone into a computer and use Darwin.command or Darwin.bat')


class LocalDevice(Device):
    """Device (OcAdbLib) for the phone this runs on. DARWIN_SU names the su (the tests give one that plays a phone)."""

    def __init__(self, su: str | None = None):
        super().__init__()
        self.su_program = su or os.environ.get('DARWIN_SU') or shutil.which('su')

    def tool(self, name: str) -> str:
        raise DeviceError(f'{name} is not used on the phone itself')

    def state(self) -> str:
        return 'android'

    def _root(self, command: str, timeout: int, stdin=None, stdout=subprocess.PIPE):
        """COMMAND in a root shell: the process, or None when there is no su or it did not end in time."""
        if not self.su_program:
            return None
        try:
            return subprocess.run([self.su_program, '-c', command], stdin=stdin or subprocess.DEVNULL, stdout=stdout,
                                  stderr=subprocess.PIPE, timeout=timeout)
        except (subprocess.TimeoutExpired, OSError):
            return None

    # (every read is root's: an app sees little of /proc, /sys and /vendor on its own)
    def su(self, command: str, timeout: int = 30) -> str:
        done = self._root(command, timeout)
        # (each on its own: an answer may end with no new line)
        return ''.join(without_linker(said.decode(errors='replace')) for said in (done.stdout, done.stderr)) if done else ''

    shell = su

    def su_bytes(self, command: str, timeout: int = 900) -> bytes:
        done = self._root(command, timeout)
        return done.stdout if done and done.returncode == 0 else b''

    def raw(self, args: list[str], timeout: int = 600) -> bytes:
        if args[:1] != ['exec-out']:
            return b''
        # (Device.device_tree asks without su first and with it after: both are root's here)
        return self.su_bytes(args[1], timeout)

    def run(self, tool: str, args: list[str], timeout: int = 20) -> tuple[int, str]:
        return 127, f'{tool} is not used on the phone itself'

    def screen_size(self) -> tuple[int, int] | None:
        """The screen as the kernel's framebuffer says it (FBIOGET_VSCREENINFO: what is seen of it, first)."""
        try:
            import fcntl
            for path in ('/dev/graphics/fb0', '/dev/fb0'):
                if os.path.exists(path):
                    with open(path, 'rb') as screen:
                        said = fcntl.ioctl(screen, 0x4600, bytes(160))
                    width, height = struct.unpack_from('<2I', said)
                    if 240 <= width <= 8192 and 240 <= height <= 8192:
                        return width, height
        except (ImportError, OSError):
            pass
        return None

    def stage(self, local: Path, say=None) -> str:
        return str(local)          # this machine is the phone: the file is already there

    def pull(self, remote: str, local: Path, timeout: int = 1800) -> bool:
        local.parent.mkdir(parents=True, exist_ok=True)
        with open(local, 'wb') as out:
            done = self._root(f'cat {shlex.quote(remote)}', timeout, stdout=out)
        if done is None or done.returncode:
            local.unlink(missing_ok=True)
            return False
        return True
