# Chenfeng Cellular / MPSS work tracker

Device: Xiaomi 14 Civi (`chenfeng`, SM8635 / `cliffs`), dual physical SIMs inserted, iOS identity iPhone12,1 / 27.2.
Repos (branch `chenfeng`, remote `fork`):
- `xnu-uefi`: `62ce55d` (baseline checkpoint)
- `hakios-xnu-kernel`: `a6cac12f` (full Step 7 pre-auth sequence passes)
- **Uncommitted local edit** in `hakios-xnu-kernel/drivers/board/mpss.c`: `scm()` loop raised from `100` to `(1u << 20)` with `resumes=%u` log.

Status key: `[x]` hardware-proven, `[~]` in code / partial / unverified, `[ ]` not done.

## Current boot-args (`tmp/chenfeng/EFI/OC/config.plist`)

`modem_step=7 modem_share_off=1 modem_ipa_fw=0 modem_ipa=1 soc_mpss_mem=0x8bc00000 soc_mpss_size=0x0cd00000 soc_mpss_dtb_mem=0x98900000 soc_mpss_dtb_size=0x80000 soc_pas_mpss_dtb=0x26`

Latest flashed image on `boot_a`: `tmp/chenfeng/dual-flash.img` SHA-256 `643a760be7644ae5df6ed580a361f0402aba117968fc57cfa7b1066d44f20b6b` (restarts right at `PAS_AUTH_AND_RESET(0x4)`).

## Hardware-verified facts (live Android DT + `dmesg`)

- `remoteproc-mss@04080000` (`qcom,cliffs-modem-pas`, `fw=modem.mdt`, `state=running` on Android)
- `mpss_region`: `0x8bc00000`, size `0x0cd00000` (205 MiB) — exact match to `modem.mdt` LOAD range (38 phdrs, 36 segments, `137,554,756` B)
- `q6_mpss_dtb_region`: `0x98900000`, size `0x00080000` (512 KiB) — exact match to `modem_dtb.b01` (`63,828` B)
- `dsm_partition_1_region`: `0x86b00000`, size `0x03700000` (55 MiB, `nomap`) — clean 32-bit staging area outside all firmware carveouts (`0x86b00000` used for `modem_dtb.mdt`, `0x86b10000` used for `modem.mdt`)
- `ipa_fw_region`: `0x98980000` (64 KiB); `ipa_gsi_region`: `0x98990000` (40 KiB)
- `ipa-base`: `0x03e00000`; `gsi-base`: `0x03e04000` (note: `mpss.c` still has SM7325 defaults `0x01e40000` / `0x01e16000` / `0x01e50000` — safe only while `modem_ipa_fw=0`)
- `rmtfs` buffer default in `mpss.c`: `RMTFS_BUFFER_PA_DEFAULT=0x9c700000` (`0x280000` B, SM7325 CDSP window) — must be overridden via `modem_buffer=...` before enabling `rmtfs` on `chenfeng`
- `smp2p-modem`: `remote-pid=1`, SMEM `435`/`428`, IPCC client `2` sig `2` (GLINK descriptor `478`, our queue `479`)
- `smem`: `0x81d00000`; `cmd_db`: `0x81c60000`; `rsc`: `0x17a20000` (`drv_id=0x30200`, `tcs_offset=0xd00`, **`RPMH_LAYOUT_V3`**); `ipcc`: `0x00406000`; `aoss`: `0x0c300000`
- Supplies & clocks in live Android DT (`remoteproc-mss@04080000`):
  - `cx-supply` (`cx-uV-uA = 0x180` = `384`)
  - **`mx-supply` (`mx-uV-uA = 0x140` = `320`)** — note: `mpss.c:rails()` currently votes `cx.lvl` + `mss.lvl`, NOT `mx.lvl`!
  - `clocks`: `xo` (`<&rpmhcc 0>`)
  - `interconnects`: `rproc_ddr`, `crypto_ddr`
- RPMh rails seen in `cmd_db`:
  - `cx.lvl` at `0x30000`: `0 16 64 128 192 256 320 384 416` (target `384` = index `7`)
  - `mss.lvl` at `0x30060`: `0 56 64 128 192 256 320` (clamped `384` → max `320` = index `6`)
- `PAS_IS_SUPPORTED (0x42000207)`: `0x1` (`adsp`), `0x4` (`modem`), `0x22` (`cdsp_dtb`), `0x24` (`adsp_dtb`), `0x26` (`mpss_dtb`) all return `ret=0, ans=1`; `0x2a` returns `0`.
- Firmware location: `/private/var/darwin/` on persistent `darwin` partition (~167 MB, **never** inside 96 MiB `dual-flash.img`).
- All 4 `modem_dtb.*` SHA-256 checksums verified identical between Android `/vendor/modem_firmware/image/` and Mac `/tmp/fw/`:
  - `modem_dtb.b00`: `518e64ae08529947025520905a36d2b11fec68dbdcb4e9f0e247311f829c4f03` (148 B)
  - `modem_dtb.b01`: `2583a432eafde0d80359061fc082f7a52a61c4c41d0cb211c19225cd093a10bf` (63,828 B, SHA-384 `18074b20d249ebfb` verified inside `b02` and `mdt`)
  - `modem_dtb.b02`: `085a14b3f2740367d3af7c9027eb65a53977090cef2a522f3f9de7db9213eacc` (5,148 B)
  - `modem_dtb.mdt`: `fe4c5801cb8c08cf23bd62245fc1bb8459569e73299ecb15d1015c396c0879f4` (5,296 B)
- Android boot order (`ueventd`): `modem.mdt` → `modem_dtb.mdt` → `modem_dtb.b02` → `modem_dtb.b01` → `modem.b37` → `modem.b01`..`modem.b35` → `remote processor 4080000.remoteproc-mss is now up`.

## TrustZone PAS error codes observed on `chenfeng`

| Code (signed) | Hex | Meaning / Root Cause Proven |
|---|---|---|
| `-3145797` | `0xffcfffbb` | `PAS_INIT_IMAGE` metadata address `> 0x900000000` (`kmem_alloc` at `0x94...`/`0x96...`). Fixed by 32-bit staging (`0x86b00000`/`0x86b10000`). |
| `-3145796` | `0xffcfffbc` | `PAS_AUTH_AND_RESET(0x26)` when `modem_dtb.mdt` was staged *inside* `q6_mpss_dtb_region` (`0x98970000`). |
| `-3145799` | `0xffcfffb9` | Active PAS session replaced by another `PAS_INIT_IMAGE` before `PAS_AUTH_AND_RESET`. Fixed by running `0x26` atomically before `0x4`. |
| `-3145751` | `0xffcfffe9` | Duplicate `PAS_AUTH_AND_RESET(0x26)` call after an earlier failed `auth`. |
| `-3145738` | `0xffcffff6` | `PAS_INIT_IMAGE(0x4)` handed 16,384 zero bytes because Step 5 called `image_forget()` and freed `image.header`. Fixed by reloading `modem.mdt` via `image_file("modem.mdt", ...)`. |

## Tested & eliminated causes for `PAS_AUTH_AND_RESET(0x4)` restart

- [x] `> 0x900000000` physical metadata addresses — fixed with `0x86b00000`/`0x86b10000`.
- [x] Writing to / cache-flushing XPU-locked PAS staging pages (`0x98970000`, `0x988f0000`, `0x86b10000`) — eliminated.
- [x] Overlapping `ipa_fw_region`/`ipa_gsi_region` (`0x98980000`/`0x98990000`) — moved to `dsm_partition_1_region`.
- [x] `modem_dtb` (`0x26`) not authenticated — now returns `ret=0, ans=0`.
- [x] `RPMh` V2 vs V3 register layout — fixed with `darwin_rpmh_send_rsc()` (`RPMH_LAYOUT_V3`).
- [x] `mss.lvl` missing level `384` — clamped to max `320` (index `6`).
- [x] AOP duplicate `modem=on` after failed boot — fixed with `off → on` retry + failure-path `off`.
- [x] `image.header` freed by Step 5 `image_forget()` — fixed by reloading `modem.mdt`.
- [x] `modem_ipa=1` (SMP2P `"ipa" = 1`, clock OFF instead of `3` = ON) — tested on `0980acc7...`, still restarts at `PAS_AUTH_AND_RESET(0x4)`.
- [x] `scm()` `i < 100` resume cap — raised to `(1u << 20)`, tested on `643a760b...`, still restarts at `PAS_AUTH_AND_RESET(0x4)`.

## Remaining candidates for `PAS_AUTH_AND_RESET(0x4)` restart (in priority order)

1. **`mx.lvl` rail missing**: Live `cliffs` DT requires `cx-supply` (`384`) + **`mx-supply` (`320`)**. `mpss.c:rails()` votes `cx.lvl` + `mss.lvl`, never `mx.lvl`.
2. **`scm()` heartbeat / post-SMC trap**: Log progress every 500 resumes inside `PAS_AUTH_AND_RESET(0x4)` and verify whether TrustZone resets mid-SMC or returns `0` and the modem triggers a watchdog/NOC reset.
3. **`interconnects` (`rproc_ddr` + `crypto_ddr`) & `xo` clock**: Neither is currently voted in `mpss.c` before `PAS_AUTH_AND_RESET(0x4)`.
4. **`rmtfs` shared buffer**: Currently skipped (`modem_share_off=1`). If enabling on `chenfeng`, override `modem_buffer` (do not use SM7325 `0x9c700000`).
5. **`ipa_fw`**: Currently skipped (`modem_ipa_fw=0`). `mpss.c` still has SM7325 IPA/GSI register bases (`0x01e40000`/`0x01e16000`/`0x01e50000`), must be updated to `cliffs` (`0x03e00000`/`0x03e04000`, `0x98980000`/`0x98990000`) before enabling.

## MPSS Bring-up Checklist

- [x] **Step 1 (`step_survey`)**: SMEM partition `0x81dfb000` (`0x7c000` B), GLINK items `478`/`479` found.
- [x] **Step 2 (`step_firmware`)**: All 36 `modem.b*` segments (`137,554,756` B) loaded from `/private/var/darwin/`; 4/4 EFS partitions (`modemst1`, `modemst2`, `fsc`, `fsg`) read from UFS.
- [x] **Step 3 (`step_mailbox`)**: AOP mailbox at `0x0c300000` (`0x4d41494c` `"MAIL"`) verified open.
- [x] **Step 4 (`step_header`)**: Deferred to Step 7 when `mpss_dtb_memory != 0` so `0x26` → `0x4` runs cleanly once each.
- [x] **Step 5 (`step_image`)**: 36 segments written + BSS cleared in `0x8bc00000` (~700–1900 ms), read back with **0 words or bytes differing** (`96909b30`).
- [x] **Step 6 (`step_our_item`)**: SMP2P item `428` created at `0x81dff070`, IPA item `497` (`0x9000` B) created, GLINK descriptor at `0x81dfb030` (`96909b30`).
- [x] **Step 7a (`rails`)**: `darwin_rpmh_send_rsc()` (`RPMH_LAYOUT_V3`) + `mss.lvl` clamp (`320`) verified **`RPMh HAS DONE IT after 123–195 us`** (`758744cd`).
- [x] **Step 7b (`AOP load_state`)**: `{class: image, res: load_state, name: modem, val: on}` accepted with `off → on` retry (`a6cac12f`).
- [x] **Step 7c (`modem_dtb` PAS `0x26`)**: Atomic `init(0x86b00000)` → `mem_setup(0x98900000, 0x80000)` → copy `b01` (`wrong=0`) → `auth_and_reset(0x26)` verified **`ret=0, ans=0`** (`18b5ca57`).
- [x] **Step 7d (`modem` PAS `0x4` init + mem_setup)**: `modem.mdt` reloaded (`8320` B), `PAS_INIT_IMAGE(0x4, 0x86b10000)` → `ret=0, ans=0`, `PAS_MEM_SETUP(0x4, 0x8bc00000, 0xcd00000)` → `ret=0, ans=0` (`a6cac12f`).
- [~] **Step 7e (`PAS_AUTH_AND_RESET(0x4)` + modem running)**: Phone restarts right at `smc 0x42000205(0x4, 0, 0)`. Next: check `mx.lvl` + `scm()` heartbeat + `crypto_ddr`/`rproc_ddr` interconnects.
- [ ] **Step 8 (`step_queues`)**: GLINK TX/RX queues initialized.
- [ ] **Step 9 (`step_link`)**: GLINK link up with modem.
- [ ] **Step 10 (`step_qrtr`)**: QRTR IPC up; modem services visible.
- [ ] **Step 11 (`step_nas`)**: QMI NAS/UIM up, dual-SIM detection, carrier registration, signal bars (`kern.darwin.cellular_*`).
- [ ] **Userspace UI**: Verify SIMs / signal bars in iOS Settings & status bar (CommCenter / cellular daemon bridge).
- [ ] **Cellular data (`ipa.c` `en1`)**: Port `cliffs` IPA/GSI base addresses, re-enable `modem_ipa_fw=1`.
- [ ] **Packaging**: Wire modem firmware into userspace image (`mkimage26.py`) so fresh flashes have `/private/var/darwin/modem*` without touching the 96 MiB `dual-flash.img`.

## Key milestone commits (`hakios-xnu-kernel` `fork/chenfeng`)

- `215fb8d1`: Inherit `darwin_board()` IPC/RPMh addresses, `/private/var/darwin/` firmware fallback, `modem_dtb` loader.
- `522f9e40`: 32-bit tail staging passes `PAS_INIT_IMAGE` + `PAS_MEM_SETUP` for Step 4.
- `96909b30`: Move staging outside `mpss_region`; Steps 1–6 pass cleanly (`0` mismatches).
- `758744cd`: Switch to `darwin_rpmh_send_rsc()` (`RPMH_LAYOUT_V3`) + clamp `mss.lvl` to `320`; RPMh + AOP pass in Step 7.
- `18b5ca57`: Atomic `modem_dtb` (`PAS 0x26`) load in Step 7 passes `PAS_AUTH_AND_RESET(0x26) ret=0, ans=0`.
- `a6cac12f`: Reload `modem.mdt` after Step 5 `image_forget()`; full Step 7 pre-auth sequence passes.
