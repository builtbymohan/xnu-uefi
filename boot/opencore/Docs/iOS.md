# Darwin 27 (iOS 27.2) on the phone, from RAM

[По-русски](iOS.ru.md)

The kernel is [hakios-xnu-kernel](https://github.com/oosexgang/hakios-xnu-kernel)'s: Apple's open XNU with the port's
drivers. Darwin's user space is made on your computer from **your own IPSW**: nothing of Apple's is in this repository,
in a kit or in a ZIP, and nothing made of it is to be passed on. Apple's licence allows iOS on Apple's devices only:
what you run, and where, is your decision. `tools/ios/` builds it all on a Mac with the Command Line Tools alone (no
Xcode), or on Linux, and starts it on a phone whose UEFI is Darwin OpenCore's ([TWRP.md](TWRP.md)): nothing is written to
the phone, and a restart brings back what was there.

## Which phones

| Phone | What it gets |
| --- | --- |
| POCO X5 Pro 5G (`redwood`, Snapdragon 778G) | its own package: touch, buttons, every core, the GPU, sound, Bluetooth, camera and modem as the board lists them. The port's authors have seen Darwin 27's home screen on this phone drawn by its GPU. |
| Any other phone with a package in `arch/arm64/boot/dts` | the kernel has its row: the first run (`phone_first`) needs nothing more than the screen the UEFI lit |
| A phone without a package | `opencore dump` and `tools/boards.py new` make one from its device tree ([AddingYourPhone.md](AddingYourPhone.md)); then `build.sh kernel` again |

The cores have to be ARMv8.2 (Snapdragon 845 and newer): Darwin 27's code needs its atomics.

## Once: the computer

```sh
tools/ios/prepare.sh --check
tools/ios/prepare.sh
```

It takes hakios-xnu-kernel at the commit these scripts know, gives its own names darwin's (`tools/ios/darwin-names.py`:
`hakios_board()` is `darwin_board()`; authors, licences and other projects' names stay) and puts `tools/ios/darwin-mac.patch` on it (on a Mac: the
SDK from a directory, `migcom` beside `mig`, the IPSW decrypted without the `ipsw` program, a RAM image under 4 GiB),
the iPhoneOS 16.5 SDK's headers, `ldid`, and on a Mac a case-sensitive volume for the IPSW. GNU bash 5, gawk, 7-Zip
and Python 3.12 with `cryptography`: the head of `prepare.sh` says where from. All of it goes into `~/darwin_kernel`
(`DK`), outside the repository: some 60 GB with the IPSW.

## The build

The IPSW is iPhone 11's of 27.2 (`iPhone12,1_27.2_24B119_Restore.ipsw`, 11 GB, from Apple's server). Then:

```sh
tools/ios/build.sh all ~/darwin_kernel/ipsw/iPhone12,1_27.2_24B119_Restore.ipsw
```

| Step | What it makes | Time on an M1 Pro |
| --- | --- | --- |
| `firmware` | the phone's own firmware, read from its partitions through the UEFI (below) | seconds |
| `kernel` | the kernel, a row for every package of `arch/arm64/boot/dts`, the FocalTech touch firmware in it | 10 minutes, the first time |
| `wifi` | Linux's ath11k driver for the phone's radio (WCN6750, WCN6855), and the kernel again with it in; needs `kernel` first | 403 MB to fetch once, then 2 minutes |
| `unpack IPSW` | the system volume and both cryptexes, decrypted and unpacked | 4 minutes |
| `cache` | the shared cache with its PAC instructions rewritten for cores without them | 1 minute |
| `libs` | the libraries the kernel inserts into SpringBoard and the rest, arm64e | seconds |
| `metal` | the Metal driver the screen is drawn with on the GPU (Mesa's shader compiler is fetched once, its hash checked) | 3 minutes, the first time |
| `small` | the small image `/darwin` and the launchd jobs, the Metal driver in it | seconds |
| `system` | the system image for RAM, 4.0 GB | 10 minutes |
| `identity` | which iPhone Darwin is told it is, from the IPSW's device tree | a second |

## The run

The phone in our UEFI (TWRP's ZIP with `--install`, or `fastboot boot`), the cable in, `adb devices` showing it:

```sh
tools/ios/run.sh check
tools/ios/run.sh system
tools/ios/run.sh run
```

`run.sh` turns the UEFI's port into the loader's fastboot, sends the system image into RAM (two minutes or so), then
the kernel with the small image, and fetches the kernel's log every ten seconds into `~/darwin_kernel/logs`. The first
run is `phone_first`'s: one core, drawn in software, nothing of the phone touched but its screen. Then
`PROFILE=phone_look`, and the board's own arguments alone with `PROFILE=`. `run.sh screen` takes a picture of the
phone's screen while it runs, `run.sh stop` brings the kernel back.

## The phone's own firmware

The touch screen, the GPU, Wi-Fi, Bluetooth and the DSPs run firmware that is the maker's, not ours: `opencore firmware`
(the `firmware` step) reads it straight from the phone's partitions, through this UEFI's loader, read only, with no
Android and no root. It reads super's logical partitions (vendor, odm), ext4, FAT and EROFS, follows `/vendor/firmware`'s
links into the modem's, the Bluetooth and the DSP partitions, and takes what Darwin's drivers ask for: by the board's
features, and by the touch controllers the phone's device tree describes (their vendor, from the node's compatible or
its properties, `goodix,...` and `focaltech,...`, and the file names the node gives). Out of 848 files on the POCO X5
Pro it takes 70: the FocalTech and Goodix touch firmware, Adreno 660's, the WCN6750's Wi-Fi (`wpss`, its board data and
regulatory database) and Bluetooth, the audio DSP's and the vibration motor's. They go to `firmware/BOARD/` of the
kernel's checkout, which git ignores: `touch/` into the kernel, `fw/` into the small image. Never into a kit, a ZIP or a
repository.

```sh
tools/ios/build.sh firmware
tools/ios/build.sh kernel
tools/ios/build.sh wifi
tools/ios/build.sh small redwood
```

A panel that keeps no firmware of its own (the FocalTech FT3680 of some POCO X5 Pro) is sent it by the kernel at every
start: without it the touch screen does not answer.

### Read by the loader itself, at every start

The loader does the same reading on the phone, each time it starts a kernel, so that nothing has to be copied from the
computer. It reads super's logical partitions, ext4, EROFS (LZ4 too), FAT and exFAT with the loader's own read-only
file systems (`arch/arm64/boot/src/volume.h`, tested against real images by `tests/fs/run.sh`), in the slot the phone
runs (misc's boot control block, else the GPT's attributes). It reads the device tree the phone's own firmware gave and works out from it what
the phone has. The same rules run in `opencore firmware`, which prints them:

| What | How the tree says it | What is read |
|------|----------------------|--------------|
| the battery | `qcom,battery-charger` under pmic-glink: the audio DSP measures it. A PMIC fuel gauge (`qpnp-qg`, `fg-gen*`) or MediaTek's gauge needs no file | `adsp.mdt`, `adsp.b*` |
| the GPU | `qcom,adreno-gpu-aNNN`, `qcom,gpu-model` | `aG*_sqe.fw`, `aG*_gmu.bin` (G the generation), the zap shader its node names |
| remote processors | `qcom,firmware-name`, `firmware-name`, `adsp-fw-names` | `NAME.mdt` and its segments (not the modem's, the video core's or a secure VM's) |
| Wi-Fi, Bluetooth | `qcom,wcn*`, `icnss`, `cnss2`; `*-bt` | the board data, the regulatory database, the radio's patch and NVM |
| touch, haptic, amplifier | the maker in the compatible or the properties' prefixes | the files the node names, and the maker's usual ones |
| the panel in use | `msm_drm.dsi_display0=` on `/chosen`'s command line | (named in the log) |

The payload's `firmware` entry (a pattern a line; `run.sh` makes it from the board's package) adds names to what the
tree asks for. What matches goes into the kernel's memory as one pack, which `/chosen/memory-map` names `FirmwarePack`.
The kernel's drivers find their files there when no RAM disk has them (`image.c` of its board drivers), and the touch driver
takes the phone's own FocalTech firmware from there instead of one built into the kernel. For what was found, the
loader adds `adsp=1` (the battery), `gpu=1` (an Adreno 6xx with the microcode the driver knows) and `touchscreen=1`,
each only when the command line does not say it already. `hw=manual` on the command line adds none; `fw=0` reads nothing.
The log says what it found:

```
hardware: battery pmic-glink (the audio DSP's), GPU Adreno642Lv1, Wi-Fi wcn6750, Bluetooth qcom,wcn6750-bt, touch xiaomi,m20-spi, haptic, amplifier, panel m20_42_0d_0b_dsc_vid
```

The screen's light comes from the same reading. `backlight=2` with the panel's own range is added when the command line
names no `backlight=`: the panel in use's DCS light (`qcom,mdss-dsi-bl-pmic-control-type` is `bl_ctrl_dcs`), its least and
its greatest level (the factory's, `qcom,mdss-dsi-factory-bl-max-level`, where there is one: above it is the mode for
sunlight), the byte order and the DSI controller's address. Any other kind of light gets the picture darkened in
software, which works on every panel.

Wi-Fi's calibration is this phone's own: the names `board.dts` gives, else `bdwlan.eXX` for the board id the radio itself
reports, else the only `bd_*.elf` in its partitions. Where there are several and none is named, none is taken, and the
log says so: calibration that is another board's is worse than no Wi-Fi. `tools/boards.py new NAME --soc SOC --dts FILE`
fills in the DSP's memory, the radio's supplies, pins and SMMU stream, and the panel's light from the phone's tree; FILE may be
the compiled tree as the loader gives it (`adb exec-out tree > phone.dtb`), with no `dtc`.

Seen on the POCO X5 Pro (redwood), 18 December 2026, with a small system image that held no firmware of its own: the
loader read 109 files (37 MB) from vendor, modem, bluetooth and dsp; the GPU took its `a660_*` microcode from the pack and
came up; the touch driver took the phone's FocalTech firmware (116448 bytes) and saw fingers; the audio DSP started
from the pack's `adsp.*` and its battery service answered once (charge, voltage, current, temperature, cycles). Later
questions to the battery service went unanswered, so iOS shows no battery yet. The kernel needed one fix for this: the
phone's `adsp.mdt` keeps its hashes right behind the headers, as Linux's `qcom_mdt_read_metadata` takes it.

## What has been seen

On 18 December 2026 the whole build ran on a Mac with the Command Line Tools only: the kernel with redwood's row and
every other package, 27.2's images, the identity. Run on the POCO X5 Pro through this UEFI, the system and the kernel in RAM only: yes.
