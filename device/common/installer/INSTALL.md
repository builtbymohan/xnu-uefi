# HakiOS on the @TITLE@

[Русский](INSTALL.ru.md) · [中文](INSTALL.zh.md)

This starts Apple's open XNU kernel on the phone, **from RAM**. Nothing is installed or flashed:
restart it (hold power for 15 seconds) and Android is back as it was. The one write: the loader keeps its log in the
`logdump` partition, where the phone keeps crash dumps, if there is one.

**What you get:** the kernel's log on the phone's screen, then the HakiOS boot menu and shell.
**What you do not get:** iOS or any Apple program. This package holds nothing of Apple's.

This is an unofficial build for testing. It is for `@PRODUCT@` only: the script checks and refuses another phone.

## 1. The computer (once)

Install Android's platform-tools (`fastboot`):

| System | Command |
| --- | --- |
| Windows | `winget install Google.PlatformTools` |
| macOS | `brew install --cask android-platform-tools` |
| Debian, Ubuntu | `sudo apt install adb fastboot` |

Or unpack Google's `platform-tools` folder beside these files.

## 2. The phone (once)

Unlock the bootloader with the maker's own tool. **Unlocking erases everything on the phone**: back it up first.

## 3. Start

1. Unpack the whole zip.
2. Switch the phone off, hold **power + volume down** until the bootloader appears, plug in the cable.
3. Windows: double-click `start.bat`. macOS, Linux: run `./start.sh` in a terminal.
4. Answer `y`.

## If it does not work

| What you see | What to do |
| --- | --- |
| `no phone in fastboot` | Another cable or USB port; on Windows the bootloader needs the Google USB driver. |
| `this phone says it is "..."` | The package is for another model. Do not force it. |
| `the bootloader is locked` | Step 2. |
| The screen stays on the maker's logo | Hold power 15 seconds. Report it with the phone's model and `META/build_info.txt`. |
