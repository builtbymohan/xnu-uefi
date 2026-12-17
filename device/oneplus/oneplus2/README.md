# OnePlus 2 (`oneplus2`)

| | |
| --- | --- |
| Device | OnePlus 2 (ONE A2003); `ro.product.device` is `OnePlus2` |
| SoC | Qualcomm Snapdragon 810 v2.1 (MSM8994), Adreno 430 |
| State | Read only. Not booted with this project: the chip is older than the kernel supports. |

This folder has no `product.json`, `board.mk` or board file on purpose. The SoC file requires `gic-redist` and `psci`, and
this phone has neither usable, so the values would have been made up.

## Against the requirements

| Needed | This phone |
| --- | --- |
| Snapdragon 845 or newer | No: Snapdragon 810 |
| ARMv8.2 | No: ARMv8.0 |
| GICv3 | No: GICv2, so there is no redistributor |
| PSCI | No `CPU_ON` |
| Unlocked, `fastboot boot` works | Yes |

Its bootloader is LK, which OpenCore makes images for (`boot/opencore/Docs/LK.md`): OpenDuet and the loader are worth trying
on it. The kernel is not, for the reasons above.

## What was read

```text
Phone
  ro.product.device     OnePlus2
  ro.product.model      ONE A2003
  ro.board.platform     msm8994
  System it runs        TWRP 3.2.1-0 (Android 6.0.1 base), Linux 3.10.84

Chip
  CPU                   4x Cortex-A53 + 4x Cortex-A57, ARMv8.0
  Features              fp asimd evtstrm aes pmull sha1 sha2 crc32 (no atomics)
  Core IDs (MPIDR)      A53 0x000-0x003, A57 0x100-0x103
  Interrupts            GICv2: distributor 0xf9000000, CPU interface 0xf9002000
  Timer                 19.2 MHz
  PSCI                  no CPU_ON; other cores start through Qualcomm SCM calls
  GPU registers         0xfdb00000 (Adreno 430)

Memory and storage
  RAM                   4 GB LPDDR4
  System RAM            0x00000000-0x062fffff, 0x10200000-0xf7ffffff (from Linux)
  Storage               eMMC, host at 0xf9824900 (no UFS)

Screen and touch
  Panel                 JDI JD35695, 1080x1920, DSI command mode
  Boot framebuffer      0x03401000, 32 bits per pixel, stride 4320
  Touch                 Synaptics S3320, I2C at 0xf9927000, address 0x20

Boot
  Boot image            header version 0, page size 4096
  Partitions            no A/B, no dynamic partitions, no vendor_boot
  fastboot boot         works, bootloader unlocked
```

## Where the values come from

The phone's properties, CPU features, RAM ranges, panel name, boot image header and partition names were read on the phone
from TWRP on 2026-12-15. The addresses, core IDs, PSCI behaviour and touch controller come from a separate XNU port that
runs on this phone. `./opencore` was not run: the phone has TWRP, not Android.

## Why it may still be useful

The same phone does run XNU with a separate port of mine: xnu-8020.140.41 reaches the iOS 15.6 home screen, with touch
and the Adreno 430 drawing through Mesa. So the chip itself is not the obstacle. From that port, these are the parts an
ARMv8.0 / GICv2 phone needs:

- a GICv2 interrupt driver in place of GICv3
- a kernel and system files that do not use ARMv8.1 atomics
- starting the other cores through SCM instead of PSCI
- an eMMC driver instead of UFS
