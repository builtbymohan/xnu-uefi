# Phones with LK

LK (Little Kernel) is the bootloader of phones from before ABL: Qualcomm's up to the Snapdragon 820/821, and MediaTek's.
OpenCore makes boot images for it, and OpenDuet starts from it. По-русски: [LK.ru.md](LK.ru.md).

## How far such a phone gets

| Step | Snapdragon with LK | MediaTek |
| --- | --- | --- |
| dumped, described, its own device trees kept | yes | yes |
| a boot image its bootloader can take | yes | yes, without a kernel (`opencore uefi`, or the [recovery ZIP](TWRP.md)) |
| OpenDuet, then the loader | yes, by the tests below; **not tried on a phone yet** | yes; seen on an MT6762, the picture shifted there (changed since, not tried again) |
| Darwin's kernel | **no**: it needs ARMv8.2 and a GICv3 | no |

LK is one of two things in the way. The other is the kernel: these Snapdragons are ARMv8.0, most have a GICv2, and some
have no PSCI. Nothing in OpenCore changes that; `opencore info DUMP` says which of them the phone lacks.

## Try it

```sh
./opencore dump --root             # LK needs the stock boot image's own device trees
./opencore info out/NAME/dump      # "Bootloader ... LK", and what is missing
./opencore build out/NAME/dump
./opencore validate out/NAME/EFI
./opencore boot out/NAME/EFI       # from RAM; nothing is written
```

On a phone with no GICv3 or PSCI, validation says that the board is not put into the image (its package needs both). To see
OpenDuet and the loader all the same, set `Kernel > ImportBoard` to `false`. The kernel will not start.

If LK answers another name to `fastboot getvar product` (often the chip's, `MSM8994`), add it to
`Booter > Fastboot > Product` as the message says.

Send what the screen showed, and `fastboot`'s answer if it refused the image: that is the test this still lacks.

## What is different

| | ABL | LK |
| --- | --- | --- |
| Header | 0 to 4 | 0 (MediaTek's newer: to 4). The field at 40 is `dt_size`, not a version |
| Device trees | appended, the dtb section, or `vendor_boot` | a `QCDT` table behind the image, or appended |
| Addresses | ABL's own | the stock image's |
| Payload | behind OpenDuet | the RAM disk; OpenDuet finds it by `linux,initrd-start`. Header 3 and 4: behind OpenDuet |
| MediaTek before about Android 8 | | 512 bytes of header on the kernel and the RAM disk; `bootopt=` on the command line |

The payload is not behind OpenDuet because LK puts the device tree some 30 MiB behind the kernel, and would write it into
a larger payload. How the bootloader is told: a QCDT table in the stock image, else the partition (`aboot`, `lk`; `abl`),
else the chip. `Library/OcLkLib.py` has all of it.

OpenDuet also reads how trees of that age keep memory from Linux (`qcom,memblock-remove`, `qcom,memblock-reserve`, the
memory node's children): a protected region mapped as RAM is a fault.

## MediaTek

What OpenDuet does there that it does not on a Snapdragon:

- **The watchdog.** LK starts it for Linux to feed. OpenDuet stops it first thing, or the phone restarts in about 30 s.
- **The screen.** LK says in `/chosen` where it is (`atag,videolfb`). OpenDuet reads that at every start, so the address in the
  dump need not be right; only the width and height come from the dump. A line is a multiple of 32 pixels.
- **Header 3 and 4** (Android 11 and newer). LK puts `vendor_boot`'s RAM disk before the image's, so the payload would not be
  where `linux,initrd-start` says. It goes behind OpenDuet there.
- **A restart** through the reset unit, if PSCI does not do it.

What may go wrong, and only a phone can show: a panel in command mode keeps the picture it has until it is sent a new one, so
the screen may stay as LK left it although OpenDuet runs. Many LKs have no `fastboot boot`: there the image is started from the
recovery's partition ([TWRP](TWRP.md)). There is no driver for MediaTek's UFS or eMMC, so nothing is read or kept there. Over USB it
answers adb where the controller is a MUSB ([how](TWRP.md#the-uefi-over-adb)).

To see more on a phone with its serial port wired out, add `earlycon=uart8250,mmio32,0x11002000` (the address from its tree) to
the boot image's command line: what OpenDuet writes goes there.

## What was checked

- `python3 -m unittest discover -s Utilities/tests`: images made and read back, tables of version 1 to 3, damaged ones.
- The built OpenDuet in an emulated Cortex-A57, its parts placed where LK of an MSM8994 puts them: the payload came through
  byte for byte, and the protected region was not mapped. The same payload behind OpenDuet came through damaged.
  Darwin's own loader started from it and read the payload, up to the kernel (a stand-in there).
- Four MediaTek phones (header 0 with MediaTek's own, 2, 3 and 4), their parts where LK puts them, with a watchdog, a screen and
  a serial port in the emulator: the watchdog stopped, the screen drawn, the loader started. What an emulator cannot show is
  above.
- Images for ABL are the same bytes as before.

Limits: the screen is taken as 32 bits a pixel (some LKs leave 24); storage is UFS only, so an eMMC phone keeps no log.
