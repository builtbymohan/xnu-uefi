<p align="center"><img src="boot/opencore/Docs/Images/banner.png" alt="OpenCore banner" width="100%"></p>

# Darwin OpenCore

Starts an Android phone into Darwin (XNU on Android hardware) from RAM, the way OpenCore starts a Mac: nothing is written to the
phone's storage, and holding power for 15 s brings Android back. This repository also holds the **Arcturus Engine**, the
user-space GPU engine for Qualcomm Adreno.

## What is here

| Path | What |
| --- | --- |
| `boot/opencore/` | OpenCore for phones: the `./opencore` tool, its documentation, the validator |
| `tools/`, `device/`, `arch/arm64/boot/` | the tools it runs, the device manifests, the loader (OpenDuet) |
| `arch/arm64/boot/dts/` | one package per phone (`board.dts`, `soc.dtsi`) |
| `kernel/patches/`, `kernel/overlay/` and the directories `kernel/lib.sh` lists | what the kernel changes in Apple's xnu (APSL-2.0, published because the kit carries the kernel built) |
| `graphics/arcturus/` | the Arcturus Engine (MIT): AIR to NIR to ir3 to PM4, for Adreno |
| `LICENSES/`, `NOTICE.md` | the licences, and what each part is under |

Not here: the user space and the kernel's build scripts. The kernel comes built, in the release kit
(`Darwin-OpenCore.zip`, made by `tools/opencore-kit.py`), so a phone is added with data only.

No Mu-Silicium port is needed: OpenCore brings its own UEFI (OpenDuet), and a phone is added with data only.

## Add your phone

Read `boot/opencore/Docs/Adapting.md` (Russian: `boot/opencore/Docs/Adapting.ru.md`). In short: unlock the bootloader,
`./opencore dump`, `./opencore build`, `./opencore boot`, send the logs it names. A phone's package is made with
`tools/boards.py new NAME --soc SOC --dts phone.dts` and added by a pull request.
`boot/opencore/Docs/Testing.md` is for Samsung and Pixel testers.

## Adapt the engine to another Adreno

```sh
cd graphics/arcturus
make test        # 331 tests on a computer; no phone needed
```

`graphics/arcturus/README.md` says which chips have run on a phone (the Adreno 642L of redwood only) and what the A7xx
still lacks (`graphics/arcturus/include/arcturus-engine/chip.hpp` lists it). A chip is accepted only after it has drawn on a phone of that
chip. To see what stands between a chip and being accepted (no row, a generation without emitters, no phone run yet),
ask the engine: `arcturus_engine_chip_status(chip_id)` answers in words, and so does the error of `arcturus_engine_open`.

## Legal

- This Darwin port is based on XNU, which Apple publishes under the Apple Public Source License 2.0. Our changes to it are
  published under the same licence (`LICENSES/other/APSL-2.0`, `NOTICE.md`). The Arcturus Engine is MIT.
- The drivers, the loader, the UEFI (OpenDuet) and the graphics engine are our own work for third-party hardware. This
  is not an attack on Apple's infrastructure or services, and the project is not affiliated with Apple.
- **We do not distribute** proprietary iOS firmware, IPSW files or prebuilt iOS system images, and none belong in a
  pull request. Whoever gets such files on their own, and installs or runs them, is responsible for following the
  law and the licence agreements that apply to them.
- Nothing here is legal advice. No warranty.

## Talk to the developers

Development chat: https://t.me/+IyKi1Hx3vdRlMTRi. Any developer with relevant experience is welcome to join and
contribute. We want more phones, a steadier system, and our own technology.

## По-русски

Запускает Android-телефон в Darwin из памяти, как OpenCore запускает Mac: в хранилище телефона ничего не пишется, а
удержание питания 15 секунд возвращает Android. Свой телефон: `boot/opencore/Docs/Adapting.ru.md`. Движок Arcturus для
другого Adreno: `cd graphics/arcturus && make test`, дальше `graphics/arcturus/README.md`. Ядро приходит собранным в
наборе (`Darwin-OpenCore.zip`), исходников пользовательского пространства здесь нет.

Порт Mu-Silicium не нужен: OpenCore приносит свой UEFI (OpenDuet), телефон добавляется данными. Юридически: ядро XNU
опубликовано Apple под APSL 2.0, наши правки к нему под той же лицензией, движок Arcturus под MIT. Мы не распространяем
прошивки iOS, файлы IPSW и готовые образы системы; кто получает их сам, отвечает за соблюдение закона и лицензий. Чат
разработки: https://t.me/+IyKi1Hx3vdRlMTRi
