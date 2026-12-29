# Xiaomi 14 Civi (`chenfeng`) — Daily-Driver iOS Progress Tracker

- **Device:** Xiaomi 14 Civi (`chenfeng`, SM8635 / `cliffs`)
- **GPU:** Adreno 735 (`0x43030b00`, `gen7-11-0`)
- **Panel:** `1236x2750` (`n9_42_02_0a_p2_dsc_cmd`)
- **OS:** iOS 27.2 (`24B119`)
- **Kernel repo (`hakios-xnu-kernel`, `fork/chenfeng`):** `38b80690` (GMEM `fbRead` `CACHE_CLEAN` + `WAIT_MEM_WRITES` ordering fix; **never built into an image** — `tmp/chenfeng/EFI/OC/Kernel/kernel` was still the Dec-27 `d07be418` build when the `277df623` image was staged)
- **Loader repo (`xnu-uefi`, `fork/chenfeng`):** `4e54ee5`
- **Flashed `boot_a` SHA-256 (2026-12-30):** `0d7c9d9e5c7232602b0349f94219724a1f399019ddf0009346b7b87c8140af53` (`LRZ=1` default, `SCANOUT_SLOTS=12`, `@synchronized(self)` shadow fix, `left_ftch=0/right_ftch=0`; **`100%` direct scanout `102/102`, `229/229`, `121/121`, `74/74`, `51/51` at `14–15 µs`, `0` underruns, `0` recoveries**). `WidgetRenderer_Default` cutout pinned to exact **`88 px` (`44 pt`) end caps with missing center strip** (wide `88|536|88`, small `88|157|88`); `metal_not=WidgetRenderer_Default` currently removed in `config.plist` during investigation.
- **Flashed `boot_a` SHA-256 (prev 2026-12-30):** `c11ee93c906276767e053e0eaf2f45110bfe50370c268caa9a6fb7bbee564c99` (`SCANOUT_SLOTS=12` + strict `PurpleGfxMem` filter: **`100%` direct scanout `329/329`, `102/102`×6 at `12–17 µs`, `0` underruns, `0` shake**; LRZ end-to-end with `LRZ_DIR_LE=1`/`LRZ_DIR_GE=2` + `0x8113=DEPTH6_32`: `gputest` `43/45` `0` diffs, `GREATER` overdraw **`+31.8%` fps bit-exact**).
- **Flashed `boot_a` SHA-256 (prev 2026-12-30):** `bad33db1a4749ed23553c3a9e592d65810fe4d2585650d98b574e808f9e9bea8` (`gen71100_*` fw restored, double-tap to wake LIVE-VERIFIED, `dcs_sleep` opt-in wired, `inject_backlight.c` native idle timer enabled; `Gen7 IFPC enabled`, `1100 MHz`, `bw=3`, `54/54` zero-copy scanout, `0` underruns, wallpapers back).
- **LRZ early-Z pass/per-draw state wired (2026-12-30):** `RenderPass::lrzGpuAddress` + `render::Options::lrzEnable` in `graphics/arcturus` (`render.hpp`/`render.cpp`/`render_test.cpp`), host tests **`324/325` PASS** (1 pre-existing); runtime buffer alloc + `metal_lrz=1` live test pending.
- **Flashed `boot_a` SHA-256 (profiled 2026-12-28 23:06–23:09):** `f9989fa30344824b5771dbb7905c9de868cdd1476fbe548fb8c3888ad78821ff` = pre-fix kernel, `metal_gmem=0`
- **Staged but unflashed `tmp/chenfeng/dual-flash.img`:** `277df6233038e6fe5d1082ef827f4c11981ac5c6266903fee5c8f288053754aa` (Dec-27 kernel + refreshed `root.apfs` only — not a fix build)
- **Current `boot-args` highlights:** `metal=1 metal_gmem=0 metal_gmem_off=4096 modem_step=11 modem_ipa_fw=0 modem_gps_only=1 modem_keep=1 gov_frame_pct=50 gov_hint_pct=75`

**Legend:** `[x]` Done · `[~]` In Progress / Partial · `[ ]` Not Done

---

- **Current Top Blockers (Live Measured 2026-12-28):**
  - **Battery drain:** `battmgr` shows `893 mA @ 3.904 V` (**~3.5 W**) while USB supplies only `359 mA @ 4.671 V` (~1.7 W).
  - **Thermal throttling during UI transitions:** SoC hits **`76.9 °C`** (`hottest 769`), throttling Cluster 0 `2016 → 1017 MHz`, Cluster 1 `2707 → 1593 MHz`, Cluster 2 `2918 → 1651 MHz`.
  - **Frame times (`dmesg`):**
    - Home Screen / scrolling: **`59.8–60.4 fps`**, longest `21–24 ms`, `0` frames > 34 ms.
    - Control Center / Lock Screen / menus: **`23.9–36.0 fps`**, longest **`89 ms`**, `15–21` frames > 34 ms.
  - **Massive background CPU burn in just 7 min uptime (`416` PIDs spawned):**
    - `SpringBoard`: **`1:08.22`** CPU time
    - `/sbin/launchd.darwin`: **`1:01.59`** CPU time (daemon crash/respawn storm: `mobileactivationd`, `spaceattributiond`, etc.)
    - `backboardd`: **`0:40.59`** CPU time
    - `logd`: **`0:24.50`** CPU time

- **Baseline profile of the flashed pre-fix build (`metal_gmem=0`), 2026-12-28 23:06–23:09** — live kernel log captured over loader adb (`logs/baseline-gmem0/full.log`, parsed by `logs/bursts.py`), gestures in 10 bursts across kernel t=33–182 s:
  - **Continuous gestures** (home-screen swipes, in-app scrolling; bursts of 14–27 s): median `54.2–59.5 fps`, but every burst still has `27–148` frames over 20 ms and up to `64` frames over 34 ms, longest `83–89 ms`. The earlier "0 frames > 34 ms" reading was optimistic.
  - **Discrete transitions** (lock/unlock, Control Center, CC submenus; bursts of 1–4 s): median `12.7–41.9 fps`, longest `49–89 ms`, and frames over 34 ms ≈ *all* frames in the burst (`29/29`, `42/43`, `33/33`, `6/6`).
  - **The wait is the GPU, not the display driver.** The framebuffer's 5 s summaries split the frame budget: bad windows show `4894 µs each in the driver, after 30612 µs waiting for the GPU` (11 fps, 29 swaps waited) and `3032 µs driver / 26749 µs GPU` (13 fps, 38 swaps waited); smooth windows show `4915 µs driver / 1294 µs GPU` at 58 fps. So transition lag is GPU submission/`fbRead`-barrier bound — the `metal_gmem=0` full-`passStart` + sysmem barrier path, exactly what `38b80690` targets.
  - **Thermals during the run:** peak `88.4 °C`; `80.8 °C` with real throttling (cluster 1 `2188 → 1056 MHz`, cluster 2 `2304 → 1094 MHz`); milder `c1 2803 → 2707`, `c2 3014 → 2918` in four bursts.
  - **Two instrumentation gaps found:** `tl: h` reports `gpu 0` (the GPU OPP is not visible through the thermal line, so the "does the GPU drop to its lowest OPP at idle" item has no reader yet), and `tl: k ... parked now` confirms small cores park at idle (relevant to transition ramp).
  - App-launch window also shows surface allocation cost: `5 big surfaces made, 1985 µs each: 1665 µs getting the memory`.
- **Test image built 2026-12-28 23:17:** `tmp/chenfeng/dual-flash.img` = `add2bce7ce0784470b64aaed862674f2805774b78bf7d2596f71d1b7a6721d54`, kernel `38b80690` (21,737,424 bytes) with **`metal_gmem=1`**, everything else identical to the baseline config — a one-variable test of the GMEM cache-clean ordering fix.
- **`metal_gmem=1` + `38b80690` test run (flashed 23:18, `logs/test-gmem1/full.log`, 27 bursts): the fix did NOT hold, and GMEM is not faster.**
  - **Glitches returned:** Lock Screen shows a band of dashed artifacts across the wallpaper; Home Screen and Widgets-page widgets render **intermittently blank** (whole rounded-rect placeholders empty, sometimes filled). Control Center looked clean in stills.
  - **No speed win:** transition bursts still `28.1–33.5 fps` with frames over 34 ms ≈ all frames (`33/33`, `31/31`, `28/34`); GPU-wait in bad windows still `29.7–31.4 ms` per frame (baseline was `26.7–30.6 ms`). Some continuous bursts got *worse* than baseline (burst 5: `40.5 fps`, `405` frames over 34 ms vs baseline burst 3 `56.7 fps`, `24`).
  - **Thermals worse:** `89.6 °C` with throttling (c1 `1708 → 1056 MHz`, c2 `3014 → 2918 MHz`).
  - **Reframed root cause:** the ~30 ms GPU wait per transition frame is present in *both* sysmem and GMEM configs, so it is not the sysmem `fbRead` barrier alone — it needs per-pass GPU attribution (`gpu_log=1` `tl: Q/q`) on the clean config.
  - **Live bisect available without reflash:** `hm_gmem_off()` re-reads `/private/var/tmp/darwin-gmem-off` every ~128 command buffers (ArcturusEngineCA.m:8173); bits documented at ArcturusEngineCA.m:8130-8144. Flashed value is `4096`; candidate bits for the blank-tile class: `524288` (tiles without primitives not loaded/stored), `1024` (wait-for-idle before `CACHE_INVALIDATE`), `65536` (GMEM shared across a pass's attachments), `16384` (fetching-draw ordering). Helper: `logs/bisect-gmem.sh IP VALUE...`.
- **Live bisect result (2026-12-28, over SSH, no reflash): the blank-on-scroll widget glitch is NOT reachable by any `metal_gmem_off` bit.** Tried, each judged by lock/unlock ×3 + widgets-page scroll: `528384` (4096|524288) still blank; `5120` (4096|1024) widgets correct after lock/unlock but scroll still blanks them; `67112960` (4096|kGmemNoStatics) a **no-op** — statics are off by default (`hm_statics_on()` needs `/private/var/tmp/arcturus-engine-statics` to exist, ArcturusEngineCA.m:7207), so bit 26 was already set; `2165052416` (4096|1024|262144|16777216|524288|1<<31, every "keep content" bit at once) **still blanks on scroll**, lock/unlock fixes. Conclusion: a GMEM-path bug below the bitmask (binning/visibility or CCU resolve of multi-pass widget renders); GMEM also showed no speed win, so it is off the critical path.
- **Pivot (2026-12-28):** image `6b10a830bf92d51068c91d1e64b458dd0bd1221e342a0c34742f004bac0b5659` = kernel `38b80690` + `metal_gmem=0` (known clean) + `gpulog=1 gpu_log=1 touch_lat=1` for per-pass GPU attribution of the ~30 ms transition wait (boot-args 765 chars, 799 with the loader's base, under the 1024 cap). Runtime override file reset to `4096` on the phone (`rm` does not exist in its shell; writing the boot-arg value is the equivalent).

1. **High battery drain**
   - Idle thermals improved from ~69–70 °C to ~50.9–55.6 °C (`a5dfd411` + `gov_frame_pct=50 gov_hint_pct=75`), but battery drain is still too high for daily use.
   - Major contributors to investigate:
     - `rproc_ddr` (`MC0=0x3fff`, `ACV=1`) + `xo.lvl=3` stay voted on permanently while `modem_keep=1` is active.
     - GPU stays in sysmem (`metal_gmem=0`) with full `passStart` static state reload on every render pass (`batchQuick=false`, `ccuCntl=true`).
     - GPU clock behavior / idle gating (`adreno_speed=3`, 850 MHz peak observed in `dmesg`).
     - `mobileactivationd` crash loop burning CPU cycles in background (intentionally unpatched on 27.2 in `inject_mad.c`).
     - Deep sleep / suspend-to-idle / screen-off power draw not yet implemented or tuned.
2. **UI lag on transitions (scrolling & Home Screen page swipes are smooth)**
   - **Laggy:** locking, unlocking, opening an app, opening Control Center, opening Wi-Fi or any submenu from Control Center.
   - **Smooth:** scrolling inside opened apps, swiping Home Screen pages.
   - Likely root causes:
     - `metal_gmem=0` disables both tiled GMEM **and** `batchQuick`, forcing every single render pass (including heavy glass/blur Control Center & lock/unlock passes) to run full `passStart` (`HLSQ_INVALIDATE_CMD`, `kStaticStateA735`, `CP_SET_DRAW_STATE`, zeroing 32 `VFD_FETCH` regs, `BORDER_COLOR_BASE_ADDR`, `WFI`, `RB_CCU_CNTL`/`RB_CCU_CNTL2`) and sysmem `fbRead` barriers (`PC_CCU_FLUSH_COLOR_TS` + `PC_CCU_RESOLVE_TS` + `WFI` + invalidate).
     - Missing A735 root-cause fix for the `gmem || batchQuick` Lock Screen/CC glitch (fixing the exact missing state/cache invariant will allow re-enabling `batchQuick=true` and/or `metal_gmem=1` without glitches).
     - Shader/pipeline compilation stalls or uncached pipelines on first open of Control Center / submenus / apps.
     - CPU frequency ramp / small-core parking hysteresis (`gov_frame_pct=50 gov_hint_pct=75`, `tl: k` parks small cores aggressively during idle→burst transitions).

---

## 1. Bootloader, Dual-Boot & Flashing

- [x] Boot iOS 27.2 reliably on `chenfeng` (`UEFI000001` USB ADB active)
- [x] Dual-boot Android & Darwin menu via `PMK8550 sdam@7100[0x7e]=0xA5` (`4e54ee5`, `--arg darwin.keys=menu`)
- [x] Fast repack & flash workflow (`tools/opencore.sh dual` + `tools/update-dual.sh` from Android)
- [x] `boot-args` kept under 800 chars (currently `773` chars, `807` with the loader's base)
- [ ] Pre-flight automated `boot-args` length & hash verification in repack script
- [ ] Recoverable/safe fallback on failed boot without manual key juggling
- [ ] **Stage every build output into the EFI tree before composing.** `opencore dual` reads only `tmp/chenfeng/EFI`, so an unstaged build silently ships the previous image. The map: `$XNU_SRC/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837` → `OC/Kernel/kernel` (the copy `GPU-TESTING.md:39` documents), and `$IOS/root26-darwin.apfs` → `OC/Darwin/root.apfs`, which is what carries `ArcturusEngine.bundle` — every `graphics/arcturus` change lives there (6 `ArcturusEngine` strings in it, 0 in `OC/RamDisk/root.img`), built by `tools/ios/build.sh metal` and packaged by `tools/ios/build.sh small chenfeng`. Cost of missing it: the images flashed on 28–29.12 ran the 27.12 kernel, so `38b80690`'s `CACHE_CLEAN` fbRead fix was never on the phone and the "`38b80690` + `metal_gmem=1` still flickers" verdict is void.
- [ ] `tools/ios/build.sh metal` needs `DARWIN_SDK` exported: `darwin/userland/env.sh` sets it from `xcrun` on macOS but exports only `SDK`, so `graphics/arcturus/tools/mk-mesa.sh` recomputes it from the absent `$THEOS/sdks` (`darwin-renoir/` is not in this workspace) and the target dies with exit 1 and no output through its `tail -3`. Working invocation: `DARWIN_SDK=$DK/sdks/iPhoneOS16.5.sdk tools/ios/build.sh metal`.

---

## 2. Kernel, Storage & Memory

- [x] 8-core CPU bring-up (`cpus=8`, `cpufreq=1`)
- [x] UFS storage read/write (`root_apfs=ufs_darwin var_apfs=1 ufs_write=1 ufs=2`)
- [x] Eliminated `OpenDuet: UFS` 10 s timeout / `ufs_dead = 1` / `/private/var` `disk I/O error` (`13c3f661`, tuned in `a5dfd411`)
- [x] DDR RPMh scaling (`ddr=1`)
- [x] `rmtfs` buffer moved off dynamic Android CMA (`0xd3400000`) to `no-map` `cdsp_region@99900000` (`2ae4f22b`)
- [x] Wi-Fi SSH access (`root@10.100.192.162`, `id_phone`)
- [ ] Verify whether `rproc_ddr` can be lowered safely without triggering `OpenDuet: UFS` timeouts
- [ ] Fix `CoreData: error: sqlite3_snapshot_recover failed with 5` seen on boot in `dmesg`
- [ ] Investigate `PressCountDoublePressTimeout` / `LongPressTimeout` / `DoubleTapTimeout` missing input properties

---

## 3. GPU, Metal (`ArcturusEngine`) & UI Smoothness

### Working / Done
- [x] Adreno 735 (`0x43030b00`, `gen7-11-0`) bring-up, SMMU, GMU FW load, GPU recovery (`gpu_recover=1`)
- [x] Compute SSBO lowering (`ldg`/`stg`/`atomic.g`) & `privateMemory` for 6 SP cores (`ada6ad7c`, `754b1832`)
- [x] Software-recorded `IndirectCommandBuffer` & indirect compute replay (`83be6df0`, `132632f4`)
- [x] `gputest`: `43 / 45 PASS` (`GPUTEST_DONE`, including `glass_backdrop_light`, `msaa4_resolve`, `safari_layer_tree`, `fence_shared_event`, `indirect_command_buffer`)
- [x] A7xx remapped HLSQ offsets in `programRegister()` (`d6a3acc9`)
- [x] A7xx 4-word `eventTimestamp` for `PC_CCU_RESOLVE_TS` in sysmem `fbRead` barrier (`5d636ed1`)
- [x] Fixed `gmemShare()` A735 `uint32_t` underflow (`0x174000` top vs A642L's `0x74000`) (`d07be418`)
- [x] Added A735 CCU flush/invalidate barriers on GMEM entry & exit (`d07be418`)
- [x] A7xx `CACHE_CLEAN` + `CP_WAIT_MEM_WRITES` before `CACHE_INVALIDATE7` (`38b80690`, ref `UniXNU/NativeMetal`)
- [x] A7xx `CCU_RESOLVE_CLEAN` in GMEM `fbRead` barrier (`38b80690`, ref `UniXNU/NativeMetal`)
- [x] A7xx `SP_UPDATE_CNTL` (`0xab1f`) full 8-bit bindless invalidate mask (`0x01fffeffu` vs A6xx `0x000fffff`)
- [x] A7xx `SP_PERFCTR_SHADER_MASK` (`0xae0f = 0x3f`) and `TPL1_BICUBIC_WEIGHTS_TABLE[0..4]` (`0xb608..0xb60c`) in `kStaticStateA735`
- [x] A7xx `GRAS_SC_CNTL` uses `FLUSH_PER_OVERLAP` in GMEM (vs `FLUSH_PER_OVERLAP_AND_OVERWRITE` in sysmem)
- [x] **Fixed Lock Screen & Control Center flickering/tears** — now **verified clean with `metal_gmem=1` ON** under `77392c4a` (`GPUCALL ok:true` fence `1303+`, `gputest`: `GPUTEST_DONE`, no new issues)
- [x] **Live GPU clock control & automatic GPU DVFS (`adreno.c`, 2026-12-29)** — GMU `HFI_GX_BW_PERF_VOTE` (`kern.darwin.gpu_speed` R/W, `kern.darwin.gpu_mhz` R/O) + zero-poll `thread_call_t` idle downclock (`kern.darwin.gpu_dvfs=1`, `kern.darwin.gpu_idle_ms=150`). Verified live on `chenfeng` (`56863545979a...`): transitions `220 MHz ↔ 850 MHz` on idle/submit, `gputest`: `GPUTEST_DONE`, 0 hangs/SMMU faults, thermal `61.4 C` (vs `64.2–67.0 C` locked at `850 MHz`).
- [x] **Hardware GMEM binning (`metal_gmem_binning=1`, 2026-12-29)** — verified live (`fba21e30c128...`): `gputest` `GPUTEST_DONE` (per-CB GPU times dropped to `63–210 µs`), heavy burst FPS `34–58.8 fps`, thermals **`56.6–57.4 C`**, 0 hangs/SMMU faults/binning fallbacks, **no new glitches or flickering**.
- [x] **UBWC enabled (`metal_noubwc` removed, 2026-12-29)** — verified live (`2e39bb2c5f31...`) with `metal_gmem=1` + `metal_gmem_binning=1` + automatic DVFS (`220↔850 MHz`): `gputest` `GPUTEST_DONE` (43/45), `52.5–57.3 fps` transitions, `59.9–60.0 fps` steady (`longest 22–27 ms`, `0` frames > 34 ms), 0 hangs/SMMU faults, **no new glitches or flickering**.
- [x] **`PC_MODE_CNTL=0x00001f1f` (`a6xx.hpp`, 2026-12-29)** — verified live (`f3c22e151375...`, rebuilt `ArcturusEngine` + `OC/Darwin/root.apfs`): `GPUCALL ok:true` fence `2879+`, `60.5 fps` (`longest 22 ms`, `0` > 34 ms), thermal `61.8 C`, 0 hangs/SMMU faults, **no new glitches or flickering**.
- [x] **`ArcturusEngineCA.m` stub fixes (`makeAliasable`/`isAliasable` + `swizzleKey`, 2026-12-29)** — verified live (`60d8c9bd0ebb...`) on full stack (`metal_gmem=1` + `metal_gmem_binning=1` + UBWC + `PC_MODE_CNTL=0x1f1f` + DVFS): `gputest` `GPUTEST_DONE` (43/45, per-CB GPU **`41–171 µs`**), **`56.7–61.6 fps`**, thermal **`55.9 C`** (`held back 3 of 14`), 0 hangs/SMMU faults, **no new glitches or flickering**.
- [x] **`ArcturusBlitCommandEncoder` optimize selectors (2026-12-29)** — added `optimizeContentsForGPUAccess:`/`CPUAccess:` (+ `slice:level:`) & `optimizeIndirectCommandBuffer:withRange:`, verified live (`999494a82dfb...`): `gputest` `GPUTEST_DONE` (43/45), 0 hangs/SMMU faults, **no new glitches or flickering**.
- [x] **`pm4.cpp` A7xx branch-hint fix (2026-12-29)** — removed false-unlikely `__builtin_expect(a6xx::isA7xx(), 0)` hints, verified live (`cb72bf8ddfc3...`): `gputest` `GPUTEST_DONE` (43/45), `59.6 fps` steady, 0 hangs/SMMU faults, **no new glitches or flickering**.
- [x] **`GPUFAULT` post-mortem dump, atomic seed release & `tools/gpu-test-matrix.sh` (2026-12-29)** — verified live (`0c04c544f54a...`): `PASS=43 FAIL=2`, `GPUCALL ok=1599 fail=0 faults/recoveries=0`, `59.9 fps` steady, **no new glitches or flickering**.
- [x] **SMMU `GPUFAULT`, `kern.darwin.gpu_max_speed` LPM cap & firmware provenance (2026-12-29)** — verified live (`9da1d37e3508...`): `gpu_max_speed: 3`, `PASS=43 FAIL=2`, `GPUCALL ok=1596 fail=0 faults/recoveries=0`, thermal `56.6 C`, **no new glitches or flickering**.
- [x] **`kern.darwin.gpu_stats` profiling sysctl & watchdog tracking (2026-12-29)** — verified live (`e47876a168e8...`): `submits=1830 done_fence=1830 recoveries=0 dvfs_switches=37 mhz=220`, `PASS=43 FAIL=2`, `GPUCALL ok=1510 fail=0`, **no new glitches or flickering**.
- [x] **Automatic GPU thermal throttling curve (`adreno.c`, 2026-12-29)** — hysteretic `tsens1` curve (`78C→550MHz`, `86C→220MHz`, `<=70C→full`), `kern.darwin.gpu_thermal_throttle`, `kern.darwin.gpu_temp_c10`. Verified live (`6c9474b20746...`): `gpu_temp_c10: 523` (`52.3 C`), `thermal: 49.9–53.5 C` (**`held back 0 of 14`**), `submits=3086`, `dvfs_switches=52`, `recoveries=0`, `PASS=43 FAIL=2`, **no new glitches or flickering**.
- [x] **Persistent shader disk cache & surface OOM paths (2026-12-29)** — verified live over SSH: `/private/var/db/arcturus-engine-cache` (`2,467+` stages across uid `0`/`501`/`276`, build-stamped invalidation), `gpu_temp_c10: 491` (`49.1 C`), `submits=3561`, `dvfs_switches=63`, `recoveries=0`; `MiniIOSurface.cpp` OOM paths return `kIOReturnNoMemory` cleanly; `kern.darwin.gpu_max_speed=2` live-verified clamping `850 → 550 MHz`.
- [x] **A7xx `GRAS_LRZ_CNTL2` / `RB_LRZ_CNTL2` clear (2026-12-29)** — added `0x810b`/`0x8899` (`a6xx.hpp`) and zeroed in `render.cpp` `lrzOff`, verified live (`59ba0a9df831...`): `submits=1836 done_fence=1836 recoveries=0`, `dvfs_switches=79`, `gpu_temp_c10: 574` (`57.4 C`), `PASS=43 FAIL=2` (`51–220 µs`), **`0` `ArcturusEngine` refusals** (`hm_refusal`), **no new glitches or flickering**.
- [x] **Renamed `chenfeng` firmware slots `fw/a660_* → fw/gen71100_*` (2026-12-29)** — `adreno.c` loads `gen71100_{gmu.bin,sqe.fw,zap.mdt,zap.b02}` on `gen7_gpu()`, verified live (`ba4f144d7e34...`): `submits=1990 done_fence=1990 recoveries=0`, `dvfs_switches=36`, `PASS=43 FAIL=2`, `GPUCALL ok=1477 fail=0`, all 7 Metal processes (`SpringBoard`, `backboardd`, `chronod`, `PosterBoard`, `iconservicesagent`, `WidgetRenderer_Default`, `CollectionsPoster`) alive with 0 crash-loops, **no new glitches or flickering**.
- [x] **Multi-process GPU fairness stress test (2026-12-29)** — 3 concurrent `gputest` instances (`kern.darwin.gpu_fair_ms: 30`) alongside live UI all passed `43/45`, `submits=2523 done_fence=2523 recoveries=0`, peak `68.9 C`.
- [x] **45-scene `gputest` benchmark baseline (2026-12-29)** — **`80.5 ms` end-to-end** (`30` CBs, **`52–265 µs`** median `~80 µs`), DVFS `220→850 MHz` in 1 switch, `recoveries=0`, `56.3 C`.
- [x] **Mixed render+compute ICB & blit ICB copy/reset + live `GPUFAULT` recovery proof (2026-12-29)** — `ArcturusEngineCA.m` verified live (`5ce1e95851de...`): `gputest-probe` **`837/984 PASS`** (all 5 ICB checks PASS), `GPUFAULT` JSON dump + recovery proven live, follow-up `gputest` `43/45 PASS` (`59–218 µs`), **no new glitches or flickering**.
- [x] **Fixed A735 `ZPASS_DONE` / `visibilityResultMode` 5s GPU hang (2026-12-29)** — 3-word `CP_EVENT_WRITE7` with `WRITE_SAMPLE_COUNT` (`0x1000u`) in `render.cpp` + flag-bit preservation in `pm4.cpp`. Verified live (`c8bad730aef5...`): `gputest-probe` **`838/984 PASS`** (`visibilityResultMode` **PASS**, `0` hangs!), `submits=2106 done_fence=2106 recoveries=0`, `GPUCALL ok=1552 fail=0`, `PASS=43 FAIL=2` (`54–265 µs`), **no new glitches or flickering**.
- [x] **`ArcturusDevice` memory & threadgroup limits (2026-12-29)** — `recommendedMaxWorkingSetSize` (`4.16 GB`), `maxThreadgroupMemoryLength` (`32768`), `isLowPower`/`isHeadless`/`isRemovable` (`NO`). Verified live (`effe83ca6455...`): `gputest-probe` **`845/984 PASS`** (`+11` checks PASS!), `GPUCALL ok=1732 fail=0 faults/recoveries=0`, `60.0 fps` (`longest 19 ms`, `0 > 20 ms`), **no new glitches or flickering**.
- [x] **`copyFromTexture:toBuffer:options:` overload (2026-12-29)** — verified live (`861faee5dfa0...`): `gputest-probe` **`846/984 PASS`** (`+12` from `834`), `gputest` `43/45 PASS` (`45–196 µs`), `GPUCALL ok=1555 fail=0`, `recoveries=0`, **no new glitches or flickering**.
- [x] **`ArcturusDevice` capability getters (2026-12-29)** — verified live (`97682ea768f8...`): `gputest-probe` **`847/984 PASS`** (`+13` from `834`), `gputest` `43/45 PASS` (`43–218 µs`), `GPUCALL ok=1424 fail=0`, `54.3–59.8 C` (`0/14` held back), **no new glitches or flickering**.
- [x] **Metal conformance selectors batch (2026-12-30)** — `gpuResourceID` (`ICB`), `sparseTileSizeWithTextureType:...sparsePageSize:`, `setOwnerWithIdentity:` (`ArcturusTexture`), `forwardProgressUsage`, and `ArcturusBlitCommandEncoder` `synchronizeResource:`/`synchronizeTexture:slice:level:`. Verified live (`1dd50ca1e28e...`): `gputest-probe` **`853/984 PASS`** (`+6` from `847/137`), `gputest` `43/45 PASS`, `submits=4286 done_fence=4286 recoveries=0`, `59.4 C`, coverage **`93.5% (1168/1249)`**.
- [x] **Tracker B pixel formats & `ArcturusBuffer -setOwnerWithIdentity:` (2026-12-30)** — `R8Unorm_sRGB`, `RG8Unorm_sRGB`, `ABGR4Unorm`, `RGB10A2Uint`, `RGB9E5Float` (`a6xx.hpp`, `texture.hpp`, `texture.cpp`) + `ArcturusBuffer -setOwnerWithIdentity:`. Verified live (`57ac2e936b68...`): all 6 new checks **PASS**, `gputest-probe` **`858/984 PASS`** (`cb.scheduled_completed_handlers` flaked), `gputest` `43/45 PASS`, `submits=1942 done_fence=1942 recoveries=0`, `59.8 C`, coverage **`93.5% (1174/1255)`** (`Pixel Formats` `120/120`).
- [x] **Tracker D MIPI DCS `0x28`/`0x29` sleep/wake (2026-12-30)** — live-verified `bl_dcs_sleep=1` (`b3ccf3889ae6...`): power button turns panel off, double-tap wakes cleanly at `shown=337 raw=1526`, `0` `NOT SENT`/controller errors, `submits=1646 done_fence=1646 recoveries=0`, `53.9 C`.
- [x] **Tracker A `adreno_skip=6148` audit & `gpu_private=1` (2026-12-30)** — audited `0x1804` (bits `2`/`11`/`12`; step `10` already enabled) and live-verified `gpu_private=1` (`cp_apriv_cntl=0x6e`, `PTE_GMU`) on `ac9e66c9bc97...`: `gputest` `43/45 PASS`, `submits=2275 done_fence=2275 recoveries=0`, `0` SMMU faults, `65.0 C`.
- [x] **Tracker B `A1BGR5Unorm` & `readWriteTextureSupport=Tier1` (2026-12-30)** — live-verified on `f8e0c4c60e4a...` (with split-LM `0/0` kernel revert): `gputest-probe` **`860/984 PASS`** (`+26` from `834/150`), `gputest` `43/45 PASS`, `submits=3158 done_fence=3158 recoveries=0`, `77.3 C`.
- [x] **`ArcturusComputePipelineState -supportIndirectCommandBuffers` (2026-12-30)** — reads & stores descriptor flag instead of hardcoding `NO`; live-verified on `fbac81d1a4e0...`: `gputest-probe` **`861/984 PASS`** (`+27` from `834/150`), `gputest` `43/45 PASS`, `submits=1228 done_fence=1228 recoveries=0`, `63.0 C`, coverage **`96.3% (1210/1257)`** (`ArcturusComputePipelineState` `11/11`).
- [x] App scrolling & Home Screen page swiping feel smooth

### A6xx → A7xx Native Translation Matrix (Remaining)
- [x] `CP_EVENT_WRITE` → `CP_EVENT_WRITE7` (`pm4.cpp`)
- [x] `CP_WAIT_MEM_GTE` → `CP_WAIT_REG_MEM` (`pm4.cpp`)
- [x] `CACHE_INVALIDATE` → `CACHE_CLEAN` + `CP_WAIT_MEM_WRITES` + `CACHE_INVALIDATE7` (`pm4.cpp`)
- [x] `HLSQ_INVALIDATE_CMD` (`0xbb08`) → `A7XX_SP_UPDATE_CNTL` (`0xab1f`, `0x01fffeffu`) (`pm4.cpp`)
- [x] `RB_DEPTH_BUFFER_INFO` / `RB_STENCIL_INFO` `TILE6_3` bitfields (`pm4.cpp`)
- [x] `RB_RENDER_CNTL` drop `CCUSINGLECACHELINESIZE` (`pm4.cpp`, `render.cpp`)
- [x] `SP_CS_IBO` remap (`0xa9f2`→`0xa9f8`) & compute SSBO `ldg`/`stg`/`atomic.g` (`pm4.cpp`, `compiler.cpp`)
- [x] `RB_DITHER_CNTL` → `SP_DITHER_CNTL` & `PC_PRIMITIVE_CNTL_0` → `VPC_PRIMITIVE_CNTL_0` mirroring (`pm4.cpp`)
- [x] `TPL1_BICUBIC_WEIGHTS_TABLE[0..4]` & `SP_PERFCTR_SHADER_MASK` (`a6xx.hpp`)
- [x] `A7XX_RB_CCU_CNTL` (`0x8e07`): set to `0x69u` (`GMEM_FAST_CLEAR_DISABLE | CONCURRENT_RESOLVE_MODE_2 | CONCURRENT_UNRESOLVE_MODE_FULL`) — verified live (fence `1993+`, `gputest`: `GPUTEST_DONE`)
- [x] `TPL1_DBG_ECO_CNTL1` (`0xb602`): verified `0x00040724` already sets `TP_UBWC_FLAG_HINT` (bit 18 = `0x00040000`, `a6xx.xml.h:14285`)
- [x] `PC_MODE_CNTL`: verified `kStaticStateA735` already emits `0x00001f1f` (`a6xx.hpp:1761`, matching Mesa 25.0.7 A7xx)
- [x] `RB_UNKNOWN_8E09`: set to `0x7u` (matching `UniXNU/NativeMetal`) — verified live (`gputest`: `GPUTEST_DONE`)
- [x] `texture.cpp`: `TEX_CONST` UBWC dwords 0..10 verified bit-for-bit against `NativeMetal/descriptors_a740.cpp`
- [x] `compute.cpp`: unified `0x01fffeffu` into shared A7xx `spUpdateCntlAll()` helper (`a6xx.hpp`, `pm4.cpp`, `compute.cpp`)
- [ ] Eliminate A6xx→A7xx remap layer in `pm4.cpp` once all callers emit native A7xx offsets directly

### In Progress / Needs Root-Cause Fix
- [~] **Fix `gmem || batchQuick` root cause on A735** (2×2 matrix proved glitches appear when *either* `gmem=1` or `batchQuick=1` is enabled, and disappear only when both are off):
  - [ ] Bisect which specific `passStart` step `batchQuick=true` skips causes the glitch (`HLSQ_INVALIDATE_CMD`, `kStaticStateA735`, `CP_SET_DRAW_STATE DISABLE_ALL_GROUPS`, zeroing `VFD_FETCH`, `BORDER_COLOR_BASE_ADDR`, or `ccuCntl`)
  - [ ] Re-enable safe `batchQuick=true` with only the required A735 invalidate/register restored (big win for lock/unlock/CC/app-open lag)
  - [ ] Re-evaluate `metal_gmem=1` once `batchQuick` & GMEM tile sync are clean (only keep GMEM on for passes where it actually beats sysmem)
- [~] **Eliminate transition lag:**
  - [ ] Profile **lock / unlock** frame times (capture `backboardd` pass timings & `darwin-log-draws`)
  - [ ] Profile **app launch** frame times & shader compile stalls
  - [ ] Profile **Control Center open** & **Wi-Fi/CC submenu open** frame times (`variable_blur_vert_lph`, `glass_background_cr_lph`, `VfxU10Xh`/`VfxU11Xh`)
  - [ ] Check if `metal_gmem_draws` threshold or sysmem `fbRead` barrier cost (`WFI` + `PC_CCU_FLUSH_COLOR_TS` + `PC_CCU_RESOLVE_TS` + `WFI` on every fetch) is dominating CC & lock/unlock latency
  - [ ] Verify precompiled/persistent pipeline caching so first open of CC/menus/apps doesn't stall
- [ ] Fix remaining 2 `gputest` entries (e.g. `raytracing_support` expected unsupported on this backend; audit the other non-pass)
- [ ] Hardware visibility-stream binning on A735 (`metal_gmem_binning=1` currently `0`; `789e91e1`, `f64c5ef6`, `4d5cd569` written, needs verification once GMEM glitches are root-caused)
- [ ] Full visual check across SpringBoard, Lock Screen, Control Center, Settings, Safari, Camera UI, and third-party apps

### Findings — instrumented run `6b10a830` (`metal_gmem=0` + `gpulog=1 gpu_log=1 touch_lat=1`)

Log `logs/instr-run/full.log`; analyzer `logs/attr.py` (cuts the `tl:` timeline into per-gesture windows).

- **GMEM is exonerated for the blank-widgets-on-scroll bug.** The same symptom (scroll the widgets page → widgets blank, lock/unlock restores them) reproduces on `metal_gmem=0`, so it is not a GMEM tile/CCU fault and no `metal_gmem_off` bitmask can fix it.
- **~~Root cause: `chronod` is denied the Metal device.~~ DISPROVEN on image `d3212cd7`** (see the block below). `chronod` was missing from `HM_SHOWN` (`ArcturusEngineCA.m:3239`) and the log carried 28 `chronod is not shown the device` refusals, so it was baked in — refusals dropped to 0 and the widgets still blanked on scroll. `chronod` makes **0 GPU submissions**; the process that actually renders widgets is `WidgetRenderer_D` (82 submits, all `"ok":true`). Also denied, and still unexplained: `cameracaptured`, `CoreLocationVanillaWhenInUseAuthPromptPlugin`, `com.apple.MapKit.SnapshotService`.
  - Test: `metal_procs=gputest,chronod` (config.plist only, no kernel rebuild; 773 chars payload / 807 with the loader base). Bake `chronod` into `HM_SHOWN` once confirmed live.
- **Transition lag is GPU-batch bound, not fence- or submit-bound.** Widget-page scroll (window #3, 337.4–340.3 s): 22 fps, submits of ~100–114 command buffers / ~13k words, a single batch = **128–147 ms** of GPU, fence waits 88–142 ms, SpringBoard wake→commit 68–121 ms. Lock/unlock + CC + Safari (window #2, 310.9–326.6 s) held 60 fps but with submits of ~300 buffers / ~40k words, single buffers to 69.8 ms, submits to 44.9 ms, and one 971 ms SpringBoard turn.
  - Per-buffer `gpu` ≈ `done − committed`, so it includes queueing behind the rest of its batch: read the batch **maximum** as the real cost, the sum is meaningless.
- `ready→shown` is 0.0 ms everywhere and `shown→done` is 3.6–11.9 ms — the panel/present path is not the bottleneck.
- **Built to answer it:** `chronod` baked into `HM_SHOWN`, and a new free bit in the `gmem_off` mask — `kSysmemBatchQuick = 256` (`command.hpp`) honoured at `render.cpp:4060` as `hwInited_ && (options.gmem || (gmemOff_ & kSysmemBatchQuick))` — so a sysmem pass past a command buffer's first takes the quick batch start (three invalidates) instead of a `CP_WAIT_FOR_IDLE`, `HLSQ_INVALIDATE_CMD`, the whole `kStaticStateA735` table, draw-state disable-all, 32 zeroed `VFD_FETCH` entries and both border-colour bases. Because the bit rides `/private/var/tmp/darwin-gmem-off`, polled every ~128 command buffers, it is A/B-able live over SSH while scrolling: `4096` off, `4352` on. The same image finally carries the real kernel `38b80690`.
  - **Live A/B result (`logs/quick-run/live.48`, 718 buffers after the marker at 329.4 s): `kSysmemBatchQuick` is a large win.** With `4352` the scroll held **57.8–60.1 fps, longest frame 19–50 ms** (`fps: 364.926: 61 frames, 60.1 a second while moving, longest 19 ms, 0 over 20 ms`), against the `4096` baseline's **19.7 fps, longest 84–89 ms**. Mean per-buffer GPU 12.6 ms; worst submits 45.3 ms. But the worst individual GPU buffers are still **135–142 ms**, i.e. the quick path removed the per-pass overhead that was dragging the sustained rate, not the worst batch — that one is still to find. No `"ok":false`, no refusal, no fault in the window. **Caveat before making it the boot-arg default:** the 2×2 matrix earlier blamed glitches on `batchQuick=1`, so this needs a clean visual pass on the widgets page and the lock screen first.

### Findings — the blank-widgets-on-scroll bug is renderer starvation, not a correctness fault

Analyzer `logs/wrtime.py LOG`: joins each `GPUCALL` line (which carries no timestamp, only a monotonic `fence`) to the kernel's `tl: Q <fence> at <us>` line, putting every process's GPU work on the same clock as the touch samples and the `fps:` lines. That separates "the renderer was never asked" from "it rendered and the content did not reach the screen".

- **At `4096` (quick path off), image `82161d4b` predecessor, `logs/drawstats-run/blank4096.log`:** the two heaviest scroll seconds (47 and 59 touch samples) ran 30.7 and 28.7 fps with 86–89 ms frames, and `WidgetRenderer_D` submitted **zero** in both, while `backboardd` kept compositing 25–27 times a second. The widgets were not being re-rendered at all; the compositor was showing what it already had, which for a widget whose snapshot had not arrived is blank.
- **At `4352` (quick path on), `logs/drawstats-run/live.60`, t=515–525 s:** the same gesture held **60.1, 60.1, 59.8, 59.9, 59.9, 59.9 fps with a longest frame of 19 ms**, and `WidgetRenderer_D` submitted **37 times in one second** and 2–7 in the others.
- So the blanking is a throughput fault: at ~29 fps with 128–147 ms GPU batches the widget snapshots cannot arrive in time, and a lock/unlock "fixes" it only because the GPU is idle then and the snapshot completes. Consistent with everything already ruled out — all 52 `WidgetRenderer_D` GPUCALLs `"ok":true`, no missing surfaces (0 `asked a port for surface N, which is not there`), no faults, no memory pressure.
- **`metal_gmem_off=4352` is now the boot-arg default** in `tmp/chenfeng/EFI/OC/config.plist` (773 chars, unchanged length). Still to confirm: a clean visual pass, because the earlier 2×2 matrix blamed glitches on `batchQuick=1`.
- Ruled out on the way: the `-nextDrawable` pool. `hmd_stats()` printed only `MercuryPosterExtension` (40–126 calls, **0 nil**, all presented) and nothing for `WidgetRenderer_D` — its counters never moved, so it does not use `CAMetalLayer` drawables at all; it renders offscreen into IOSurfaces. The `port for surface N … (M ports made)` lines are not a leak either: `methodCreatePort` (`MiniIOSurface.cpp:2084`) mints a send right per transfer as IOSurface does, and `M` is a static log counter capped at 48.
- Available if a correctness angle is ever needed again: boot-arg `surftrace_of=NAME` (`MiniIOSurface.cpp:136`) logs the surfaces made by a program, the ports made for them and **who looks them up from a port** — the window server picking one up for a layer. Read-only after boot, so it needs a reflash; it also mirrors to `loader_log_line`, so it outlives the kernel's short log.

### Two leads that looked like the widget bug and are not — do not re-walk them

- **`SIGKILL to WeatherWidget/StocksWidget from runningboardd, reason namespace 20 code 0x3e9` is not the cause.** It correlates with the *remedy*, not the fault: the `buttons: power released/PRESSED` lines put the kills at 113.79 s and 115.7 s, i.e. 0.4 s after the user's lock press, while the scroll itself ran 88.7–105.7 s. Tearing widget extensions down at lock is normal iOS behaviour. Victims across runs: WeatherWidget ×4, StocksWidget ×4, TilesService, MusicWidgets, FindMyWidgetItems, AdaptiveMusicWidget, AdaptiveMusicControl.
- **`display link … asked for 20..120, 30 a second (dropped) by AnimationKit` is deliberate, not a failure.** 22 of 26 requests were "dropped", but `inject_sb.c:1343-1382` drops the *requested reduced frame rate* and forces the link to the panel's full rate (`original_set_fps(self, sel, full_rate(self) ? 0 : fps)`), because AnimationKit asks for ProMotion rates the 60 Hz panel does not have. The links still fire, so animations still complete.
- **The `CoreData: WAL checkpoint took 176700 ms` figure is not a real duration.** It was logged at wall 01:09:34 with kernel 0 at 01:07:40, so a 176.7 s checkpoint would have started before the kernel booted — a clock-base artifact, not a 3-minute stall.
- **The surface-memory recycling pool cannot touch widgets.** `SURFACE_KEEP_FROM` is 4 MiB (`MiniIOSurface.cpp:176`) and widget surfaces are 495 616 B (352×352) and 1 036 288 B (736×352), so they are freshly allocated and processor-zeroed every time; the pool's zero-only-the-first-page fast path (line 357, `surf_clear=1` by default) never applies to them.
- Still unexplained but noted: 7 `Unbalanced calls to begin/end appearance transitions for <SBHWidgetStackViewController: …>` inside 185 ms at kernel 86.6–86.8 s, exactly where the scroll begins, on seven distinct VC instances allocated 0xC00 apart. `SBCoverSheetPrimarySlidingViewController` (the lock screen's cover sheet) and `SBSwitcherViewController` show the same message, which matches the separately reported lock-screen glitches. Counts per run: 9 while blanking at `4352`, 8 while blanking at `4096`, 1 in a run that was not blanking.

### Instrument flashed to settle it — image `dab3cfea`

Boot args now `metal_gmem_off=4352 surftrace=48 surftrace_of=WidgetRenderer` (814 chars). `methodLookupFromPort` samples a traced surface's pixels on **every** lookup, not just the first (`MiniIOSurface.cpp:2033-2048`): a non-zero census over the whole surface at a 64-byte stride, plus the first and middle pixel. `MiniIOSurface::free()` (line 430) samples the same census at teardown. So one blank-widgets scroll, left blank, separates the two remaining hypotheses: a near-zero census on a surface that displayed blank puts the fault in the engine's offscreen/IOSurface-target path; a clearly non-zero census puts it in the layer handoff, with the teardown census saying whether it was still intact when it went.



### Findings — image `d3212cd7` (chronod baked in, `kSysmemBatchQuick`, real kernel `38b80690`)

Log `logs/quick-run/now.log` (baseline `4096`), `logs/quick-run/live.48` (last snapshot of the 570 s capture).

- **The blank-widgets-on-scroll bug is not a GPU-write-visibility fault.** Every submit ends with `closePass(true)` → `flushCcu(..., cacheFlush=true)` → `PC_CCU_FLUSH_COLOR_TS` + wait, `CACHE_FLUSH_TS` + `CP_WAIT_MEM_GTE`, then `waitMemWrites()` and `waitForIdle()` (`command.cpp:859-868`). The deferred-flush optimisation (`render.cpp:4718` `deferEnd`, buffers parked on `dirtyCcu_`) always lands there, and the blit/copy path calls `closePass(true)` first because "the copy reads what the draws before it wrote" (`render.cpp:4428`). So a widget's pixels are in DRAM before its command buffer completes.
- **The two load/store-skip optimisations are GMEM-only**, hence cannot explain a bug that reproduces on `metal_gmem=0`: `kGmemUncondLoadStore` only clears `gmemCondLoadStore` on the tile options (`render.cpp:4684`), and `kGmemLoadUndefined` only gates `open_->undefined`, consumed at `render.cpp:4661` in the tile load path. `Buffer::setDiscarded` is a no-op unless the buffer is `gpuOnly()` (`command.hpp:54`). Do not spend a live A/B on bits `262144`/`524288` for this bug.
- **Ruled out by the log as well:** 0 `"ok":false` GPUCALLs, no hangs/faults/refusals, no purge/jetsam/memory-pressure lines, and only 6 IOSurfaces created for the whole run (4× 828x1792 BGRA at 5 980 160 B, 184x124 BGRA, 128x64 'xf20' 2-plane) — so neither GPU failure nor surface churn explains the blank.
- **Remaining suspect: the drawable/layer handoff, not the encoder.** A layer whose drawable was fetched but never presented keeps showing its previous contents, which from the outside *is* a widget that stays blank until a lock/unlock forces a full redraw. The engine already hooks `CAMetalLayer -nextDrawable` and counts `hmd_nil`, `hmd_waits`, `hmd_got`, `hmd_presented` and `hmd_unstuck` (`ArcturusEngineCA.m:3366`), but only `hmd_unstuck` ever printed — the captured logs contain **0** `unstick` lines and no drawable lines at all, so a starved pool and a healthy one were indistinguishable. Note `hmd_install` bails for the window server (`hm_window_server()`), so backboardd is not instrumented; WidgetRenderer_D and SpringBoard are.
  - Added `hmd_stats()` on the existing 250 ms timer: one `drawables: N calls, N got, N nil, N presented; N waits over 4 ms, longest N ms, N unstuck` line per process per 4 s in which any counter moved. Read it across a scroll: `got` rising with `presented` flat, or `nil` rising, is the smoking gun.

---

## 4. Power, Thermals & Battery Life

### Working / Done
- [x] Thermal monitoring active (`thermal=2`)
- [x] Reduced idle SoC temp by ~15–20 °C (`68.9–70.1 °C` throttled → `50.9–55.6 °C`, `held back 0 of 14`) via releasing `cx.lvl`/`mss.lvl`/`crypto_ddr` (`a5dfd411`) + `gov_frame_pct=50 gov_hint_pct=75` + removing `gpulog`/`gpu_log`
- [x] Battery level reporting via UEFI/ADSP (`battmgr=1`)

### Not Done / Major Daily-Driver Work
- [ ] **Measure power draw breakdown** (screen-on idle, screen-off idle, scrolling, video, Wi-Fi on/off, modem on/off)
- [ ] **Screen-off deep sleep / suspend-to-idle:** cut CPU, GPU, display, Wi-Fi, and DSP draw when locked
- [~] **GPU dynamic clock/power scaling:** live GMU `HFI_GX_BW_PERF_VOTE` switching verified on `chenfeng` (`850 MHz (3) -> 220 MHz (1) -> 550 MHz (2) -> 850 MHz (3)`) via `kern.darwin.gpu_speed` / `kern.darwin.gpu_mhz`; next: wire automatic idle downclocking + CX/GX collapse
- [ ] **CPU governor tuning:** balance responsiveness (fixing lock/unlock/app-open/CC lag) against idle power (`gov_frame_pct`, `gov_hint_pct`, small-core parking hysteresis)
- [ ] **Modem idle power:** keep `modem_keep=1` from holding `rproc_ddr` (`MC0=0x3fff`, `ACV=1`) + `XO` at max floor when idle/locked (or allow on-demand modem/GPS power-up)
- [ ] **Background CPU drain:** audit `launchd` daemons burning CPU while idle (including `mobileactivationd` crash-loop rate/backoff without breaking activation state on 27.2)
- [ ] **Charging & thermal throttling:** verify fast/normal charging behavior, battery % accuracy, and safe sustained thermal envelope
- [ ] **USB-C power role / accessory handling**

---

## 5. Display, Backlight & Touch

- [x] Panel bring-up (`1236x2750`, `n9_42_02_0a_p2_dsc_cmd`)
- [x] Backlight control (`backlight=2`, `bl_trace=1` — check if `bl_trace=0` saves log overhead)
- [x] Touchscreen working (`touchscreen=1`, Synaptics `S3905S` TCM on SPI)
- [x] Dynamic Island positioning (`island_px=33,282,82`)
- [ ] Screen-on / screen-off latency & smooth wake/sleep fade
- [ ] Verify high refresh rate / frame pacing (60 Hz vs 120 Hz) and VSync stability
- [ ] Auto-brightness (ambient light sensor)
- [ ] Disable `bl_trace=1` once backlight is finalized

---

## 6. Connectivity (Wi-Fi, Bluetooth, Cellular, GPS)

### Working / Done
- [x] Wi-Fi working (`wifi=1`, `wcn6750`), SSH over Wi-Fi working
- [x] Bluetooth bring-up (`bt=2 bt_delay=12000`, `wcn6750-bt`)
- [x] `MPSS` modem DSP boots out of reset (`ef873ae2`), `rmtfs` + `tftp` + `GLINK` + `QRTR` (`51+` services) working (`8ca27f1b`, `2ae4f22b`)
- [x] GPS / GNSS (`QMI_LOC` service 16, v2) proven live at 1 Hz (`5a30638b`, `gnss_probe` removed after passing)

### Partial / Not Done
- [~] **GPS reliability:** `QMI_LOC` (`service 16`) stayed at `51` QRTR services on some boots (e.g. `a5dfd411`) — fix boot timing / discovery reliability
- [ ] CoreLocation / iOS Maps integration using live `QMI_LOC` reports
- [ ] Wi-Fi power saving / sleep-wake reconnection reliability (SSH timed out quickly when screen/Wi-Fi slept)
- [ ] Bluetooth audio (A2DP / HFP), AirPods/headset stability, BLE reliability
- [ ] Cellular (`DMS`, `NAS`, `UIM`, `WDS`, `DPM`, `WDA`, `IPA` FW): currently skipped with `modem_ipa_fw=0 modem_gps_only=1`
- [ ] Mobile data, calls, SMS, SIM detection, carrier settings
- [ ] Airplane mode toggling & radio power-down

---

## 7. Audio, Haptics & Peripherals

- [x] ADSP + dual stereo speakers (`adsp=1 speaker_probe=2 spk_reset=1 gpr_sound=3 gpr_lpi=1 gpr_below=80 gpr_revote=1`, `AW88261` ch0 `0x34` / ch1 `0x35`)
- [x] Haptics (`AW86224` linear motor)
- [x] Torch / flashlight (`torch=3 torch_mask=9`, `PM8350C` channels 0+3)
- [x] Hardware buttons (`buttons=1`: power, volume up/down)
- [ ] Multi-microphone array recording & noise cancellation
- [ ] Earpiece speaker & voice call audio routing
- [ ] Speaker volume curve, Dolby Atmos/stereo balance, distortion check & idle DSP power draw
- [ ] Button double/triple-press & long-press timeouts (missing input properties noted in `dmesg`)
- [ ] Vibration / Taptic pattern tuning
- [ ] USB-C data / OTG / MTP / CarPlay / wired USB-C audio
- [ ] NFC (contactless / Apple Pay / tag reading)
- [ ] IR blaster (top infrared emitter)
- [ ] In-display optical fingerprint sensor (under-screen biometrics)

---

## 8. Cameras & Sensors

### Cameras (Leica triple rear + dual front)
- [ ] Rear main camera: 50 MP (Light Fusion 800, f/1.63, OIS, PDAF)
- [ ] Rear telephoto camera: 50 MP (2x optical zoom, f/1.98, PDAF)
- [ ] Rear ultra-wide camera: 12 MP (120° FOV, f/2.2)
- [ ] Front primary selfie camera: 32 MP (AF, f/2.0, 78° FOV)
- [ ] Front ultra-wide selfie camera: 32 MP (f/2.4, 100° FOV)
- [ ] ISP pipeline, Camera flash sync (with `PM8350C` torch), photo capture & HDR
- [ ] Video recording (rear 4K@24/30/60, front 4K@30, slow-mo 1080p, OIS / gyro-EIS)

### Sensors
- [ ] Accelerometer (orientation, motion)
- [ ] Gyroscope (auto-rotate, tilt, video EIS)
- [ ] Magnetometer / electronic compass
- [ ] Proximity sensor (screen off during calls / pocket detection)
- [ ] 360° Ambient light sensor (auto-brightness)
- [ ] Flicker sensor (anti-banding under artificial lighting)
- [ ] Sensor hub (ADSP/SSC) power gating & wake-on-lift / tap-to-wake
- [ ] Thermal sensors (`thermal=2` working for SoC; verify skin/battery/charger thermal zones)

---

## 9. System Services, Activation & Userland

- [x] SpringBoard, Lock Screen, Control Center, Home Screen, Settings & core apps boot and render cleanly
- [~] `mobileactivationd` crash loop intentionally left unpatched on 27.2 per `inject_mad.c:122-125` (forcing an `"Activated"` dict broke SpringBoard/Setup) — assess CPU/battery impact of respawn rate
- [ ] Push notifications / APNs & background app refresh reliability
- [ ] iCloud / App Store / Apple ID stability check
- [ ] File persistence & clean shutdown/reboot without `CoreData` snapshot errors
- [ ] Biometrics (if applicable) / passcode lock-unlock reliability

---

## 10. Testing & Verification Checklist

- [x] `gputest` passes (`43 / 45`, `GPUTEST_DONE`)
- [x] Lock Screen & Control Center flickering verified gone (`metal_gmem=0`, `d07be418`)
- [ ] Re-run `gputest` once Wi-Fi SSH is awake after `d07be418` + `metal_gmem=0` flash (and delete leftover unused `/private/var/tmp/darwin-bq-mode`)
- [ ] 24-hour idle battery drain test (screen off & screen on)
- [ ] Cold boot → unlock → open 5 common apps → open CC → toggle Wi-Fi/BT/brightness → lock responsiveness test
- [ ] Verify no regressions in GPS, Wi-Fi, audio, torch, haptics, and UFS after GPU/power changes

---

## Suggested Order of Attack for Daily Driver

1. **Fix `batchQuick` root cause on A735** (fast win: keep `metal_gmem=0` clean, restore `batchQuick` with only the needed invalidate/register, measure lock/unlock/CC/app-open lag drop).
2. **Profile & cut UI transition lag** (measure `backboardd` pass times on lock/unlock, app launch, CC open, CC Wi-Fi menu open; fix shader/pipeline stalls and governor ramp).
3. **Cut idle & screen-off battery drain** (screen-off sleep/gating, GPU idle clock drop, `rproc_ddr`/modem idle strategy, daemon CPU audit).
4. **Harden GPS (`QMI_LOC`) & Wi-Fi wake stability** (fix intermittent `51`-service boot timing, fast Wi-Fi reconnect after wake).
5. **Expand hardware for daily use** (mic/earpiece, sensors, camera, cellular/SIM/data).

---

## GPU Update 2026-12-29 (`3e16bce0ef34...`)
- Fixed `ArcturusTexture -rotation` to return `_turn` instead of hardcoded `0` (`ArcturusEngineCA.m`).
- Verified live on `chenfeng` (`UEFI000001`): `1458` `GPUCALL ok:true`, `0` failures/faults/recoveries, no new glitches or flickering.
- Coverage: **`92.8% (1146/1235)`** (`ArcturusTexture` `89.4%`, `84/94`).
- `WidgetRenderer_Default` blank-on-scroll parked after isolating it to `WidgetRenderer_Default` on Metal (`metal_not=WidgetRenderer_Default` fixed it on CPU; `methodCreatePort` fence wait and `metal_ubwc_rt=0 metal_noubwc` both ruled out and reverted; `config.plist` clean).

## Dual-Pipe Split-LM DPU `fb_flip` 2026-12-29 (`23802a4d8a17...`)
- Verified live on `chenfeng`: triple-buffered hardware page-flipping across `vig0` (`0x0ae05000`) + `vig1` (`0x0ae07000`) + `ctl0` (`0x0ae16000`) in `0x2b00000` `splash_region`, with `"display-scan"` and `dispcc` mapped to `0x10000`.
- Driver frame time dropped **`6,752–8,353 µs` → `2,999–4,957 µs`**, **`0` underruns**, **`0` missed flushes**, **`0` recoveries**, `64.2 C`, no new glitches.

## Zero-Copy Dual-Pipe QSEED3 Direct `fb_scanout` 2026-12-29 (`5028e3d07059...`)
- Implemented split-LM dual-pipe QSEED3 scaling (`MiniIOMobileFramebuffer.cpp`, `vig0`+`vig1`) and raised `SCANOUT_SLOTS` `4 → 8` (`MiniIOSurface.cpp`), eliminating the `1/3` CPU fallback horizontal shake.
- Verified live on `chenfeng`: **`100%` (`292/292`)** zero-copy direct scanout, **`11–13 µs`** driver frame time (**`~600×` faster** than `6,752–8,353 µs`), **`0` underruns**, **`0` missed flushes**, **`0` recoveries**, **shake gone, no new glitches**.

## High Refresh Rate `fb_hz=120` + MIPI DCS Backlight 2026-12-29 (`0ca56866fdfa...`)
- Verified live on `chenfeng`: **`72 fps` avg (`364/364` scanout, `430 µs`/frame)** and **`63 fps` (`317/317` scanout)**, idle drops cleanly to **`13 µs`/frame** (`fb_calm_hz=60`), **`0` underruns**, **`0` missed flushes**, **`0` recoveries**, **`53.5 C`**, no new issues.
- Confirmed MIPI DCS hardware backlight active (`15..16383`, 2 bytes MSB first, command mode).

## Native `1236×2750` 1:1 Zero-Copy Scanout 2026-12-29 (`d93f7f37197f...`)
- Verified live on `chenfeng` with `fbwidth=0 fbheight=0 fb_hz=120`: **`8/8` scanout slots (`13840 KB` each)**, exact `1:1` phase steps (`0x200000 0x200000`), **`100%` (`209/209`) zero-copy direct scanout**, **`104.7 fps` peak** at true native `1236×2750` (`115.7 fps` at `828×1792`), **`13–16 µs`** idle driver time, **`0` underruns**, **`0` missed flushes**, **`0` recoveries**, `66.2 C`.

## Dynamic GMU `HFI_BW_TABLE` DDR BCM Scaling 2026-12-29 (`edd8cb82f68e...`)
- Upgraded `adreno.c` to a 4-level `HFI_BW_TABLE` (`SH0`/`MC0`/`ACV`, `BCM_VOTE` `512/1024`, `2048/4096`, `4096/8192`) coupled to GPU OPP (`220/550/850 MHz` ↔ `bw 1/2/3`, `adreno_bw=0` kill switch), and exposed `bw=`/`bw_levels=` in `kern.darwin.gpu_stats`.
- Verified live on `chenfeng`: **`57` live DVFS+BW switches**, `bw_levels=4`, `283/283` zero-copy scanout, **`0` faults, `0` underruns, `0` recoveries**, `69.3 C`, no new issues.

## GPU vs Software Rendering Benchmark 2026-12-29 (`edd8cb82f68e...`)
- `1024×1024` RGBA8 3×3 blur ×20 on `chenfeng`: **CPU `16.715 ms` (`59.8 fps`) vs Adreno 735 Metal GPU `1.234 ms` (`810.1 fps`) = `13.54×` speedup** (raw CB `1.058–1.198 ms`).
- 45-scene `gputest`: **`43/45 PASS`**, 30 timed CBs total **`3.495 ms`** (`54–484 µs`, median `87 µs`), `51.1 C`, `0` recoveries.
- Live Metal app coverage sweep (`edd8cb82f68e...`): `backboardd` (`1192`), `MercuryPosterExtension` (`117`), `Games` (`83`), `iconservicesagent` (`49`), `SpringBoard` (`11`) `GPUCALL ok:true` (`0` failures); 30+ system/poster/widget processes alive with `0` crash-loops (interactive Safari/Maps/Photos/game sweep still pending).
- Added `Texture::LrzLayout` + `Texture::computeLrzLayout()` (`fdl6_lrz_layout_init` math for 1x–8x MSAA depth targets); host test `lrz_layout_matches_fdl6` PASS (`o.lrzOff` stays `true` pending per-pass state wiring & device test).

## Exact Gen7 IFPC (`HFI_FEATURE_IFPC`) 2026-12-29 (`06b51a53ea2e...`)
- Disassembled `chenfeng`'s live Android `msm_kgsl.ko` (`hwcg=1`, `ifpc=1`, `ifpc_count` `0x4E3 → 0x525`, max OPP `1100 MHz`) and wired exact `HFI_FEATURE_CTRL` (`msg=11`, `feature=9`, `enable=1`, `hyst=0x1680` / `300 µs`) into `adreno.c` (`adreno_ifpc=0` kill switch).
- Verified live on `chenfeng`: **`the GMU accepts enable IFPC`**, `submits=4060 done_fence=4060`, `94` DVFS+BW switches, `230/230` scanout, **`0` faults, `0` underruns, `0` recoveries**, `61.0 C`, no new issues.

## Exact `chenfeng` 5-Step Adreno 735 OPP Table (`1100 MHz`) 2026-12-29 (`f6517e459d52...`)
- Replaced placeholder `220/550/850 MHz` (`64/128/192`) in `board.dts` with exact `qcom,gpu-pwrlevels` from `device-tree.dtb`: **`255/500/736/900/1100 MHz`** (`gfx.lvl 56/128/256/384/432`).
- Verified live on `chenfeng`: **`68` switches** (`255 ↔ 500 ↔ 1100 MHz`), `1024×1024` Metal blur jumped **`810.1 fps` → `1,003.3 fps` (`0.997 ms`, `+23.9%`)**, raw CB `853–959 µs`, **`0` recoveries**, **`56.3 C`** idle.

## `fb_beat=1` 120 Hz Frame Pacing 2026-12-30 (`c57dd8b929c5...`)
- Verified live on `chenfeng` with `fb_hz=120 fb_beat=1` + `1100 MHz` + Gen7 IFPC + DDR BCM scaling: **`300/384`** and **`182/242`** frames paced cleanly on the refresh beat (`3.6–5.2 ms` lead), **`100%` (`384/384`) zero-copy scanout**, peak **`123.1 fps`**, **`0` underruns**, **`0` missed flushes**, **`0` recoveries**, **`57.0 C`**, no new issue.
