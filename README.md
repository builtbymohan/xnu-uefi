# HaсkiOS OpenCore

Starts an Android phone into HakiOS (Darwin's XNU) from RAM, the way OpenCore starts a Mac: nothing is written to the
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
(`HakiOS-OpenCore.zip`, made by `tools/opencore-kit.py`), so a phone is added with data only.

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
chip.

## По-русски

Запускает Android-телефон в HakiOS из памяти, как OpenCore запускает Mac: в хранилище телефона ничего не пишется, а
удержание питания 15 секунд возвращает Android. Свой телефон: `boot/opencore/Docs/Adapting.ru.md`. Движок Arcturus для
другого Adreno: `cd graphics/arcturus && make test`, дальше `graphics/arcturus/README.md`. Ядро приходит собранным в
наборе (`HakiOS-OpenCore.zip`), исходников пользовательского пространства здесь нет.
