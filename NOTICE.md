# Licences and third-party notices

## Our work

- `arch/arm64/boot/` (the loader) was HakiOS's `xnuloader/` and keeps its licence (`LICENSES/other/APSL-2.0`), and so do
  `arch/arm64/configs/`, the `Kconfig` files and `drivers/board/board.h`, which are the kernel's. `tools/ios/darwin-mac.patch` is
  a change of hakios-xnu-kernel and goes under the licences of the files it changes.
- The kernel a release kit carries is built from [hakios-xnu-kernel](https://github.com/oosexgang/hakios-xnu-kernel),
  which has the source of every change to Apple's xnu (APSL-2.0) and the notices that go with it.
- `tools/`, `device/`, `arch/arm64/boot/dts/`, `build.config.*` and the documentation written for this repository: MIT
  (`LICENSES/preferred/MIT`).

- `boot/opencore/Platform/OpenDuet/Banner.h`, `Font.h`: the letters of the UEFI's screen, made by `tools/mk-splashfont.py`
  from Lato Regular (tyPoland Lukasz Dziedzic), SIL Open Font License 1.1 (`LICENSES/other/OFL-1.1`).

## Linux

OpenDuet (`boot/opencore/Platform/OpenDuet/`) follows Linux for what it does with a phone's hardware: the
MediaTek watchdog (`mtk_wdt`) and screen record (MediaTek's `mtkfb`), the power-hold register (`msm-poweroff`), the
`simple-framebuffer` binding, the random numbers of the firmware (`smccc_trng`). Written anew, none of it copied.

## Excluded from this repository

Firmware and binaries of others are not repository content; `tools/check-publishable.sh` looks for them:
Apple's Darwin files and shaders, Qualcomm/Xiaomi firmware (ADSP, GPU, Wi-Fi, Bluetooth, touch), device trees,
and prebuilt UEFI drivers.
