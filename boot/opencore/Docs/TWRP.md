# From TWRP: flash a ZIP, get a UEFI

One ZIP for every arm64 phone with a custom recovery (TWRP, OrangeFox). Flashed, it reads the phone it is on and makes
that phone's EFI folder and UEFI there, with no computer. По-русски: [TWRP.ru.md](TWRP.ru.md).

## On the phone

1. Copy `Darwin-OpenCore-TWRP.zip` to the phone. In the recovery: **Install**, the ZIP, swipe.
2. The result is beside the ZIP, in `Darwin-OpenCore/NAME/`:

   | File | What it is |
   | --- | --- |
   | `UEFI-NAME.img` | OpenDuet and the loader, no kernel: where the ZIP has none or the phone cannot run it |
   | `Darwin-NAME.img` | the same with the kernel and the RAM disk |
   | `EFI/` | the folder it was made from; a change in it is kept when the ZIP is flashed again |
   | `REPORT.md` | what the phone has and what Darwin lacks on it: the one to send |
   | `dump/` | what was read. The maker's device trees are in it: keep it to yourself |

3. Start it from a computer, the phone in its bootloader: `fastboot boot UEFI-NAME.img`. It runs from RAM; a restart
   brings Android back.

**This ZIP writes no partition.** (The other one does: [below](#in-the-recoverys-place).) It mounts Android's read only and puts files on the storage. The recovery may say that
the ZIP is not signed: it is not.

With encrypted storage, or over `adb sideload`, there may be nowhere to keep files. The result is then in RAM and the
recovery's screen says so: `adb pull /tmp/Darwin-OpenCore` before a restart.

## In the recovery's place

`Darwin-OpenCore-TWRP-install.zip` does the same, finds out **where this phone keeps its recovery and how it is started**,
puts the UEFI there and restarts into it. Android starts as before.

| The phone | Where the recovery is | What is written |
| --- | --- | --- |
| one slot, or two with a recovery partition | `recovery`, with a kernel or (header 3 and 4) started with `boot`'s | `recovery`: the UEFI instead of the recovery |
| two slots, Android 9 to 12 as a rule | in `boot`'s RAM disk | `boot`: the UEFI beside Android |
| two slots, header 4 | in `vendor_boot`'s RAM disk, started with `boot`'s kernel | `boot`: the UEFI beside Android |

In `boot` Android's kernel and RAM disk stay byte for byte. A small program in front of them
([OpenPick](../Platform/OpenPick/OpenPick.S)) looks at what the bootloader says about the start: an ordinary start is marked
(`androidboot.force_normal_boot=1`, or `skip_initramfs` before Android 10; in the command line or in bootconfig), and goes to
Android. One without the mark is the recovery's, and goes to the UEFI. Anything unclear goes to Android.

| To start | Do |
| --- | --- |
| Android | switch the phone on as always |
| the UEFI | the phone off, then volume up + power (the keys recovery had) |
| out of the UEFI | hold the power key |
| TWRP again | from a computer: `fastboot flash PARTITION FILE`; the ZIP says which partition, and the file is the copy it made |

In this order: the partition is copied to `Download/Darwin-backup` and the copy compared; the image is made from what was
there, with its header, addresses, device trees and the kernel's packing; it is written, read back, and the copy put back if
it is not the same; the "start recovery" note in `misc` is cleared; the phone restarts into recovery once. With two slots
only the one in use is written.

It stops, with nothing written, where

- the recovery is in no place named above, or the bootloader says nothing that tells its start from Android's;
- the kernel is packed in a way not known here (plain, gzip and lz4 are), or, in `boot`, is older than Linux 4.6;
- both do not fit into `boot`;
- there is no storage for the copy, or the bootloader says it is locked.

Before flashing it:

- **Try `fastboot boot UEFI-NAME.img` first.** If that does not start, this will not either.
- Put the copy of `boot` or `recovery`, or your TWRP image, on a computer. Where `boot` is written this matters most: should
  Android not start, only `fastboot flash boot FILE` brings it back. Samsung has no fastboot: there TWRP goes back with Odin.
- Afterwards do not choose "restart to recovery" in Android, nor a factory reset or an update there: they leave the note in
  `misc`, which only a recovery clears, and the phone then starts the UEFI every time. The way out: `fastboot erase misc`,
  or TWRP flashed back and started once.
- An Android update writes `boot` anew, and the UEFI beside it is gone.
- Some makers' Android writes its own recovery back at its first start. The UEFI is gone then, and nothing else.

## The UEFI over adb

The cable in, the UEFI on the screen: `adb devices` shows it, and the screen says `adb: connected`.

| Command | What it does |
| --- | --- |
| `adb shell` | a line to type commands on; `help` lists them, `exit` leaves |
| `adb shell info` | the processor, the screen and its address |
| `adb shell log` | what OpenDuet and the loader said since the start: the one to send when something is wrong |
| `adb shell peek ADDRESS COUNT` | registers, in hexadecimal, read only |
| `adb exec-out tree > phone.dtb` | the device tree. The phone's numbers are in it: keep it to yourself |
| `adb shell partitions` | the phone's partitions and their sizes |
| `adb exec-out read vendor_a > vendor_a.img` | a partition as it is, read only (`read NAME OFFSET LENGTH`, in hex, for a part of it) |
| `adb shell fastboot` | the port becomes fastboot's; `fastboot oem adb` makes it adb's again |
| `adb reboot` | starts the phone again |

A system into RAM, and started from there (nothing is written to the phone; a restart forgets it):

| Command | What it does |
| --- | --- |
| `adb push SYSTEM.apfs /ram/` | the system's image (APFS) into memory set aside for it; `images` says how big it may be |
| `adb push KERNEL.payload /ram/` | the kernel, packed by `mkpayload.py` with its arguments |
| `adb shell images` | what is there, and the RAM for it |
| `adb shell start [ARGUMENTS]` | starts it: on the last core, with all the others but the UEFI's (`bootcpu=N`, `cpus=N` to choose) |
| `adb shell log`, `adb shell stop` | what it says while it runs; asks it to end |
| `adb shell drop` | forgets what was pushed |

A file cut short, of another kind, or bigger than the room is refused with the reason, and nothing of it stays.

This is not Android: no files to pull, no apps, and nothing there writes to the phone.

The ZIP puts the driver together on the phone. It looks at which USB controller adb runs on, takes its registers, its PHY's and
its clock's from the phone's device tree, and writes the steps into `config.plist` (`UEFI > Usb`). The recovery's screen says
what came of it. OpenDuet drives two kinds of controllers:

- MediaTek's MUSB (USB 2 phones);
- a Snapdragon's DWC3, at USB 2 speed, with the PHYs `qusb2phy`, `qusb2phy-v2` and `usb-hsphy-snps-femto`, and `usb-snps-eusb2-phy` of
  the 8 Gen 2 and newer. That last one was written after the public sources and has not been seen on a phone yet.

With any other, such as the USB 3 one of bigger MediaTeks, the UEFI starts all the same and does not answer adb. The
DWC3 was seen to work on a phone, the POCO X5 Pro (Snapdragon 778G); the MUSB only on a model of it so far.

If the screen stays at `adb: waiting for a computer` with the cable in, or says `the USB port did not start`, a small line appears
under it after some seconds: what the port says of itself. Send a photo of it.

## What to expect

| Phone | The ZIP | Its image |
| --- | --- | --- |
| Snapdragon 845 and newer | yes | OpenDuet, the loader, and the kernel if the ZIP has one; adb without a kernel (8 Gen 2 and newer: not tried yet) |
| Snapdragon up to 835 | yes | OpenDuet and the loader; the kernel needs ARMv8.2 and a GICv3 ([LK](LK.md)) |
| MediaTek | yes | OpenDuet and the loader ([LK](LK.md#mediatek)), adb where the controller is a MUSB |
| Exynos, Tensor | yes | OpenDuet and the loader, a draft: nobody has tried one |
| Samsung, any chip | yes | no `fastboot boot`: there is no way to start it from RAM |
| a 32-bit kernel | no, and it says so | - |

A phone whose device tree does not say where the screen is starts with a dark screen. With `UEFI-NAME.img` the loader
says on the screen that there is no kernel and waits; hold the power key to leave.

**On phones so far:** the UEFI has come up on a POCO X5 Pro 5G (Snapdragon 778G) and on a phone with an MT6762, there with the
picture to the side and lower. The display is now asked for the address; neither that nor adb has been tried on a MediaTek yet.

In tests the ZIP was run in an arm64 Linux virtual machine dressed as five phones (LK, ABL with two
slots, MediaTek), with busybox for a shell, and one image it made was started in an emulated Cortex-A57. So was the recovery
partition the other ZIP had written; that one was run on 21 such phones it can serve (Snapdragon, MediaTek,
Exynos, Tensor, Unisoc) and nine it must refuse; each image it wrote was started in the emulator, with that phone's RAM and
screen.
The USB driver was run against a model of the controller, with the real `adb` on the other end: answers of 150 KB, the cable out
and in, full and high speed, the change to fastboot.
The `boot` it wrote was started in the emulator as each kind of start: Android where it has to be, else the UEFI.

## Make the ZIP

```sh
tools/opencore-kit.py --twrp --python cpython-3.12.16+20261215-aarch64-unknown-linux-musl-lto+static-full.tar.zst
tools/opencore-kit.py --twrp --python FILE --kernel KERNEL      # with a kernel built elsewhere
tools/opencore-kit.py --twrp --install --python FILE            # the one that replaces the recovery
```

It is put in `build/Darwin-OpenCore-TWRP.zip`. The Python is [python-build-standalone](https://github.com/astral-sh/python-build-standalone)'s
static one, which needs nothing of the recovery's; the tool names its address and checks its SHA-256. LLVM and `zstd` are
needed as well. The kit's sources are what git has: `git add` a new file first.

## How it works

`Platform/OpenRecovery/update-binary` is what the recovery runs. It unpacks the kit into `/tmp`, mounts Android's
partitions read only, and runs `opencore recovery`: the dump, `opencore build`, then `opencore pack`, or `opencore uefi`
without a kernel. The loader looks for its payload at a fixed address, 0xF0000000; where a phone has no free RAM there, the
kit has the same loader for five others (`prebuilt/loaders/`), and the first that is free is taken. That is for the UEFI
alone: an image with a kernel still needs 0xF0000000.
