# Chenfeng dual boot: Android + iOS by dividing userdata

Device: Xiaomi 14 Civi (`chenfeng`, SM8635, 512 GB).

This is how dual boot works on this phone: Android keeps its own system and
userdata, iOS/Darwin gets its own physical partition carved out of the space
that was Android userdata, and one patched `boot_a` image contains both the
stock Android kernel and the Darwin/OpenDuet payload behind a boot menu.

## The idea in one picture

```text
UFS (sda)
├── sda30  super      Android dynamic partitions (system, product, odm,
│                     mi_ext, system_dlkm, ...) — untouched
├── sda31  userdata   Android /data — Android apps and files live here
└── sda32  darwin     200 GiB — iOS system + iOS data, persistent
    ├── first 12 GiB  iOS root APFS (root_apfs=ufs_darwin)
    └── rest (~188 GiB) iOS Data APFS volume (var_apfs=1, from block
                        3145728 = 12 GiB into darwin, UFS_VAR_FIRST)

boot_a (96 MiB, the only boot partition changed)
└── OpenPick in front → boot menu → Android kernel (stock, byte for byte)
                                  or OpenDuet UEFI → Darwin kernel → iOS
vbmeta / vbmeta_system / vendor_boot / recovery: stock, untouched
```

Key points:

- The split is at the **physical GPT level**, not inside Android dynamic
  partitions. `super` (sda30) still holds Android's dynamic partitions exactly
  as stock. What was divided is the old userdata space: Android kept
  `userdata` (sda31) and the remainder became a new physical partition,
  `darwin` (sda32, 200 GiB).
- Because iOS lives on its own partition, it is **persistent**: iOS root and
  the iOS Data volume survive reboots, Android use, and boot-image updates.
  Nothing is loaded into RAM as the system, and Android `/data` is never
  touched by iOS.
- Inside `darwin`, the first 12 GiB is the iOS root APFS image
  (`root_apfs=ufs_darwin` in boot-args) and everything after block 3145728
  (12 GiB offset) is the writable iOS Data APFS container
  (`var_apfs=1 ufs_write=1`). The kernel confines flash writes to that data
  window.
- **Stock vbmeta is untouched.** Rewriting vbmeta broke ABL authentication
  during bring-up, so the design never modifies vbmeta, vbmeta_system,
  vendor_boot, or recovery. Only `boot_a` is replaced.

## How the boot image works

The dual image is composed from the **stock** `boot_a` backup plus the EFI
tree in `tmp/chenfeng/EFI`:

- OpenPick sits in front of the stock Android kernel. The Android kernel
  inside the composed image is the stock kernel byte for byte.
- Behind it sits the OpenDuet UEFI with the Darwin payload (kernel, ramdisk,
  board data, config).
- `darwin.keys=menu` selects **boot-menu-only** behaviour: on every reboot
  the menu appears and you choose **Android** or **iOS/Darwin** there.
  Volume-up does nothing; there is no key-combo shortcut.
- The menu choice is passed through a marker in the PMK8550 SDAM
  (`sdam@7100[0x7e]=0xA5` requests Android), so picking Android boots the
  stock kernel cleanly and picking iOS starts OpenDuet → Darwin.

Compose command (run from `~/Desktop/xnu-uefi` on the Mac):

```sh
bash tools/opencore.sh dual tmp/chenfeng/EFI \
  --arg darwin.keys=menu \
  --boot workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-676ca3f3428a.img \
  -o tmp/chenfeng/dual-flash.img
```

Every path above is real; there are no placeholders to fill in. The stock
boot image is the one backup kept in GitHub (commit `291627b`), because it is
the only backup file required to build the dual image. Recovery, vendor_boot,
vbmeta and GPT backups stay local in `workspace-files/chenfeng-backup/` and
are gitignored.

Before flashing a newly composed image, it can be checked read-only against
the stock backup:

```sh
python3 tools/verify-dual-install.py \
  --boot workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-676ca3f3428a.img \
  --dual tmp/chenfeng/dual-flash.img
```

This verifies the header is unchanged, OpenPick is present, the Android
kernel is identical to stock, the Darwin payload is OpenDuet, and the image
fits the 96 MiB `boot_a` partition.

## Patching a new Android `boot.img` (ROM / OS update)

The dual-boot patcher, verifier, and updater scripts are already in this repo — no extra script is needed:

- **Patcher / composer:** `tools/opencore.sh dual` (wraps `boot/opencore/opencore dual`)
- **Verifier (read-only):** `tools/verify-dual-install.py`
- **Updater (adb root flash + auto-reboot):** `tools/update-dual.sh`

Whenever you install a new Android OS/ROM update and have its `boot.img`:

1. **Back up and keep the new stock `boot.img`** so you can always revert Android to stock (and make sure your staged Darwin files in `tmp/chenfeng/EFI/OC/{Darwin,Kernel}/` are up to date — `root.apfs` in both `Darwin/` and `Kernel/`, plus `identity.bin`, `resident.apfs`, and `Kernel/kernel`).
   - Only `boot.img` is patched. Leave `init_boot.img` (including KernelSU/Magisk if patched there), `vbmeta.img`, `vbmeta_system.img`, `vendor_boot.img`, and `recovery.img` untouched.
2. **Compose the dual-boot image** (run from `~/Desktop/xnu-uefi`):

   ```sh
   BOOT_IMG="/path/to/new/images/boot.img"
   OUT_IMG="tmp/chenfeng/dual-flash.img"

   bash tools/opencore.sh dual tmp/chenfeng/EFI \
     --boot "$BOOT_IMG" \
     --arg darwin.keys=menu \
     -o "$OUT_IMG"
   ```

   (`boot/opencore/opencore dual ...` works identically.)
3. **Verify read-only before flashing:**

   ```sh
   python3 tools/verify-dual-install.py \
     --boot "$BOOT_IMG" \
     --dual "$OUT_IMG" \
     --vbmeta "/path/to/new/images/vbmeta.img" \
     --vendor-boot "/path/to/new/images/vendor_boot.img" \
     --flash
   ```

   Confirm exit code `0`, `Android kernel: identical to stock`, `OpenPick v3` present with `Darwin at 0x2600000` (clearing Android's BSS), and size `<= 96 MiB` (`100663296` bytes). The AVB/vbmeta `VERDICT:` lines are expected on `chenfeng` — keep stock `vbmeta`/`vbmeta_system` untouched.
4. **Flash `boot_a`** (pick one):
   - **Via fastboot** (no root needed):

     ```sh
     fastboot flash boot_a tmp/chenfeng/dual-flash.img
     fastboot set_active a
     fastboot reboot
     ```
   - **Via Android adb with root (`su`)** — backs up current `boot_a`, checks SHA-256 before and after (auto-restores on mismatch), and reboots automatically:

     ```sh
     bash tools/update-dual.sh tmp/chenfeng/dual-flash.img
     ```
   - **Rollback to stock Android for that OS:**

     ```sh
     fastboot flash boot_a "$BOOT_IMG"
     ```

## Flashing an update

Flashing only ever rewrites `boot_a`; the `darwin` partition (iOS system and
data) and Android userdata are not touched, so updates are safe to repeat.

1. Boot the phone into **Android** (choose Android in the boot menu), with
   USB debugging and root (`su`) available over adb.
2. From `~/Desktop/xnu-uefi` on the Mac:

   ```sh
   bash tools/update-dual.sh tmp/chenfeng/dual-flash.img
   ```

   `tools/update-dual.sh` backs up the current `boot_a` to
   `/data/local/tmp/boot_a-prev.img` on the phone, pushes the new image,
   verifies its SHA-256 on the phone before writing, writes `boot_a`,
   verifies the SHA-256 again in place (auto-restoring the previous `boot_a`
   on mismatch), and reboots. It refuses images larger than 100663296 bytes
   (the 96 MiB `boot_a`).
3. At the boot menu, choose **iOS/Darwin** to boot iOS or **Android** to boot
   Android. That menu choice is the whole dual-boot switch.

## Backups and safety rules

- **Always keep the stock `boot_a` backup**:
  `workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-676ca3f3428a.img`
  (also in GitHub, the only backup file tracked there). It is both the input
  to every compose and the restore path: flashing it back to `boot_a`
  returns the phone to stock Android booting.
- Recovery, vendor_boot, vbmeta and GPT backups exist locally under
  `workspace-files/chenfeng-backup/`; they are not needed to build or flash
  the dual image and are not in GitHub.
- Never flash protected partitions, and never write vbmeta — stock vbmeta
  staying untouched is what keeps ABL accepting the boot image.
- Never repartition casually: `userdata` (sda31) and `darwin` (sda32) hold
  live Android and iOS data. Resizing either destroys the data on it. The
  one-time division of userdata space into `userdata` + `darwin` is already
  done on this phone; day-to-day work never repartitions.
- A GitLab/GitHub push is not a deploy: the phone only changes when
  `tools/update-dual.sh` flashes a composed image from Android.
- Do not share the phone `dump/` folder publicly; it contains serial
  numbers. `REPORT.md` is the safe file to share.

## Why this design

- **Android stays stock**: dynamic partitions, userdata, vbmeta, recovery
  and vendor_boot are untouched, so Android remains a normal, working phone
  and the fallback if iOS breaks.
- **iOS is persistent**: root + Data on `darwin` means settings, Wi-Fi,
  apps and files survive reboots — it behaves like an installed OS, not a
  RAM-boot demo.
- **One partition to update**: all iteration (kernel, drivers, config)
  ships by recomposing and reflashing only the 96 MiB `boot_a`, verified by
  SHA-256 before and after the write, with automatic restore on mismatch.
- **Menu-only selection** (`darwin.keys=menu`) is explicit and reliable:
  every reboot asks, volume-up does nothing, and neither OS can be entered
  by accident.
