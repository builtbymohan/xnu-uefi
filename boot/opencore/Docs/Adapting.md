# Adapting a phone

For whoever has a Snapdragon phone Darwin has no port for, and the release kit (`Darwin-OpenCore.zip`). The kit has
OpenCore, its tools and the loader, and the kernel **built**. What the kernel changes in Apple's xnu (its patches and
overlay, `kernel/patches/` and `kernel/overlay/` and the places `kernel/lib.sh` lists) is published with it, under the
APSL-2.0 as `NOTICE.md` says; none of that is needed for what is below. (The repository's split is
`tools/opencore-public.py`.)

Nothing here writes to the phone's storage: it is started from RAM, and holding power for 15 s brings Android back.
The one write is the loader's own log, kept in the phone's `logdump` partition if it has one.

## What can be done with the kit, and what cannot

| Can | How |
| --- | --- |
| Read the phone and describe it (memory, interrupts, cores, screen) | `./opencore dump`, `./opencore build`: the description goes to `EFI/OC/DeviceTree`, and the kernel reads it from the boot image (`Kernel > ImportBoard`). The kernel need not have been built with your phone. |
| Boot to the log, the boot menu and the shell | `./opencore boot out/NAME/EFI` |
| Turn the kernel's drivers on and off, one at a time | `./opencore settings EFI --enable NAME` (the same as `Kernel > Add` in `config.plist`) |
| Correct the description by hand | `device/VENDOR/NAME/product.json` (screen size, boot arguments, which iPhone it is told it is), and a package under `arch/arm64/boot/dts/NAME/` (`board.dts`, `soc.dtsi`) made with `tools/boards.py new NAME --soc SOC --dts phone.dts`; `./opencore build` takes a package that is there before it drafts one |
| Say what is wrong | the logs below |
| Adapt the GPU engine to another Adreno | `graphics/arcturus/` is published (MIT): `make test` in it runs on a computer, its `README.md` says which chips have run on a phone (only the Adreno 642L) and what the A7xx still lacks; a new chip is a row in `graphics/arcturus/include/arcturus-engine/chip_table.hpp` and, if its registers differ, the emitters `chip.hpp` lists. A chip is accepted only once it has drawn on a phone of that chip, so say which one you tried on |

| Cannot | Why |
| --- | --- |
| A driver for a part the kernel has none for | The changes to xnu are published, but the kernel's build scripts and the user space are not, so a kernel is not rebuilt from the public tree alone. Say which part and its bus in a report (below): the driver is written here, and your phone gets it in the next kit. |
| Change the kernel | Same. |

## 1. Does the phone fit

- Snapdragon 845 or newer (ARMv8.2 and a GICv3 interrupt controller). An older one starts OpenDuet and the loader, not the
  kernel ([LK](LK.md)).
- The bootloader is unlocked and `fastboot boot` works. Samsung's has no fastboot: those phones are read and reported only
  ([Testing](Testing.md), also for a Pixel with a Tensor).
- USB debugging is on; with root, more of the phone can be read (`./opencore dump --root`).

## 2. First run

```sh
./opencore doctor                          # what this computer lacks
./opencore init-device NAME --soc sm8550 --vendor MAKER --title "Maker Model"     # optional: a manifest to edit
./opencore                                 # dump, build, check, boot: asks at each step
```

With `--soc` the SoC's own family defaults are taken (`device/qcom/`). A phone nothing says about gets no driver turned
on: the first boot shows the log, the menu and a shell.

If it does not start, the answer is in:

```sh
./opencore info out/NAME/dump              # chip, memory, screen, boot; and what is missing
./opencore info out/NAME/EFI               # what the folder holds
./opencore log out/NAME                    # the loader's and the kernel's log, read from Android (root)
python3 tools/boards.py check              # the package is consistent
python3 tools/boards.py doctor NAME        # step by step: what is left to fill in
```

## 3. Drivers, one at a time

```sh
./opencore settings out/NAME/EFI --enable cpufreq-epss
./opencore boot out/NAME/EFI
```

If a phone stops starting after one, add `-x` to `NVRAM > Add > boot-args` (no board driver starts), or
`driver_block=NAME,NAME` (only those do not). Touch, sound, cameras and Wi-Fi are wired differently in each phone: they
are described in `board.dts` first (`arch/arm64/boot/dts/_template/board.dts` explains every key).

## 4. Send it back

A package that boots is worth sending: others with the same phone need nothing else. Send **only** these:

- `board.dts`, `soc.dtsi`, `README.md` of your package, and `device/VENDOR/NAME/`;
- the output of `./opencore info out/NAME/dump` and `python3 tools/boards.py doctor NAME`;
- the log (`./opencore log out/NAME`) of the run, and what you saw on the screen;
- the phone's model, codename and Android build.

Never send: the vendor's firmware (`*.bin`, `*.mbn`, `*_fw.h`), the device tree as a binary, Apple's files or an
identity blob (`IDNT`), your SMBIOS seed. `tools/check-publishable.sh` looks for exactly these in what you are about to
publish.
