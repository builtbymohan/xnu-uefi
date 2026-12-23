# Xiaomi 14 Civi (`chenfeng`)

| | |
| --- | --- |
| Device | Xiaomi 14 Civi (also sold as Civi 4 Pro; `ro.product.device` is `chenfeng`) |
| SoC | Snapdragon 8s Gen 3 (SM8635, cliffs); `soc.dtsi` |
| State | The UEFI (OpenDuet + loader) boots from RAM and answers adb; Darwin has not been started on it yet (2026-12-20) |

Nothing in the procedure writes to the phone's storage. It is started with `fastboot boot` and runs
from RAM; a reboot brings Android back. It needs an unlocked bootloader.

## State

Seen on the phone, 2026-12-20, with a TWRP-generated UEFI image (`fastboot boot`, no kernel):
the HackiOS logo, `adb shell info` (screen 1236 x 2750 at 0xe3940000), `adb shell log` showing the
DWC3 at 0xa600000 on the bus (55 USB steps, DSTS 0x960001) and a computer choosing it. That needed
the cliffs USB clocks (merged upstream in PR #8): the eUSB2 PHY's reference clock switch in the
pineapple TCSRCC must not be touched on this phone — reading 0x1f71118 hangs it until the watchdog
resets it, so it stays as the bootloader left it.

Not seen: any Darwin kernel boot, home screen, touch, buttons, GPU, sound, Wi-Fi, modem. No
feature is listed in `board.dts` yet. `adb shell partitions` in the UEFI said "none found" (the
UFS partition list was empty), so reading the phone's firmware through the UEFI is not yet known
to work on this phone.

| What | Feature / boot argument | State |
| --- | --- | --- |
| UEFI + adb over USB | none | seen working 2026-12-20 |
| Boot to the home screen | none | not tried |
| Touch, buttons, GPU, sound, camera, Wi-Fi, modem | | not tried |

`tools/boards.py status chenfeng` lists every feature with what it still needs.

## Where the values come from

`board.dts` and `soc.dtsi` were started by `tools/boards.py new chenfeng --soc sm8635 --dts` from
the phone's own Android device tree: panel node
`qcom,mdss_dsi_n9_42_02_0a_p2_dsc_cmd` (backlight numbers), PMK8550/PMXR2230 keys and RTC, torch,
mic codec reset, and the SoC block addresses (GCC, dispcc, DSI, TLMM, SPMI arbiter, apps SMMU,
TSENS, EPSS cpufreq, GIC, UFS). The framebuffer address is from the loader on the phone
(`adb shell info`). Guessed, and marked as such in `soc.dtsi`: the platform io window (the
Snapdragon 7-series ports' values) and the display clock offsets (gcc-cliffs.c's probe vote and
the pineapple dispcc's GDSC/AHB offsets; there is no dispcc-cliffs.c in Linux), which is why the
backlight is "soft" for the first run. The device tree itself is never committed.

## What a boot needs besides this package

The kernel from hackios-xnu-kernel built with this package's row, a system image made from the
user's own iPhone12,1 iOS 27.2 IPSW (`tools/ios/`), and the phone's firmware taken from the same
phone. RAM at 0xf0000000 is reserved on this phone (trust_ui_vm_region), so the loader payload
base is 0xd0000000, as the TWRP ZIP already generates. Somebody else with a chenfeng should be
able to reproduce the UEFI+adb state from the main branch alone; a Darwin boot is not yet claimed.

## Notes

- Do not touch the TCSR USB2 reference switch (0x1f40000 + 0x31118) on cliffs: it hangs the phone.
- `partitions: none found` in the UEFI needs investigating before `tools/ios/build.sh firmware`
  can read this phone's firmware through it.

## Dual boot + persistent storage (procedure, 2026-12-20)

Goal: switch OS with no computer. Normal power-on is Android; volume-up + power is the
HackiOS menu (Darwin / verbose / safe / Android / Power off, volume moves, power chooses --
seen working RAM-booted 2026-12-20, `PICKER=10 tools/ios/run.sh run` after rebuilding the
loader for `PAYLOAD_BASE=0xd0000000`; `ShowPicker` in the EFI config alone never reaches a
RAM payload, and the menu is asked for in `run_kernel()`, not `efi_main`).

Pieces, all upstream: `opencore dual EFI` composes stock Android kernel + OpenPick +
OpenDuet/Darwin into the boot partition (Android normal, Darwin where recovery would; stock
boot copied to `Download/Darwin-backup` and verified before, read back after, no slot
switch; refuses if the phone has its own recovery partition or the bootloader does not mark
a normal start). Persistent iOS data is a GPT partition named `darwin`: system image at its
block 0 (`darwin/tools/darwin-write.py` in the kernel tree, identity in
`firmware/chenfeng/darwin.json`), system image may use blocks 0..3145727 (12 GiB,
`write-first`), and var APFS starts at block 3145728 to the end (~188 GiB of a 200 GiB
partition); the old var_store archive slots in 2042368..3145727 are unused while
`var_apfs=1`. Boot arguments for the flash boot:
`root_apfs=ufs_darwin var_apfs=1 ufs_write=1` plus `AllowFlashWrite` in the EFI config;
the EFI payload carries kernel + small image (`RootImage`) + identity + `flashboot.apfs`
(`Resident`), all from `tools/ios/build.sh kernel|wifi|small chenfeng`. The small image
build reads `storage { }` first/last-lba for the var volume size and needs `mkapfs`
(apfsprogs) or var stays in RAM.

Stages, in order, never combined into one paste. The `opencore` commands below run
from the computer over adb with Android booted and rooted (approve the su prompt on
the phone), or on the phone itself; files made on the computer are staged to
`/data/local/tmp` on the phone first. (Before 2026-12-20 evening they were
on-phone-only: run on a Mac they took the Mac for the phone and died on its `su`.)


0. **Read-only check** (Android, root): `opencore parts --json` (userdata disk/first/last,
   free behind it, GPT sector size), `opencore state`, recovery partition present?,
   `androidboot.force_normal_boot=1` in `/proc/device-tree/chosen/bootargs`, slot suffix,
   boot partition size. Nothing is written; the numbers decide the rest.
1. **Stock boot backup, mandatory** (not user data): `opencore backup --target boot`,
   copy `Download/Darwin-backup/*` off the phone, verify sha256 on the computer. Also keep
   the GPT copy stage 2 makes, off the phone. `--i-have-a-copy` is only said after that.
2. **DESTRUCTIVE, separate step**: 200 GiB `darwin` on a 512 GB phone means shrinking
   userdata (stock free room behind it is nowhere near 200 GiB; `opencore parts` alone
   never shrinks). `opencore parts --make darwin --size 204800 --shrink-userdata
   --i-have-a-copy`: one GPT write (backup copy first, both tables, read back), refuses
   unless userdata is the last partition on its disk and keeps >= 16 GiB. **This erases
   Android's data** (filesystem/FBE metadata no longer match). Restart into recovery,
   format data, boot Android once, re-root/re-enable adb. Do not use Android between the
   table write and the format.
3. **Wire the partition**: done 2026-12-20 -- darwin #32 on sda, sector 4096,
   first 76199680, last 128628479 (204800 MiB), userdata 288135 MiB. Type GUID is
   parts' LINUX_DATA `0fc63daf-8483-4772-8e79-3d69d8477de4`; unique GUID is random
   (uuid4 at creation) and must be read from the GPT -- no sgdisk needed: dd LBA
   1..3 of /dev/block/sda over adb root and parse entry 32 (type/unique bytes_le).
   Fill `storage { }` in `board.dts` (values commented there; replace the
   whole commented block as one anchored string -- a line-by-line uncomment
   that replaces the first commented close in the file closes the root node
   early, seen 2026-12-20 as "line 101: nothing but the root node, not 'mic'") and
   `firmware/chenfeng/darwin.json` in the kernel tree
   (`{"lun":0,"partition":32,"first":76199680,"last":128628479,"type":...,
   "unique":...,"node":"/dev/block/sda32"}` -- node from readlink by-name/darwin);
   rebuild kernel + wifi + small (var size follows storage) and the loader;
   RAM-boot once with `ARGS="root_apfs=ufs_darwin var_apfs=1 ufs_write=1"` only
   after stage 4, before that plain RAM boot must still reach the lock screen.
   No `run.sh system` for that run: with `root_apfs=` run.sh puts
   `flashboot.apfs` in the payload as the resident image (md0, small image
   md1) and adds `ufs=2`, exactly the flashed boot, tested from RAM.
   Before any of it: recovery, format data, boot Android once, root + adb back.
4. **Install the system**: full `tools/ios/build.sh system-full` image, under
   3145728 blocks; `DARWIN_BOARD=chenfeng darwin/tools/darwin-write.py check`, then
   `plan IMAGE 0`, then `DARWIN_WRITE=yes ... write IMAGE 0` (read back + sha256).
5. **Flash, separate step**: chenfeng has its own `recovery_a/b` (100 MiB) and its
   bootloader does not mark `androidboot.force_normal_boot=1`, so `opencore dual`
   refuses on both counts -- the flash target is recovery, not boot:
   `opencore backup --target recovery` first (copy off phone), then
   `opencore install EFI --target recovery`. Build the EFI folder with
   kernel/small/identity/flashboot resident, `AllowFlashWrite` on, boot-args as
   above plus `picker=3 pickerkeys=0xc400000,0xc42d000,0xc440000,0x0,0x13,0x18d`.
   The packed image must fit 100 MiB (the RAM UEFI image was 96 MiB; kernel+small+
   identity+flashboot payload is the risk -- check size before install, install
   refuses oversize). Test: normal power-on = Android; volume-up + power = menu;
   Darwin = iOS from flash, no computer; Android entry = reset into Android.
   OrangeFox is replaced by this -- restore puts it back (`opencore restore`).
   **Seen 2026-12-20 evening, twice**: the RAM-format image (header v1, no AVB
   footer) and then the stock-format image (`for_place`: stock header/cmdline/
   os_version, kernel packed as boot's, AVB sealed for `recovery`, `dualboot=1`)
   both dropped ABL straight to fastboot, misc's recovery note never cleared,
   slot marked unbootable; OrangeFox + stock boot flashed back from the backups
   (`fastboot flash recovery_a/boot_a`, `set_active a`) brought Android back.
   The stock recovery is ramdisk-only (GKI, kernel in `boot_a`), so the packed
   image puts OpenDuet in the recovery kernel slot with a dummy ramdisk: if
   this ABL always takes the kernel from boot for a recovery start, OpenDuet
   never runs and Linux finds no init -- the loop seen. AVB enforcement
   (vbmeta flags, chain/hash descriptor for recovery) and the vendor_boot load
   addresses (kernel span vs ramdisk address) are the other open candidates.
   **Do not reflash recovery until `tools/verify-recovery-install.py` has
   compared the backups with `tmp/chenfeng/install.img`** (plus `vbmeta_a` and
   `vendor_boot_a` copies pulled read-only over adb root) and the verdict is
   understood; install now checks the packed image against stock and names
   the GKI reliance before writing.
6. **Restore**: `opencore restore` from Android, or from a computer
   `fastboot flash boot <stock copy>` (slot in use); GPT copy back with
   `opencore parts --restore FILE --i-have-a-copy` (only behind userdata's end) or
   `fastboot flash partition:N FILE`.

   **Boot-partition dual, proven from RAM 2026-12-20 night, flash next.** The
   recovery verdict (`tools/verify-recovery-install.py` on the backups): stock
   recovery ramdisk-only 64.4 MiB (GKI), stock boot v4 kernel 33.8 MiB plain
   (`image_size` 34.4 MiB), ramdisk none, AVB footer signed algorithm 1; vbmeta
   verification enabled, no recovery descriptor; vendor_boot kernel room
   16 MiB to the ramdisk address, which stock's own kernel already overruns, so
   ABL places the ramdisk by `image_size`. The pair in `boot_a` (OpenPick slot
   2 MiB + Android 33.8 MiB + OpenDuet/payload 61 MiB) is 99 MiB plain in a
   96 MiB partition, so `opencore dual EFI --boot <stock boot copy> -o dual.img`
   composes header v4 offline and gzips the pair. RAM tries proved both sides:
   `darwin.pick=android` starts Android whole (ABL inflates gzip, vendor
   ramdisk clear of the 97 MiB span), `darwin.pick=darwin` reaches the picker
   and iOS from the `darwin` partition (lock screen; first boot slow, var
   creation). The switch signal is built: `--arg darwin.keys=1` composes
   OpenPick config v2 with `pickerkeys=`; OpenPick reads the SPMI keys itself
   for 2.5 s after ABL starts it -- volume up held once the logo is up (so ABL
   has chosen a normal start; volume up + power from off still goes to
   OrangeFox) starts Darwin's picker, volume down or no key starts Android.
   The flashed image carries no `darwin.pick=`; `tools/verify-dual-install.py
   --flash` refuses a pick baked in or no key signal.
   **Solved 2026-12-20 night:** Do **not** run `fastboot --disable-verity
   --disable-verification flash vbmeta_a` on `chenfeng`. Rewriting `vbmeta_a`
   broke its OEM signature and caused ABL's `LoadImageAndAuth` to fail with
   `Invalid Parameter` — even for `fastboot boot` of a known-good RAM image
   (`dual-android.img`) — which dropped both Android and GKI recovery straight
   to fastboot and set `slot-unbootable:a: yes`. Restoring plain stock
   `vbmeta_a` and `vbmeta_system_a` (`flags=0`, no disable flags) immediately
   fixed `fastboot boot` AND booted the flashed `boot_a` dual image into
   Android; `OcDualLib.compose` was also fixed to align `darwin_at` past
   Android's `image_size` (0x2270000 -> 0x2600000, clearing Android's BSS,
   83.2 MiB plain total). Flash procedure:
   `fastboot flash boot_a tmp/chenfeng/dual-flash.img` (keep `vbmeta_a` and
   `vbmeta_system_a` stock), `fastboot set_active a`, `fastboot reboot`.
   Restore: `fastboot flash boot_a <stock boot_a backup>`, `fastboot set_active a`
   (and stock `vbmeta_a`/`vbmeta_system_a` backups if ever touched); slot `_b`
   stays stock throughout (`fastboot set_active b`). On-phone `opencore dual`
   still refuses chenfeng (recovery partition present, no force-normal mark) --
   that refusal is the guard, do not bypass it to flash; the offline image +
   verify + fastboot is the path.
