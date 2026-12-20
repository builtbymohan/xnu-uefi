# OpenDuet

OpenCore's own UEFI for Snapdragon and MediaTek phones, in place of a Mu-Silicium built for each phone. (OpenCore's
OpenDuet is UEFI on top of a PC's BIOS; this one is UEFI on top of a phone's ABL or LK.)

| File | What |
| --- | --- |
| `OpenDuet.S` | the arm64 Linux image header ABL checks, the drop from EL2 to EL1, the relocation, the stack, the vectors, the MMU switched on |
| `OpenDuet.c` | the device tree read, the page tables, the payload put in place, the UEFI tables and services, the PE loader |
| `Swift/Board.swift` | what the bootloader left on, read from its device tree: the screen, the watchdog, a serial port (below) |
| `Board.S` | that, compiled; made by `tools/mk-duetboard.py` |
| `Efi.h` | the UEFI tables and protocols as the specification lays them out |
| `OpenDuet.ld` | one position-independent image from 0; its bss in the file, so the payload behind it is never under it |

## The boot

```
fastboot boot boot.img
  ABL: the kernel of boot.img decompressed -- OpenDuet, the payload behind it -- and started as Linux, x0 = the
       phone's device tree (picked from the boot image's, the memory and reserved regions filled in by ABL)
  OpenDuet:
    1. the tree read: RAM (/memory), reserved regions (/reserved-memory, /memreserve/), PSCI's call, a PL011 (QEMU), and what `Board.swift` finds
    2. page tables, 1:1, 39 bits: the free RAM cached, the screen not cached, the reserved RAM not mapped at all (a
       cached mapping of a protected region faults the moment the CPU reads ahead into it); MMIO below 4 GiB as device
    3. the payload copied to its base (0xF0000000: where Darwin's loader looks)
    4. the UEFI: memory map, pages and pool (given back when freed), GOP with Blt (the framebuffer ABL left lit),
       stall, events (signalled, or by a timer: SetTimer, WaitForEvent), text out, reset (PSCI), LoadOptions (the
       payload's command line, UTF-16), variables kept in RAM (boot-args under Apple's GUID from the start,
       as OpenCore's NVRAM > Add puts it; 16 of them, 1 KiB each; a restart forgets them), and GetTime: the time
       OpenCore packed the image, counted on by the timer (Darwin's loader gives it to the kernel as boot-epoch);
       handles for the program, the screen and each disk and partition (LocateHandle, LocateHandleBuffer,
       ProtocolsPerHandle), configuration tables (the device tree; that no runtime service outlives the boot), and
       random numbers (EFI_RNG) where the processor (RNDR) or the firmware (SMCCC TRNG) has them
    5. loader.efi from the payload, laid out and relocated as a PE32+ program, and started
```

On a phone with LK ([Docs/LK.md](../../Docs/LK.md)) the payload is the boot image's RAM disk (`flags`, bit 0): OpenDuet takes it
from where `/chosen`'s `linux,initrd-start` says, checks that it is whole and in free RAM, and goes on from step 2.

What is per phone is not in the code but in the config block at 0x40 of the image (`struct duet_config`), which
`Library/OcDuetLib.py` fills in when it packs: the screen (base, width, height, stride), the payload's place, the
time.

## Seeing where it stopped

The screen has the word HackiOS in the middle, UEFI under it, and a thin line at the bottom that fills in eight steps. The line
goes when the loader runs. Nothing else is there while all goes well:

| Filled | Done |
| --- | --- |
| 1/8 | OpenDuet started, the screen written with the MMU off |
| 2/8 | the device tree read |
| 3/8 | what the bootloader left running stopped: the watchdog, the USB controller |
| 4/8 | the page tables made, the MMU on |
| 5/8 | the payload in place |
| 6/8 | the UEFI tables made, the storage looked at |
| 7/8 | the loader loaded |
| no line | the loader started |
| a red line | it stopped: as far as it came; the step and the reason are above it |

Where it stops it writes the step, why, and the value it was looking at: "Stopped at step 5 of 8 / the payload's place is not
free RAM on this phone / value 0x00000000f0000000". A fault writes its vector, ESR, ELR and FAR. If the loader asks for a
restart, that and its last lines stand there for a minute. On QEMU the same is on the serial port.

The drawing is in `Splash.h`, the letters in `Banner.h` and `Font.h` (made by `tools/mk-splashfont.py` from
Lato Regular, SIL Open Font License).

`opencore qemu EFI --duet` runs the same image in QEMU (`-kernel`, as ABL starts it), its log on the serial port.

## Built

`Library/OcDuetLib.py` (by `opencore build`): `clang --target=aarch64-none-elf -ffreestanding -fpie -mstrict-align`,
`ld.lld -pie`, `llvm-objcopy -O binary` with the bss kept in the file.

## What ABL leaves running

ABL starts OpenDuet as it starts Linux, and two things it leaves on are Linux's to look after. OpenDuet stops
them before it takes the RAM:

- Qualcomm's hypervisor watchdog (`qcom,hh-watchdog`, Linux's `hh_virt_wdt`): nothing here feeds it, and it reset
  the phone some seconds after the loader's screen. Stopped with its SMC (control 2).
- The USB controller of ABL's fastboot (the first `snps,dwc3` in the tree that is not disabled): halted and its event
  buffer taken from it, which is in what is now free RAM. No other is touched: ABL gives a second one no clock, and a
  read of its registers hangs the phone. Where the image has a USB driver, its steps name the registers that say whether the
  controller has power and a clock: with either missing nobody left it on, and it is not read at all.

MediaTek's LK leaves its watchdog on (`toprgu`), which resets the phone in about half a minute. Stopped as Linux's `mtk_wdt`
stops it: the mode written back without its first bit, with the key.

## The picture's place, from the display

LK says in the tree where it put its picture; that need not be what the display shows. Where OpenCore packed the registers of
the display's layer units with the image (`UEFI > Output > Layers`), `screen_from_layers` reads each layer that is on and takes
the one the tree's address lies in, else one the size of the screen: its address, its line. Nothing is written there, and
nothing is read unless LK said that it lit the screen.

## The USB port, for adb

`Usb.h` is a USB port as a device: polled, no interrupts, one bulk endpoint each way. It answers the computer's questions and is
offered to the loader as the same protocol U-Boot has; the loader speaks adb or fastboot over it. Under it are two controllers:

- `Musb.h`, MediaTek's MUSB: no DMA, the processor reads and writes its FIFOs.
- `Dwc3.h`, Qualcomm's DWC3, at USB 2's speeds. It works from memory, only ever from a buffer of OpenDuet's own, and it is halted
  before that memory is anybody else's. Its DMA goes through the phone's IOMMU: a stream that passes there is left alone, any
  other is pointed at a context bank whose translation is off, and put back when the port is stopped.

What differs from phone to phone (the controller's address, the power's, the clock's and the PHY's registers) is in none of
them: OpenCore puts these together from the phone's tree and packs them as the payload's `usb-driver`, a list of register
writes, bit changes, waits, and bits to wait for. Nothing is touched before the loader asks, and every wait has an end: should
a bit not come, the port is not started.

All that OpenDuet says is kept in a table of its own for the loader (`adb shell log`).

## What is read in Swift

`Swift/Board.swift` walks the bootloader's device tree once, before anything else, and gives back nine numbers:

- the screen: whole from a `simple-framebuffer`, or its address from MediaTek's `atag,videolfb` in `/chosen` (both forms of
  it), which LK may put elsewhere than it was in the dump. Its size is the one OpenCore wrote, a line a multiple of 32 pixels;
- the registers of MediaTek's watchdog (`mediatek,toprgu`, `mediatek,*-wdt`) and of Qualcomm's `qcom,pshold`, each bus's
  `ranges` applied;
- a serial port somebody asked for: `earlycon=uart8250,mmio32,ADDRESS` or `earlycon=pl011,ADDRESS`.

It is the part that reads somebody else's data, and the one in Swift for that: every byte goes through one accessor that
knows where the tree ends. The rest stays C, which the registers and the UEFI's tables are easier in. `Swift/Core.swift` is
the little of Swift's standard library it needs, for Apple's command line tools, which have none for such a machine.

`Board.S` is in the repository, so a build needs no Swift. After a change in `Swift/`: `tools/mk-duetboard.py`. The tests say
when that was forgotten, and on a Mac run the Swift itself on whole and damaged trees.

## A register that does not answer

The UFS and USB controllers are read once through `duet_probe` first. Where the bus refuses the read, the fault comes back as
"not there" (Linux's exception table does the same) and the start goes on without that part. A controller with no clock may
hang the bus instead: nothing helps against that, so those are still not touched.

## A restart

PSCI. Where the firmware comes back from it, as on phones from before PSCI: `qcom,pshold` let go (Linux's `msm-poweroff`), or
MediaTek's reset unit asked (`mtk_wdt`). Then the screen says to hold the power key.

## The console

What OpenDuet and the loader write (ConOut) goes to the serial port where there is one. A phone has none: the loader's last
lines are kept, and shown if it asks for a reset.

## The storage

ABL leaves the UFS host controller (`qcom,ufshc`) on, its link up and its transfer request list running: it has just
read the boot partition through it. The device itself may still be asleep or powered down (on chenfeng every unit
answered NOT READY): OpenDuet puts a list of its own in, wakes it with START STOP UNIT (POWER CONDITION Active) to
the device well-known unit, as Linux's resume does, and asks logical units 0-7 their size (READ
CAPACITY) and gives each that answers as Block I/O, a whole unit, with a device path that names its LUN
(Messaging/UFS). The loader reads the units' GPTs itself. One command at a time, polled; the caches cleaned and
invalidated around each (the controller is not coherent); DMA below 4 GB, through a bounce buffer when the caller's
memory is not. On redwood: units 0-5, 97 partitions, and the kernel's root read from `darwin` through it.

Each unit's GPT (the primary one, only when its header's and its entries' CRCs are right) is given as partitions too,
as a UEFI gives them: Block I/O inside the partition, Partition Info (the GPT entry), a device path (the unit's, then a
hard drive node). Writes are on (`UFS_WRITES`): on redwood the loader kept its log in `logdump` through them, read
back the same.

