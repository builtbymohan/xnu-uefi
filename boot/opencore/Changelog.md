# Changelog

## Unreleased

- adb in the UEFI for phones with an eUSB2 PHY (`qcom,usb-snps-eusb2-phy`, the 8 Gen 2 and newer), after Linux's driver, and
  the 8 Gen 2's clocks. On a newer chip the clocks stay as the bootloader left them. Not seen on a phone yet: issue 1.
- The same for cliffs (SM8635, the 8s Gen 3): its USB clocks are at the 8 Gen 2's offsets (`gcc-cliffs.c`). Its PHY's
  reference clock switch is left as the bootloader left it: reading pineapple's tcsrcc at that switch hangs a
  Xiaomi 14 Civi (chenfeng) until the watchdog resets it. Seen on that phone: the UEFI answers adb.
- The codename is the phone's own. A name many phones have, such as "mivendor" of Xiaomi's vendor partition, is passed over
  for the next one the phone says. Installing checks an image by the phone's own names only, so that one made for another
  phone with the same vendor partition is refused. An image made under such a name has to be made again.

## 0.8.0 (2026-12-18)

- The UEFI has a repository of its own. The kernel, its drivers and the Arcturus Engine are hackios-xnu-kernel's, and
  `tools/ios/prepare.sh` takes them from there as they are, with no patch on top.

- More RAM for iOS: as a kernel starts, the loader moves the end of the system's image into RAM outside the kernel's one
  window (what the firmware's memory map has free, 128 MB left to the firmware; on the POCO X5 Pro 911 MB below 4 GB) and
  names the pieces to the kernel (`rdtail=`), which reads its RAM disk through them. A kernel that does not know the word is
  given the image whole. Without it iOS had some 2 GB on an 8 GB phone, and killed its own window server for want of
  memory. Started on the POCO X5 Pro: in its first six minutes 36 idle background services ended for want of memory, all of
  them while the wallpapers were drawn; the two runs before it had 81 in 14 minutes and 221 in under 6, the window server in
  the second (what iOS ends for being idle long is not counted).
- `adb exec-out out`: the files the last run left for the computer (the kernel's `out_mb=N`).
- Less heat under iOS, from the phone's own tables: the cores' speed follows the load under the thermal limit too (before,
  the limit turned that off and every core stood at its top speed); the window server's frames are shown where they lie and
  not copied by the processor, from memory the loader keeps below 4 GB; 60 frames a second at most while nobody touches
  the screen, the panel's full rate under a finger (`fb_calm_hz`). Seen on the POCO X5 Pro: every frame shown without a
  copy, no underrun, 60 a second at rest.
- The loader reads the phone's own firmware itself, at every start: the loader's read-only file systems (super's
  logical partitions, ext4, EROFS with LZ4, FAT, exFAT) and the slot the phone runs, and what to read worked out from the phone's own device tree (the battery's kind, the GPU,
  the remote processors' images, Wi-Fi, Bluetooth, touch, haptic, amplifier, the panel in use), for any phone and not a
  list per model. The files go to the kernel as one pack in memory (`FirmwarePack` in `/chosen/memory-map`), and the
  arguments for what was found (`adsp=1` for the battery, `gpu=1`, `touchscreen=1`) are added where the command line
  does not say them. The kernel's drivers find their files there, the touch driver the phone's FocalTech firmware too.
  `opencore firmware` says what the tree shows and `--list` gives the patterns. Seen on the POCO X5 Pro: 109 files read,
  the GPU and the touch running on them, the audio DSP started (the battery answered once, not yet after that).
- The UEFI's adb reads the phone's partitions: `adb shell partitions`, `adb exec-out read NAME [OFFSET [LENGTH]]`
  (boot_a, 192 MB, in 9 s, the same bytes as fastboot's `oem read`). `opencore firmware` reads through it and leaves the
  port as adb's; `fastboot oem adb` turns the loader's fastboot back into adb. Words that `adb exec-out` quotes are
  taken without their quotes.
- A system over adb, into RAM only: `adb push SYSTEM.apfs /ram/` and `adb push KERNEL.payload /ram/` (what a file is, its
  first bytes say, not its name), then `adb shell start`. The system starts on the last core and takes all but the one the
  UEFI keeps to go on answering adb: `adb shell log` while it runs, `adb shell stop`. `images` says what is there and how much
  RAM, `drop` forgets it. Nothing is written to the phone's storage, not even the log; a restart forgets it all. Seen on
  the POCO X5 Pro: iOS 27.2 pushed (4 GB in 144 s) and started this way.
- Darwin 27 (iOS 27.2) for the phones here ([Docs/iOS.md](Docs/iOS.md)): `tools/ios/` builds hackios-xnu-kernel's kernel with
  a row for every package of `arch/arm64/boot/dts`, and the images from your own IPSW, on a Mac with the Command Line Tools
  alone; `run.sh` sends them to the phone's RAM through this UEFI (its adb, then the loader's fastboot) and fetches the
  kernel's log as it runs. Nothing of Apple's goes into the repository or a ZIP. Built, and run on the POCO X5 Pro this way.
- Wi-Fi under iOS: `tools/ios/build.sh wifi` builds Linux's ath11k into the kernel (WCN6750, WCN6855). The radio's
  calibration is chosen by the board id it reports, from the phone's own partitions; its probe requests say the band's
  rates and 802.11n, without which access points need not answer. Seen on the POCO X5 Pro: the radio up in 9.5 s, and iOS's
  wifid given the one network there was, though not at every scan. No network has been joined yet.
- The screen's light for any panel: its range, byte order and DSI controller from the phone's device tree (the factory's
  maximum, not the mode for sunlight), dimming in software where the light is not DCS. `tools/boards.py new` reads the same,
  the radio's supplies and SMMU stream too, and takes a compiled tree as the loader gives it, without `dtc`.
- The kernel's own names are darwin's; authors, licences and other projects' names stay.
- The system image takes the shader libraries CoreImage, NanoUniverse, ClockKitUI and the other small frameworks draw with,
  and the safety alerts' strings. iconservicesagent, AegirPoster and safetyalertsd, which ended and started again for as long as
  iOS ran, do so no more; frames while moving on the POCO X5 Pro: a median of 60 a second in one run, 24 in the
  one before it (not the same things were on the screen).
- Metal on the GPU, built on a Mac: `tools/ios/build.sh metal` makes the Arcturus Engine (Mesa 25.0.7's shader compiler,
  fetched once from archive.mesa3d.org and checked against its hash; Apple's `ar` where there is no `llvm-ar`, arm64e, bison 3
  from `prepare.sh`), `small` puts it into the small image and `system` keeps the MPS and RenderBox shader libraries. Seen on
  the POCO X5 Pro: backboardd, SpringBoard and iconservicesagent draw on the Adreno 642L, 33 to 60 frames a second while
  moving, after 45 s of shader warm-up at the first start.
- Wi-Fi takes this unit's own address from the loader (`mac-address-wifi0` in `/chosen`) when no `wifi_mac` is given, so
  `wifi=1` needs nothing from the person; redwood's profile has it on. Not yet run on a phone.
- The battery: when the audio DSP gives up, iOS is no longer left showing its last report (a charger on, charging) with the
  cable out; the charge stays at its last figure and nothing is said to be on the port. The DSP's last words and why a round
  got no answer now reach the log. Redwood's profile has `sensors=0`: the sensors' domain asked for files of `/vendor` the
  kernel does not serve, and the DSP gave up minutes after. Not yet run on a phone.
- Redwood's profile: `fb_hz=120`, `metal_gmem_binning=1`, `poster_collections=1` (the stock wallpaper) and the thermal
  trip points, as the Arcturus profile has them.
- `opencore firmware`: the phone's own firmware for Darwin's drivers, read straight from its partitions through this UEFI's
  loader (`oem read`), with no Android and no root: super's logical partitions, ext4, FAT and EROFS, `/vendor/firmware`'s
  links followed into the modem's, Bluetooth and DSP partitions. What is taken follows the board's features and the touch
  controllers of the phone's device tree, a maker's own node too (Xiaomi's describes both of a model's panels). Seen on the
  POCO X5 Pro: its FocalTech FT3680, which keeps no firmware, answers touches with the firmware read this way.
- redwood's package as the kernel's authors keep it now: its Bluetooth, and Darwin 27's arguments for it (every core, the GPU).
- The loader gives the boot logo's bar under both names, `darwin_bar_y` and `hakios_bar_y`: a kernel of hackios-xnu-kernel
  reads the second.
- The UEFI answers adb, on phones with MediaTek's MUSB controller and on Snapdragons, whose controller is a DWC3: `adb
  devices`, `adb shell` (`info`, `log`, `memory`, `tree`, `peek`, `reboot`, `poweroff`), `fastboot` as a command there. The ZIP
  puts the driver together on the phone: which controller adb runs on, its registers, its PHY's and its clock's, all from that
  phone (`UEFI > Usb`, `Library/OcUsbLib.py`); where there is no driver for the controller, or for its PHY, it says so. Seen
  to work on a phone, the POCO X5 Pro (redwood, a DWC3); the MUSB only on a model so far. A port that does not start, or that no computer answers
  on, says why at the bottom of the screen.
- A Snapdragon's USB controller without power or clock is no longer read at the start, where the image's USB driver says how to
  see that: such a read can hang the phone.
- MediaTek: the picture's address is asked of the display itself (`UEFI > Output > Layers`): on an MT6762 phone the one LK tells
  put the picture to the side and lower. Not tried on that phone yet.
- A kit is no longer made without a file git was not told of.
- A ZIP for custom recoveries ([Docs/TWRP.md](Docs/TWRP.md)): flashed in TWRP, it reads the phone and makes its EFI folder
  and UEFI there, with no computer. No partition is written. Made by `tools/opencore-kit.py --twrp`.
- The same ZIP made with `--install` finds where the phone keeps its recovery and puts the UEFI in its place, then restarts
  into it: into the recovery partition, or, where the recovery is in `boot` or `vendor_boot`, beside Android in `boot`. A copy
  first, the write read back. The UEFI has come up on two phones: a Snapdragon 778G and an MT6762.
- Android and Darwin in one `boot`: headers 0 to 4 and kernels packed with gzip or lz4 where the ZIP makes the pair; OpenPick
  reads bootconfig (header 4) and `skip_initramfs` (before Android 10) too.
- The ZIP for TWRP: a recovery whose linker warns before every program's words no longer hides the phone's partitions from it
  ("neither a recovery nor a boot partition was found by name"); where it stops, the log is left on the phone's storage too
  (`/sdcard/opencore-error.log`); an sm7325 is not taken for an sm8350.
- The UEFI's screen made anew: the word HackiOS, UEFI under it and a thin line at the bottom that fills while it starts, in
  place of the stripes and the lines of text. Smooth letters, their edges mixed as light is; the step and the reason are written
  only where it stops.
- MediaTek: OpenDuet stops the watchdog LK leaves on, takes the screen's address from what LK says at this start, draws in its
  pixels and line length, and restarts the phone through its reset unit where PSCI does not. Boot images with header 3 and 4
  (Android 11 and newer) are made as the phone has them, the payload behind OpenDuet.
- OpenDuet: random numbers (EFI_RNG), handles and configuration tables that are real, a `simple-framebuffer`, a 16550 serial
  port asked for with `earlycon=`, `qcom,pshold` for phones without PSCI. A UFS or USB controller that refuses a read no longer
  stops the start. Linux 7.3 starts from it, through its own EFI stub, in an emulator.
- What the bootloader left on is read in Swift (`Platform/OpenDuet/Swift`). Building needs no Swift: what it compiles to is kept.
- The screen's size in a recovery is also taken from the kernel's framebuffer or the recovery's log (a MediaTek lists no modes).
- The loader's menu is off for now (`LOADER_PICKER` in `OpenCoreBoot.py`).
- Fixed: OpenDuet hung on devices with a second USB controller (seen on one: the screen stopped after "halted"). The
  bootloader leaves that one without a clock, and a read of its registers never comes back.
- `opencore uefi EFI`: the image without a kernel, OpenDuet and the loader, for a phone the kernel does not run on.
- The loader, given an image without a kernel and no USB, says so on the screen and waits; it reset the phone at once before.
  Its banner no longer says POCO X5 Pro on every phone.
- Phones with LK, the bootloader from before ABL ([Docs/LK.md](Docs/LK.md)): their boot images read (a `QCDT` table,
  MediaTek's header) and made, the payload in the RAM disk; `Booter > Fastboot > Bootloader`, `Addresses`,
  `MediaTekHeader`, filled in by `opencore build`. The kernel still needs ARMv8.2 and a GICv3. Not tried on a phone yet.
- Fixed: the stock boot image of an LK phone was taken for one of header 3 or newer (its `dt_size` is where the version is
  now), and its device trees were not found.
- OpenDuet: memory kept from Linux by `qcom,memblock-remove`, `qcom,memblock-reserve` and the memory node's children is
  not mapped; a processor without atomic instructions is said; so is a firmware that does not reset the phone.
- `opencore info DUMP`: the bootloader, the processor's ARMv8.2 and the GICv3 the kernel needs, and whether the phone has
  RAM at all at 0xF0000000; a bootloader whose lock Android does not report is no longer said to be locked.
- `./opencore` on a Mac without Apple's command line tools says what to install, and no longer opens their window.
- `Utilities/tests`.
- The Darwin app's "Install and start Darwin" makes the build again from its own kit each time (the files one gave, the
  boot arguments and the identity stay): an earlier kit's loader had left a phone starting with a loader that did
  not know `darwin_part=`.
- `opencore apple`: the iPhone Darwin is told it is, as a Mac is chosen on a PC. Alone it lists the iPhones
  (`Include/Apple.json`; `--width W --height H` names the one whose screen is nearest a phone's); with an EFI folder,
  `--model iPhone14,5` sets it in `PlatformInfo > Generic`, and `--identity IPSW` (or a `DeviceTree.bin`) makes that
  iPhone's device tree the identity the loader gives Darwin. `init-device` takes `--model` too. `apple EFI --json` is
  what the Darwin app's "iPhone Darwin is told it is" list reads.
- `Kernel > ImportBoard` (default on): the phone of `OC/DeviceTree` goes into the boot image, and the loader and the
  kernel take it from there. No rebuild for a phone they were not built with.
- `Kernel > Add`: the phone's drivers, a switch each in `config.plist`. The boot arguments `-x` (safe mode) and
  `driver_block=` leave them out of one boot.
- Fixed: `validate` said "ready to boot" when the phone's description did not go into the image and the loader and the
  kernel had none of their own for it.
- `opencore auto`, and `Darwin.command` / `Darwin.bat`: waits for the phone, asks nothing, boots from RAM.
- A release kit's `prebuilt/` is used: no compiler is needed.
- Fixed: the kit did not take the checkout it is part of, but another one under the home folder.

## 0.7.5

- OpenDuet: timer events (SetTimer, WaitForEvent); the payload's command line as LoadOptions; a damaged loader.efi
  or device tree stops it with the reason, never a write or read outside them; built with `-Wextra`, and CI with
  `-Werror`.
- launchd: `OC: Date` in the start's log.
- `opencore dump`: the firmware streamed as a tar over adb, a hundred files at a time.
- validate: the loader a PE, the kernel a Mach-O, the RAM disk APFS; the payload's parts within 64 MiB together.
- `REPORT.md` lists the firmware put in no group, by folder.
- `opencore qemu`, `shell` and `exec` take `--darwin`; `opencore qemu` and `doctor` check for bash 4 or newer.
- `opencore shell`, `exec`: the kernel's memory, clock and network lines left out of the output.
- Logs kept in the same second no longer overwrite each other; the Darwin checkout found is the most recently built.

## 0.7.4

- OpenDuet: what stopped it written on the screen under the red stripes (a phone has no serial port); GetTime from
  the time the image was packed (Darwin starts with the date); UEFI variables in RAM, boot-args under Apple's GUID;
  FreePages and FreePool give memory back; ExitBootServices checks the map key.
- `Booter > Fastboot > PageSize`, the phone's own taken by `opencore build`.
- `opencore build` again keeps `board.dts` and `soc.dtsi` changed by hand (the new ones go beside them as `.made`).
- `opencore info EFI`, and `opencore info` on a stock boot image (its AVB properties); `opencore info DUMP` says what
  the stock boot image carries; `opencore pack` says what it made.
- `opencore validate --json`; the framebuffer, the screen's size and AVB's properties checked.
- `./opencore` keeps the folder it is run from (paths given are taken from there, else from OpenCore's folder).
- `./opencore` offers a dump of the phone already there again; in fastboot it finds an EFI by any name in `Product`.
- The dump leaves out Wi-Fi, Bluetooth and Ethernet addresses and the phone's own name; it says which partition it
  reads and when less came back.
- launchd: the prompt shown at once (the console kept it back); startup scripts without a last newline.
- `opencore shell`: exit sends what was typed, then leaves; images held to the download size.
- `opencore qemu --duet --until`: `--secs`, and the log's end when the text is not seen.

## 0.7.3

- `opencore build` again keeps what was changed by hand in config.plist, and says which keys.
- `opencore info boot.img`: an image's header, OpenDuet's config, payload, device trees and AVB footer.
- `opencore boot`: other names for the phone in `Product` (`redwood,taro`); a bootloader that does not say whether
  it is unlocked is tried; an image larger than the bootloader's download size is stopped before it is sent.
- More than one phone plugged in is said, with `-s SERIAL` to choose.
- `opencore dump` takes out what an earlier dump made and this one did not.
- validate: a near key name for a misspelt one; paths outside the EFI folder; `PayloadBase` alignment; startup
  commands longer than launchd reads.
- A config.plist, props.json or device tree that cannot be read is said in one line, never a traceback.
- `opencore doctor`: Python 3.12, QEMU, and whether Darwin's loader and kernel are built.
- OpenDuet: a pool allocator (small allocations no longer take a page and a map entry each), merged map entries,
  GOP Blt, GetMemoryMap's statuses as the spec has them, map_take guarded.
- launchd: the prompt said once per command (no keyboard flooded the screen with it); 16 KiB of startup commands;
  the picker ignores a line that is not a number.

## 0.7.2

- An AVB footer on the boot image (`Booter > Fastboot > Avb`), with the phone's own boot image's properties: a Pixel's
  bootloader takes the OS version from there, not from the header, and its stock image has the header's fields empty.
  `opencore dump --root` keeps the stock footer (`DUMP/boot/avb.json`); a stock image put at `DUMP/boot/boot.img` by
  hand does as well.

## 0.7.1

- Boot image headers carry an `os_version` and a command line (`Booter > Fastboot > OsVersion`, `Cmdline`): a
  Pixel's bootloader refused header 3 without them ("boot.img missing cmdline or OS version", a Pixel 4a 5G).
  `opencore build` takes the os_version from the phone's own boot image, else from its Android and security patch.

## 0.7.0

- `--add-board` (and the question in `./opencore`): a phone Darwin has never seen gets its package into the Darwin
  checkout (`tools/device.py add`) and the kernel and loader built again with it, so that they know it.
- Pictures in the README: the boot menu on a phone's screen, and the boot chain.
- Published, with the Arcturus Engine.

## 0.6.0

- Boot images with header 0 to 4: v2's device trees in its dtb section, v3 and v4 with none (ABL takes them from
  `vendor_boot`). The default stays the phone's own header up to 2, else 1, which ABLs of every generation take.
- More Snapdragons named: 8+ Gen 1, 8s Gen 3, 7 Gen 1 and 3, 750G, 690, 695, 680, 670, 710, 636, 835, 820.
- OpenDuet: room for 256 memory and reserved regions; a clear stop when ABL puts it or the device tree where the
  payload goes.
- README short, as OpenCorePkg's; the rest in `Docs/Differences.md`.

## 0.5.0

- **OpenDuet**: OpenCore's own UEFI, written from scratch (`Platform/OpenDuet`), in place of Mu-Silicium. ABL starts
  it as Linux; it reads the memory and reserved regions from the device tree ABL gives every kernel, maps them,
  puts the payload in place, gives the loader the UEFI it needs (memory map, pages, pool, GOP, timer, text, reset)
  and starts Darwin's loader.efi unchanged. Nothing per phone: one image for every Snapdragon.
- Mu-Silicium is gone: `opencore uefi`, the stock UEFI's dump, `--uefi DIR`, BootShim and the FD's numbers.
  `config.plist`'s `UEFI` is now `Driver`, `DeviceTree`, `DeviceTreeFrom`, `PayloadBase`, `Output`.
- `opencore dump --root` reads the stock boot image's device trees (boot, or vendor_boot for v3 and v4), which ABL
  picks the phone's from; the boot image carries them as they are.
- `opencore qemu EFI --duet`: the phone's own boot in QEMU (`-kernel`, as ABL starts it), on the serial port.
- `opencore doctor` checks LLVM.

## 0.4.0

- The boot menu is OpenCore's builtin text menu again, at twice the console font's size: `console_scale=2` in the
  default `boot-args` has the Darwin kernel draw its 8 x 16 font at 16 x 32 (the kernel's console-scale change), so
  the menu, the `OC:` log and the shell are all larger. The block letters are gone.
- `Misc > Boot > Screen` is reckoned at the font's scaled size (67 x 75 on a 1080 x 2400 screen).

## 0.3.0

- The phone's screen as OpenCore's builtin picker: the entries, "OpenCore" and the timeout in large letters (a 5 x 7
  letter, each pixel two console cells: XNU's 8 x 16 font alone is small on a phone), the default in khaki, a
  line under each entry saying what it does; OpenCore's plain text menu where the screen is too small. Then the log as
  OpenCore's (`SS:mmm SS:mmm OC: ...`) and a thin white bar at the bottom, in place of the large banner and green bar.
- `Misc > Boot`: `PickerMode`, `ShowPicker`, `Timeout`, `HideAuxiliary` in place of `Banner` and `BannerColors`.
- Failsafes, as in OpenCore: a missing key takes its failsafe (a warning), a key of the wrong type is an error. A 0.2
  config loads, with warnings.
- `Docs/Configuration.md` as OpenCore's reference manual: numbered sections, each key with Type, Failsafe and
  Description.
- `opencore shell` batches skip the menu. `opencore qemu --until TEXT`, `--no-picker`.

## 0.2.0

- The repository laid out as OpenCorePkg: `Platform/OpenCore` (the commands), `Platform/OpenLaunchd` (the program the
  phone runs), `Library/Oc*Lib`, `Include/Devices.json`, `Utilities/ocvalidate`, `Docs/`.
- The EFI folder as OpenCore's: `EFI/BOOT/BOOTAA64.EFI` and `EFI/OC/` with `config.plist`, `DeviceTree/`, `Kernel/`,
  `RamDisk/`, `Tools/`, `Firmware/`, `UEFI/`, `Darwin/`, `Logs/`. A 0.1 folder is made again by `opencore build`,
  keeping its UEFI files and logs.
- `config.plist` in OpenCore's sections: `Booter`, `DeviceTree`, `Kernel`, `Misc`, `NVRAM` (boot-args under Apple's
  GUID), `PlatformInfo`, `UEFI`. Keys starting with `#` are comments.
- `Misc > Tools`: startup scripts, each enabled or not. `Misc > Debug > ReturnAfter` is used for every boot.
- Validation as ocvalidate: every key and its type, unknown keys warned of; `Utilities/ocvalidate` checks a lone
  `config.plist` or a whole folder. `Docs/Sample.plist` is checked by CI.
- `Docs/Configuration.md` and `Docs/Install.md` written again.
- The test suite is gone from the repository; CI compiles everything, runs the commands that need no phone and
  validates the sample.

## 0.1.0

- Dump over ADB (read only), the profile and checklist, the stock UEFI turned into a Mu-Silicium port's files, the EFI
  folder, validation, `fastboot boot` from RAM, the resident loader and `logdump` logs, OpenCore's launchd with banner
  and progress bar, the phone's shell from the computer, QEMU, MediaTek recognised and drafted.
