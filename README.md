<p align="center"><img src="boot/opencore/Docs/Images/banner.png" alt="HackiOS OpenCore" width="100%"></p>

# HackiOS UEFI

A UEFI for Android phones. The phone's own bootloader starts it like any boot image, and from there it starts
[HackiOS](https://github.com/oosexgang/hackios-xnu-kernel), Apple's open XNU kernel on phones that Apple never made.

You do not port it to a phone. Flash one ZIP in TWRP and it looks at the phone it is on: the screen, the memory, the USB
controller, how the boot image is put together. From that it builds the UEFI right there, with no computer.

## Download

Take it from [Releases](https://github.com/oosexgang/xnu-uefi/releases).

| File | What it does |
| --- | --- |
| `Darwin-OpenCore-TWRP.zip` | Makes the UEFI and leaves it on the phone's storage as `UEFI-NAME.img`. **Writes no partition.** Start here. |
| `Darwin-OpenCore-TWRP-install.zip` | Does the same, then puts the UEFI in the recovery's place. A copy of the partition is made first. |

## Try it

1. Unlock the bootloader and have a custom recovery (TWRP, OrangeFox).
2. Flash `Darwin-OpenCore-TWRP.zip`. The result is beside the ZIP, in `Darwin-OpenCore/NAME/`.
3. Copy `UEFI-NAME.img` to a computer, restart the phone into fastboot, and:

```sh
fastboot boot UEFI-NAME.img
```

It runs from memory. Hold the power key for about 15 seconds and Android is back, as if nothing happened.

Only when that works, think about the `-install` ZIP, and read [what it writes and how to undo it](boot/opencore/Docs/TWRP.md#in-the-recoverys-place)
before you flash it.

## adb, with no Android

Plug the cable in while the UEFI is on the screen:

```sh
adb shell info                          # the processor and the screen
adb shell log                           # what was said since the start: send this when something breaks
adb shell partitions
adb exec-out read boot_a > boot_a.img   # a partition, read only
```

It can also take a system into memory and start it from there. The whole list is in [TWRP.md](boot/opencore/Docs/TWRP.md#the-uefi-over-adb).

## Flash guide (ADB and Fastboot)

Always keep a backup of your stock `boot_a` partition before flashing.

### Build / repack the dual-boot image

```sh
bash tools/opencore.sh dual tmp/chenfeng/EFI \
  --arg darwin.keys=menu \
  --boot workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-676ca3f3428a.img \
  -o tmp/chenfeng/dual-flash.img
```

### Option 1: Flash from Android over ADB (recommended)

Requires Android booted with USB debugging and root (`su`). [update-dual.sh](tools/update-dual.sh) backs up the current `boot_a` to `/data/local/tmp/boot_a-prev.img`, pushes the image, verifies its SHA-256 before and after writing `boot_a` (auto-restoring the backup on mismatch), and reboots.

```sh
bash tools/update-dual.sh tmp/chenfeng/dual-flash.img
```

### Option 2: Flash over Fastboot

Boot into Fastboot (`adb reboot bootloader` or hardware keys). To test in memory without writing a partition:

```sh
fastboot boot tmp/chenfeng/dual-flash.img
```

To flash it to `boot_a` and reboot:

```sh
fastboot flash boot_a tmp/chenfeng/dual-flash.img
fastboot reboot
```

To restore your backup over Fastboot:

```sh
fastboot flash boot_a path/to/stock-boot_a.img
fastboot reboot
```

## It did not start?

Open an issue with the phone's model and the `REPORT.md` the ZIP left beside the image. A photo of the screen helps. Do
not attach the `dump/` folder: your phone's serial numbers are in it.

## Build it

You need Python 3.12 and LLVM (`clang`, `lld`).

```sh
arch/arm64/boot/build.sh                # the loader
cd boot/opencore && ./opencore          # asks for a phone and goes step by step
python3 tools/opencore-kit.py --help    # the ZIPs
```

| Path | What |
| --- | --- |
| `boot/opencore/Platform/OpenDuet/` | the UEFI |
| `arch/arm64/boot/` | the loader the UEFI starts, and `dts/`, a folder for each phone |
| `boot/opencore/` | `./opencore`, the tool that makes both for a phone, and its [documentation](boot/opencore/Docs/Configuration.md) |
| `tools/ios/` | iOS from your own IPSW, sent to the phone's memory |

The kernel, the drivers and the GPU engine are in [hackios-xnu-kernel](https://github.com/oosexgang/hackios-xnu-kernel).

Want to add a phone? [AddingYourPhone.md](boot/opencore/Docs/AddingYourPhone.md), then [CONTRIBUTING.md](CONTRIBUTING.md).
Want to talk? https://t.me/+IyKi1Hx3vdRlMTRi

## Licence

The loader is under the APSL 2.0, most of the rest under MIT; [NOTICE.md](NOTICE.md) says which is which. Apple has nothing to do with this
project. There are no Apple files here, so please do not send any. No warranty: it is your phone, keep a copy of `boot`.



## Chenfeng status (2026-12-29)

- Device: Xiaomi 14 Civi chenfeng SM8635 512GB, boot menu only, volume up does nothing, stock vbmeta untouched.
- Heads: xnu-uefi 4e54ee5, kernel 38b80690, branch chenfeng both forks.
- Boot image 305fc9ef built flashed verified 2026-12-29, iOS presenting, GPUCALL ok fence 482+, no panic.
- Working: home, touch, buttons, Wi-Fi, Bluetooth, charging, SSH, Adreno 735 Metal gputest 43/45 GMEM/UBWC on binning=0.
- Open: binning flicker, haptic, speaker robotic, modem/5G, camera, DSU blocked data not device-mapper.
- Build/flash: kernel build, compose dual with real stock boot path above, update-dual from Android.
