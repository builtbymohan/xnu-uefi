<p align="center"><img src="boot/opencore/Docs/Images/banner.png" alt="OpenCore banner" width="100%"></p>

# Darwin UEFI

The UEFI for Android phones (OpenDuet), the loader it starts, and OpenCore, the tool that makes both for a phone. A phone
is started from RAM; a ZIP for TWRP makes the UEFI on the phone itself.

## Layout

| Path | What |
| --- | --- |
| `boot/opencore/` | OpenCore for phones: the `./opencore` tool, its documentation, the validator |
| `tools/`, `device/`, `arch/arm64/boot/` | the tools it runs, the device manifests, the loader (OpenDuet) |
| `arch/arm64/boot/dts/` | one package per phone (`board.dts`, `soc.dtsi`) |
| `arch/arm64/configs/`, the `Kconfig` files, `drivers/board/board.h` | what the tools read of the kernel's configuration: names and fields, no driver |
| `LICENSES/`, `NOTICE.md` | the licences, and what each part is under |

Not here: the kernel, its drivers, the Arcturus Engine (the GPU) and the user space. They are in
[hakios-xnu-kernel](https://github.com/oosexgang/hakios-xnu-kernel), with the source of every change to Apple's xnu. The kernel comes
built, in the release kit (`Darwin-OpenCore.zip`, made by `tools/opencore-kit.py`), so a phone is added with data only.

No Mu-Silicium port is needed: OpenCore brings its own UEFI (OpenDuet).

## Add your phone

Step by step, for any maker: `boot/opencore/Docs/AddingYourPhone.md` (Russian: `AddingYourPhone.ru.md`). How to send it: `CONTRIBUTING.md`.

Read `boot/opencore/Docs/Adapting.md` (Russian: `boot/opencore/Docs/Adapting.ru.md`). In short: unlock the bootloader,
`./opencore dump`, `./opencore build`, `./opencore boot`, send the logs it names. A phone's package is made with
`tools/boards.py new NAME --soc SOC --dts phone.dts` and added by a pull request.
`boot/opencore/Docs/Testing.md` is for Samsung and Pixel testers.

## Another Adreno

The GPU engine is the kernel repository's: `graphics/arcturus/README.md` in [hakios-xnu-kernel](https://github.com/oosexgang/hakios-xnu-kernel).

## Legal

- HakiOS is based on XNU, which Apple publishes under the Apple Public Source License 2.0. Our changes to it are
  published under the same licence in [hakios-xnu-kernel](https://github.com/oosexgang/hakios-xnu-kernel).
- The loader and the UEFI (OpenDuet) are our own work for third-party hardware. This is not an attack on Apple's
  infrastructure or services, and the project is not affiliated with Apple.
- **We do not distribute** proprietary iOS firmware, IPSW files or prebuilt iOS system images, and none belong in a
  pull request. Whoever gets such files on their own, and installs or runs them, is responsible for following the
  law and the licence agreements that apply to them.
- Nothing here is legal advice. No warranty.

## Talk to the developers

Development chat: https://t.me/+IyKi1Hx3vdRlMTRi. Any developer with relevant experience is welcome to join and
contribute. We want more phones, a steadier system, and our own technology.
