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

**The ZIP writes no partition.** It mounts Android's read only and puts files on the storage. The recovery may say that
the ZIP is not signed: it is not.

With encrypted storage, or over `adb sideload`, there may be nowhere to keep files. The result is then in RAM and the
recovery's screen says so: `adb pull /tmp/Darwin-OpenCore` before a restart.

## What to expect

| Phone | The ZIP | Its image |
| --- | --- | --- |
| Snapdragon 845 and newer | yes | OpenDuet, the loader, and the kernel if the ZIP has one |
| Snapdragon up to 835 | yes | OpenDuet and the loader; the kernel needs ARMv8.2 and a GICv3 ([LK](LK.md)) |
| MediaTek, Exynos, Tensor | yes | OpenDuet and the loader, a draft: nobody has tried one |
| Samsung, any chip | yes | no `fastboot boot`: there is no way to start it from RAM |
| a 32-bit kernel | no, and it says so | - |

A phone whose device tree does not say where the screen is starts with a dark screen. With `UEFI-NAME.img` the loader
says on the screen that there is no kernel and waits; hold the power key to leave.

**Not tried on a phone yet.** The ZIP was run in an arm64 Linux virtual machine dressed as five phones (LK, ABL with two
slots, MediaTek), with busybox for a shell, and one image it made was started in an emulated Cortex-A57.

## Make the ZIP

```sh
tools/opencore-kit.py --twrp --python cpython-3.12.16+20261215-aarch64-unknown-linux-musl-lto+static-full.tar.zst
tools/opencore-kit.py --twrp --python FILE --kernel KERNEL      # with a kernel built elsewhere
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
