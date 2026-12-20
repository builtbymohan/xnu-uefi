"""The phone on USB: adb and fastboot, found wherever they are, every call bounded in time. Read-only on the phone."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


# what the linker of a custom recovery says before every program's own words, when no linkerconfig was run there
LINKER = re.compile(r'^(?:WARNING: )?linker: .*(?:\n|\Z)', re.M)


def without_linker(text: str) -> str:
    """TEXT, what a program said, without its linker's warnings: they would become part of a name or a number."""
    return LINKER.sub('', text)


class DeviceError(RuntimeError):
    """Something the person has to do: said in one message."""


def tool_places() -> list[Path]:
    places = [HERE / 'platform-tools', HERE.parent / 'platform-tools']
    if os.environ.get('ANDROID_HOME'):
        places.append(Path(os.environ['ANDROID_HOME']) / 'platform-tools')
    if sys.platform == 'win32' and os.environ.get('LOCALAPPDATA'):
        places.append(Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools')
    elif sys.platform == 'darwin':
        places += [Path.home() / 'Library/Android/sdk/platform-tools', Path('/opt/homebrew/bin'), Path('/usr/local/bin')]
    else:
        places.append(Path.home() / 'Android/Sdk/platform-tools')
    return places


def find_tool(name: str) -> str | None:
    found = shutil.which(name)
    for place in tool_places():
        found = found or shutil.which(name, path=str(place))
    return found


class Device:
    """adb/fastboot. A subclass in the tests plays the phone (run, raw)."""
    runs_unsigned = False            # what runs on the phone now is itself not the maker's (a custom recovery)

    def __init__(self, serial: str | None = None):
        self.serial = serial
        self._tools: dict[str, str] = {}

    # --- the tools ---------------------------------------------------------------------------
    def tool(self, name: str) -> str:
        if name not in self._tools:
            found = find_tool(name)
            if not found:
                raise DeviceError(f'{name} is not installed. Get Google\'s platform-tools '
                                  '(https://developer.android.com/tools/releases/platform-tools), or run "opencore doctor"')
            self._tools[name] = found
        return self._tools[name]

    def has(self, name: str) -> bool:
        try:
            self.tool(name)
        except DeviceError:
            return False
        return True

    def _args(self, tool: str, args: list[str]) -> list[str]:
        serial = ['-s', self.serial] if self.serial else []
        return [self.tool(tool), *serial, *args]

    def run(self, tool: str, args: list[str], timeout: int = 20) -> tuple[int, str]:
        try:
            done = subprocess.run(self._args(tool, args), capture_output=True, text=True, errors='replace',
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, ''
        except OSError as error:                 # (the tool gone, or not a program this system runs)
            return 127, f'{tool}: {error.strerror or error}'
        return done.returncode, done.stdout + done.stderr

    def raw(self, args: list[str], timeout: int = 600) -> bytes:
        """adb's output as bytes (exec-out: no line ending conversion)."""
        try:
            done = subprocess.run(self._args('adb', args), capture_output=True, timeout=timeout)
        except (subprocess.TimeoutExpired, OSError):
            return b''
        return done.stdout if done.returncode == 0 else b''

    # --- Android -----------------------------------------------------------------------------
    def shell(self, command: str, timeout: int = 30) -> str:
        return without_linker(self.run('adb', ['shell', command], timeout)[1])

    def props(self) -> dict[str, str]:
        out = {}
        for line in self.shell('getprop', 60).splitlines():
            match = re.match(r'^\[([^\]]+)\]: \[(.*)\]$', line.strip())
            if match:
                out[match.group(1)] = match.group(2)
        return out

    def screen_size(self) -> tuple[int, int] | None:
        """(asked of the phone's kernel only where OpenCore runs on the phone itself: OcLocalLib)"""
        return None

    def has_root(self) -> bool:
        return 'uid=0' in self.su('id', 40)

    def su(self, command: str, timeout: int = 30) -> str:
        """COMMAND run as root, quoted whole for the phone's shell (a quote or a space in it stays inside su -c)."""
        return self.shell(f'su -c {shlex.quote(command)}', timeout)

    def su_bytes(self, command: str, timeout: int = 900) -> bytes:
        return self.raw(['exec-out', f'su -c {shlex.quote(command)}'], timeout)

    def stage(self, local: Path, say=print) -> str:
        """LOCAL put where the phone's root shell can read it; its path there.

        Code that makes a file here and then asks the phone to copy or write it
        (a partition table, a boot image) must stage it first: a path on this
        computer means nothing in the phone's shell. On the phone itself
        (OcLocalLib) staging is the identity.

        Said out loud and retried: a 96 MiB install image over a cable that
        drops (chenfeng, 2026-12-20) otherwise sat in one silent adb push with
        a 1800 s timeout -- eight minutes of nothing after the loader line,
        indistinguishable from a hang. Each attempt is bounded, the size on
        the phone is checked (a push cut short must not pass for the image),
        and a drop waits for the phone to come back before trying again.
        """
        remote = f'/data/local/tmp/{local.name}'
        size = local.stat().st_size if local.is_file() else 0
        say(f'  putting {local.name} ({size >> 20} MiB) on the phone' if size >= 1 << 20
            else f'  putting {local.name} on the phone')
        last = ''
        for attempt in range(1, 9):
            code, out = self.run('adb', ['push', str(local), remote], 180)
            if code == 0:
                got = self.shell(f'wc -c < {shlex.quote(remote)}', 30).strip()
                if not size or got == str(size):
                    say(f'  {local.name} is on the phone')
                    return remote
                last = f'only {got or "nothing"} of {size} bytes there'
            else:
                last = out.strip()[-200:] or f'adb push ended {code} (timed out, or the phone went away)'
            if attempt < 8:
                say(f'  push attempt {attempt} failed ({last}); waiting for the phone, then again')
                self.run('adb', ['wait-for-device'], 180)
                time.sleep(2)
        raise DeviceError(f'{local.name} could not be put on the phone after 8 attempts: {last}')

    def pull(self, remote: str, local: Path, timeout: int = 1800) -> bool:
        local.parent.mkdir(parents=True, exist_ok=True)
        return self.run('adb', ['pull', remote, str(local)], timeout)[0] == 0

    # --- where it is -------------------------------------------------------------------------
    def getvar(self, name: str, timeout: int = 10) -> str:
        for line in self.run('fastboot', ['getvar', name], timeout)[1].splitlines():
            if line.startswith(name + ':'):
                return line.split(':', 1)[1].strip()
        return ''

    def state(self) -> str:
        """android, recovery, unauthorized, fastboot, fastbootd, loader (Darwin's own), noperm, many (more than one
        phone and no serial given) or absent."""
        listed = self.run('adb', ['devices'])[1] if self.has('adb') else ''
        if 'no permissions' in listed:
            return 'noperm'
        rows = [line.split('\t') for line in listed.splitlines()[1:]]
        rows = [r for r in rows if len(r) == 2 and (not self.serial or r[0].strip() == self.serial)]
        fastboot = self.run('fastboot', ['devices'])[1] if self.has('fastboot') else ''
        if 'no permissions' in fastboot:
            return 'noperm'
        in_fastboot = [line.split()[0] for line in fastboot.splitlines()
                       if line.split()[1:2] == ['fastboot'] and (not self.serial or line.split()[0] == self.serial)]
        if len(rows) + len(in_fastboot) > 1:
            return 'many'
        for parts in rows:
            return {'device': 'android', 'recovery': 'recovery', 'sideload': 'recovery',
                    'unauthorized': 'unauthorized'}.get(parts[1].strip(), 'absent')
        if in_fastboot:
            if self.getvar('product') == 'xnuloader':
                return 'loader'
            return 'fastbootd' if self.getvar('is-userspace') == 'yes' else 'fastboot'
        return 'absent'


HELP = {
    'absent': 'No phone. In Android: Settings > Developer options > USB debugging on, a data cable, tap "Allow". '
              'For fastboot: power off, then power + volume down.',
    'unauthorized': 'Android does not trust this computer yet: tap "Allow" on the phone, then run again.',
    'noperm': 'This user may not reach the phone (Linux): install the udev rules '
              '("sudo apt install android-sdk-platform-tools-common" on Debian and Ubuntu) and plug it in again.',
    'fastbootd': 'The phone is in Android\'s fastbootd, which cannot boot an image: "fastboot reboot bootloader".',
    'recovery': 'The phone is in recovery: reboot it to Android.',
    'loader': 'The phone is in Darwin\'s resident loader: "fastboot reboot" brings Android back.',
    'many': 'More than one phone is plugged in: say which with -s SERIAL ("adb devices" and "fastboot devices" list '
            'them).',
}
