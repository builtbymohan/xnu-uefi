# Chenfeng GPU + DPU work tracker

Device: Xiaomi 14 Civi (chenfeng, SM8635/cliffs), Adreno 735 (gen7-11-0,
chip-id 0x43030b00), panel 1236x2750, iOS identity iPhone12,1 / 27.2.
Heads at last update 2026-12-26: xnu-uefi `5ec3d82` (+tracker), kernel `132632f4`.
Working boot-args include: `adreno=21 adreno_speed=3 adreno_skip=6148 adreno_stream1=0
adreno_pause=0 adreno_keep=1 metal=1 metal_gmem=1 metal_gmem_draws=0
metal_gmem_binning=0 metal_gmem_off=4096 metal_not=
gpulog=1 gpu_log=1 gpu_recover=1 arcturus_hud=0 island_px=33,282,82` (`685` chars).

Current workings overview: README-CURRENT.md (same folder).

Status key: [x] hardware-proven, [~] in code / partial / unverified,
[ ] not done. A tile counts done only when tested on chenfeng hardware
(AnyPS5 rule: denominator = declared tiles, grows as new ones are found).

## Snapshot 2027-01-01 (A7xx prefetch + MiniIOSurface stale seen[] fixed)

- `[x]` **A7xx `SP_FS_BINDLESS_PREFETCH_CMD` (`0xa9a3 + i`) (`graphics/arcturus/src/render.cpp`):**
  On Adreno 7xx (`FD735`), `SP_FS_PREFETCH_CMD` must leave `samp_id`/`tex_id` as `0`, and `SP_FS_BINDLESS_PREFETCH_CMD[i]` (`0xa9a3 + i`) must carry `(sampId | texId << 16)` even for non-bindless draws (Mesa 25.0.7 `fd6_program.cc:961-984`). Fixed:
  - Safari small images/favicons (`image_rect_blit_frag_lph`, `<= 144×144 px`, verified on `http://10.146.188.244:8765/` and Google Images `"4k wallpaper"` — **including with `Shared` `ShaderRead` UBWC ON**).
  - Liquid Glass / frosted blur in Control Center, Keyboard, Dock, Safari bottom pill, and **App Library mid-scroll** (user confirmed on hardware).
- `[x]` **`MiniIOSurface.cpp` stale `seen[512]` `(pid, sid)` cache removed:**
  Replaced with a live `gSurfaceClients` intrusive list check under `gSurfaceLock`: a surface is reported `known = true` only while another live `IOSurfaceRootUserClient` of the same `fTask` still holds that exact `MiniIOSurface *`. Fixed Safari white page on reload (**10/10 consecutive reloads** identical `191837 B`, `GET / HTTP/1.1 200`), missing compositor tiles, and kept swipe-home crash-free (`backboardd` stayed PID 35).
- `[x]` **`ArcturusTexture` MSAA + depth storage mode (`ArcturusEngineCA.m`):**
  Return `MTLStorageModePrivate` / `MTLResourceStorageModePrivate` for `MTLTextureType2DMultisample` and tiled depth formats (`Depth16Unorm`, `Depth32Float`, `Depth32Float_Stencil8`) — eliminated `libANGLE-shared.dylib` `replaceRegion` MSAA (`300 → 0`) and `Depth32Float` refusals.
- `[x]` **Full WebGL 2.0 + WebGL 1.0 (with MSAA + depth + MRT + UBO + instancing + 3D/array texture copies):**
  1. **`FRAG_RESULT_SAMPLE_MASK` (`src/compiler.cpp`, `src/render.cpp`):** removed link/draw refusals and emitted `SP_FS_OUTPUT_CNTL0_SAMPMASK_REGID` + `RB_FS_OUTPUT_CNTL0_FRAG_WRITES_SAMPMASK`, treating sample-mask writers like `hasKill` for `LATE_Z` / LRZ write disable. Unblocked ANGLE's `[[sample_mask]]` helper shader (`main0`, fragment const `2=1`); WebGL 1.0 `{antialias: true}` passed (`lost=false`, `err=0`).
  2. **`com.apple.WebKit.GPU` `featureProfile = 5` (`ArcturusEngineCA.m`):** ANGLE's `DisplayMtl::getMaxSupportedESVersion()` caps iOS below `MTLGPUFamilyApple4` (`1004`) to ES 2.0. Profile `4` only reached `1003` (`Apple3`); profile `5` is the lowest profile answering YES for `1001..1004, 3001..3002`. Verified live on hardware: `webgl2` (`antialias: false` & `true`) `lost=false`, `err=0`, `3d=2048`, `arr=2048`, `db=8`, depth test, `MRT`, `UBO`, instanced VAO, and 3D checkerboard cubes all passed with 0 refusals.
  3. **3D / multi-slice GPU texture copies (`src/texture.cpp`, `ArcturusEngineCA.m`):** added single-plane 2D view support for `k3D` textures and looped `copyFromTexture` across `sourceSize.depth` / `sliceCount` using zero-copy 2D/1D slice views.
- `[ ]` Open next: app-launch lag (thermal throttle `73.7 C` / GPU `255↔1100 MHz` bounce / small-core parking).

## Snapshot 2026-12-29 (widget white: seed/damage/backdrop/memoryless; gputest 43/45)

- **Rule (2026-12-29): update coverage on every GPU work session** —
  regenerate `tmp/gpu-coverage.html` (`python3 tools/gpu-coverage.py`),
  and update this tracker + `GPU-TESTING.md`, before reporting done.
- **2026-12-29 A7xx translation & verification (pushed `fork/chenfeng`, HEAD `77392c4a`):**
  - `[x]` `gmemShare()` A735 `uint32_t` underflow fixed (`0x174000` top vs `0x74000`) + CCU flush/inv on GMEM entry/exit (`d07be418`). Lock Screen & CC flickering/tears confirmed gone with `metal_gmem=0`.
  - `[x]` `pm4.cpp`: `CACHE_CLEAN` (49) + `CP_WAIT_MEM_WRITES` (0x12) before `A7XX_CACHE_INVALIDATE7` (51); `CCU_RESOLVE_CLEAN` in GMEM `fbRead` barrier (`38b80690`).
  - `[x]` `pm4.cpp` / `a6xx.hpp` / `render.cpp`: `A7XX_SP_UPDATE_CNTL` (`0xab1f = 0x01fffeffu`), `SP_PERFCTR_SHADER_MASK` (`0xae0f = 0x3f`), `A7XX_TPL1_BICUBIC_WEIGHTS_TABLE[0..4]` (`0xb608..0xb60c`), GMEM `FLUSH_PER_OVERLAP` (`7d862bba`). Verified live (`gputest`: `GPUTEST_DONE`).
  - `[x]` Audited `TPL1_DBG_ECO_CNTL1` (`TP_UBWC_FLAG_HINT` bit 18 already set) and `texture.cpp` `TEX_CONST` UBWC dwords 0..10 (bit-for-bit match to `NativeMetal/descriptors_a740.cpp`); unified `spUpdateCntlAll()` helper (`f7f97557`, `BUILD_OK`).
  - `[x]` `A7XX_RB_CCU_CNTL` (`0x8e07`) set to `0x69u` (concurrent resolve mode 2 + unresolve full) and `RB_UNKNOWN_8E09` set to `0x7u` (`77392c4a`). Verified live over Fastboot flash (`--arg darwin.keys=menu`, `6af463ec2b8b...`, `gpulog=1 gpu_log=1` kept on): `GPUCALL ok:true` fence `1993+`, 0 hangs/faults, `gputest`: `GPUTEST_DONE`.
  - `[x]` **`metal_gmem=1` + `77392c4a` verified CLEAN on Lock Screen & Control Center (2026-12-29):** no flickering/tears, no new issues, `GPUCALL ok:true` fence `1303+`, 0 hangs/faults, `gputest`: `GPUTEST_DONE`.
  - `[x]` **Live GPU clock control via GMU `HFI_GX_BW_PERF_VOTE` (`adreno.c`, 2026-12-29):** added `kern.darwin.gpu_speed` (R/W) and `kern.darwin.gpu_mhz` (R/O) sysctls. Verified live switching `850 MHz (3) -> 220 MHz (1) -> 550 MHz (2) -> 850 MHz (3)` (`gpu_speed_test` removed after passing), 0 hangs/faults.
  - `[x]` **Automatic GPU DVFS (`adreno.c`, 2026-12-29, Fastboot `56863545979a...`):** zero-poll `thread_call_t` idle downclock to `220 MHz` (index `1`) after `gpu_idle_ms=150` ms idle, boost back to `850 MHz` (`gpu_boost_speed_idx`) on submit. Verified live over SSH (`kern.darwin.gpu_dvfs: 1`, `kern.darwin.gpu_idle_ms: 150`, observed `220 MHz ↔ 850 MHz` live transitions in `sysctl` & `dmesg`, `gputest`: `GPUTEST_DONE`, 0 hangs/SMMU faults, thermal `61.4 C`).
  - `[x]` **Hardware GMEM binning (`metal_gmem_binning=1`, 2026-12-29, Fastboot `fba21e30c128...`):** flipped `0` → `1` on top of `77392c4a` + `1daba4dd` DVFS kernel. Verified live: `gputest` `GPUTEST_DONE` (43/45, per-CB GPU times `63–210 µs` vs `150–7350 µs`), heavy burst FPS `34–58.8 fps`, thermals `56.6–57.4 C`, 0 hangs/SMMU faults/binning fallbacks; **user confirmed no new glitches or flickering**.
  - `[x]` **UBWC re-enabled (`metal_noubwc` removed, 2026-12-29, Fastboot `2e39bb2c5f31...`):** running full stack (`metal_gmem=1` + `metal_gmem_binning=1` + UBWC + automatic DVFS `220↔850 MHz`). Verified live: `gputest` `GPUTEST_DONE` (43/45), `52.5–57.3 fps` transitions, `59.9–60.0 fps` steady (`longest 22–27 ms`, `0` frames > 34 ms), 0 hangs/SMMU faults; **user confirmed no new glitches or flickering**.
  - `[x]` **`PC_MODE_CNTL` (`0x9804`: `0x0000001f` → `0x00001f1f`, 2026-12-29, Fastboot `f3c22e151375...`):** updated in `kStaticStateA735` (`a6xx.hpp`), rebuilt `ArcturusEngine` + `OC/Darwin/root.apfs`. Verified live: `GPUCALL ok:true` fence `2879+`, `60.5 fps` (`longest 22 ms`, `0` > 34 ms), 0 hangs/SMMU faults; **user confirmed no new glitches or flickering**.
  - `[x]` **`ArcturusEngineCA.m` stub fixes (`makeAliasable`/`isAliasable` + `swizzleKey`, 2026-12-29, Fastboot `60d8c9bd0ebb...`):** verified live with full stack (`metal_gmem=1` + `metal_gmem_binning=1` + UBWC + `PC_MODE_CNTL=0x1f1f` + DVFS): `gputest` `GPUTEST_DONE` (43/45, per-CB GPU **`41–171 µs`**), **`56.7–61.6 fps`**, thermal **`55.9 C`** (`held back 3 of 14`), 0 hangs/SMMU faults; **user confirmed no new glitches or flickering**.
  - `[ ]` Remaining A7xx translation & perf: retire `pm4.cpp` A6xx→A7xx remap layer once callers emit native A7xx offsets.
- **Hardware state:** `gputest` **43/45 PASS** (only tessellation +
  raytracing absent), SSBO/compute + indirect command buffer PASS,
  0 hangs / 0 SMMU faults. SpringBoard/iconservicesagent/
  WidgetRenderer_Default/chronod on Metal; `metal_gmem_binning=0`
  (binning=1 flickers Control Center/Dynamic Island).
- **Screenshot automation (white %):** after the seed-at-completion
  fix (`aa815222`, dirty-tree seed queue in BoardGPU.cpp): page
  **13.2%**, scroll **20.2%**, top **13.6%** white; Search **42.9%**
  white. Lock/unlock fixes it (full redraw + seed re-read) — the
  picture is in the surface, the compositor just never re-read it.
- **Cache/CCU/seed fixes already in dirty tree:** adreno ring head
  `CACHE_CLEAN` + `CP_WAIT_MEM_WRITES` before `CACHE_INVALIDATE7`,
  HLSQ-invalidate-all + WFI; render quick-batch keeps HLSQ+WFI;
  unconditional deferred CCU flush before passStart invalidate
  (backdrop/blur through a view/argument buffer/later draw missed
  `dirtyHit`); joined encoder Load forces the open pass's DontCare
  attachment to store; seed bumped at GPU completion, not submit;
  chronod added to Metal allowlist; indexed/indirect mask draws fill
  the CA path mask. Screenshot capture selector 200 in
  MiniIOMobileFramebuffer (pending-surface first, cache clean+invalidate).
- **2026-12-29 implementation (this session, NOT yet hardware-verified):**
  1. `ArcturusEngineCA.m`: shadow textures refreshed at draw
     (`darwinDrawOnce`, vertex+fragment), dispatch, blit
     source/destination (incl. buffer↔texture, generateMipmaps),
     `useResource:`/`useResources:` (render/compute/blit) and
     argument-encoder `setTexture:` — not only at bind time. A
     texture bound while the white placeholder was current no longer
     samples white until lock/unlock.
  2. `darwinRefreshShadow` retries (≤3) when the seed moves during
     the copy, instead of recording the pre-copy seed and waiting
     for a later frame that no damage notification schedules.
  3. Memoryless attachments 1–7 / depth / stencil: store is no
     longer discarded once the texture has been sampled after its
     pass (`darwinNoteSampled`/`_memorylessSampled`, backdrop/blur);
     first frame may still discard, later frames store. Covers
     cross-command-buffer backdrop reads the in-pass `goesOn` cannot.
  4. Depth/stencil shadow targets refreshed + written back
     (`hm_shadow_targets` was colour+resolve only).
  5. `BoardGPU.cpp`: seed queue coalesces per surface (latest fence,
     one bump), applies immediately if the fence is already done,
     and on overflow bumps the oldest queued surface instead of
     falling back to submit-time bump for the new one.
  6. `MiniIOSurface.cpp`: `SetTiled` (22) implemented;
     `SetTimestamp` (24) / `SetIndexedTimestamp` (33) /
     `DetachModeCode` (43) stored in `minisurf_aux` instead of
     dropped; trap 10 `SignalEvent` aliased to `EventSignal`.
- **Audit 2026-12-29 (counts):**
  - MiniIOSurface: 29 known selectors, 26 handled after this
    session; unimplemented known: `WrapClientImage` 6,
    `WrapClientMemory` 7, `CommPageAddress` 32 (logged once,
    `kIOReturnUnsupported`); no-op success: `SetOwnership` 21,
    `SetOwnershipIdentity` 44, `Log` 19; `QueryTransactionList` 58
    empty by design (one ring, in order). Traps 13/13 (append/prune
    transaction no-op empty list). 0 TODO/FIXME. No surface-change
    damage notification selector exists — seed polling at draw is
    the compositor path. Child surfaces/compression/purgeability
    (counted only) still absent.
  - BoardGPU: 19/19 selectors have cases; no-op success
    `SetParam` 0x41, `GemCpuFini` 0x45, `SubmitQueueClose` 0x4b;
    fake-success `GemMadvise` 0x48 (retained=1),
    `SubmitQueueNew` 0x4a (id++), `SubmitQueueQuery` 0x4c (zero
    faults); unknown selector logged + Unsupported. Sysctls:
    `kern.darwin.gpu_fair_ms`, `gpu_kept_seconds`, `gpu_memory`.
    No GPU BSD syscall surface beyond IOKit selectors/traps.
  - ArcturusEngineCA: 32 `@implementation` classes, ~732 method
    definitions, 15 classes `HM_REFUSES_OUT_LOUD`, ~100
    `refused:` print sites, 0 TODO/FIXME. No-ops by construction:
    fences, memory barriers, `useHeap:`, `didModifyRange:`, debug
    markers, parallel-encoder depth/stencil store-action setters.
    Missing edges: ICB-contained textures not shadow-refreshed,
    `presentDrawable:atTime:`/`afterMinimumDuration:` ignore time,
    sparse/ray-tracing encoders refused by name.
  - inject (`inject_shader_hud.m`, 485 lines): 0 TODO/FIXME/
    unimplemented; HUD off unless `arcturus_hud=1`.
  - MiniIOMobileFramebuffer: 20 known selectors, 16 cases +
    capture 200; unhandled known 25/29/57/82 fall to zeroed
    success; SwapSignal/Cancel/CancelAll/Power/ChangeFrameInfo
    no-op success.
- **Next verification:** flash composed image (Android chosen in
  boot menu, then iOS chosen in boot menu), screenshot automation
  white % on page/scroll/top/Search without lock/unlock, gputest
  rerun (expect 43/45), drawable stats line
  (calls/got/nil/presented) in log.

## Snapshot 2026-12-26 (iconservicesagent + SpringBoard on Metal; gpu_recover proven)

- `gpu_recover=1` hardware-proven: a hung iconservicesagent submission (fence 403, the
  GMEM=1 run) was reset and the run went on (`THE 3D CORE IS RECOVERED (1 time in this
  run)`, later submits ok). A second hang in that same run was NOT recoverable (below).
- iconservicesagent on Metal (out of `metal_not`): 51 submits all ok, 0 hangs, and 0 of the
  `Failed to create a flatten representation` aborts -- those aborts only happen when it has
  NO device. Yet Settings' Wi-Fi, Bluetooth, Battery, Camera, Control Center rows are still
  blank, the same rows every boot, while Airplane Mode, General, Accessibility, Appearance,
  Display & Brightness, Search, Siri, Wallpaper, Notifications and Game Center have icons.
  So the blank rows are neither a device-grant nor a flatten problem.
- `metal_gmem=1` (with `metal_gmem_off=69632`) is a regression: iconservicesagent stalls the
  CP (fence 403, recovered) then faults the SMMU at 0x265f8740 syndrome 0x1f0013 in its own
  live buf 18 `base=0x265e0000 mapped=0x18000 span=0x20000 off=0x18740` -- the access is past
  the buffer's mapped size but inside its 64 KiB-rounded VA span: `darwin_gpu_address()`
  reserves `gpu_address_span(size)` while BoardGPU.cpp's map loop maps only `size`, so every
  span's tail is reserved but unmapped. Recovery then failed (`THE 3D CORE DOES NOT TAKE
  COMMANDS AGAIN`, a second refusal at 0x62af35480) and the GPU was given up for the run.
  Kept OFF (`metal_gmem=0`) until the mapping covers the span.
- None of the three documented icon conditions explains the blank rows yet: sysmem coverage
  ordering is unconditional on a7xx (render.cpp takes FLUSH_PER_OVERLAP_AND_OVERWRITE for
  isA7xx() before orderedSysmem), linked functions were not dropped (cap 16, no "was not
  taken"), and no stitched library was ever requested in any of these runs.
- SpringBoard on Metal: TEST 2026-12-26, this boot -- unlock animation, App Library and the
  keyboard background to be judged on hardware.

## Snapshot 2026-12-23 (baseline verified via adb + ssh)

- Display presenting: 51-52 frames per 5 s window (10 Hz idle clock),
  Metal/Adreno submissions past #2794, 0 SMMU refusals, 0 hangs, no panic.
- Baseline GPU wait: ~4.5-4.7 ms/frame idle, ~30-60 ms/frame on wake (20-45 fps,
  longest 84-89 ms). `adreno` clock 550 MHz, GPU temp 49.9-63.4 C.
- Active Metal clients observed: `backboardd`, `MercuryPosterExtension`,
  `Preferences` (device label currently says `Adreno 642L` for chip `0x43030b00`).
- `CollectionsPoster` alive (PID 311) with no crash-loop.
- SpringBoard + iconservicesagent + WidgetRenderer still excluded from
  Metal (`metal_not`) — testing removal one at a time next.
- GMEM and UBWC render targets OFF (`metal_gmem=0 metal_noubwc`).
- Overall declared-tile estimate: 25 done / 9 in progress / 63 todo
  (26% done of 97 declared). First-frame chain is complete; the long
  tail is coverage, correctness, perf and power.

## A. GPU bring-up (adreno.c steps 1-21)

- [x] Step 1 GCC clocks + RPMh gfx/cx/mx votes
- [~] Step 2 qfprom fuses / speed bin (hangs, skipped via adreno_skip)
- [x] Step 3 gpucc (cliffs-gpucc 0x3d90000) register access
- [x] Step 4 CX GDSC on (gen7 GDSCR offsets)
- [x] Step 5 GPU clocks on (cxo, hub; cx_gmu status odd, RCGR skipped)
- [x] Step 6 GMU register reads (base alive)
- [x] Step 7 GMU RPMh channel
- [x] Step 8/9 SMMU IDs + translation context
- [x] Step 10/13 GMU memory + HFI queues memory
- [x] Step 11 TrustZone PAS list check (look-only; skipped via `adreno_skip` bit 11 in normal boot)
- [x] Step 12 Zap shader signature authenticate (look-only; skipped via `adreno_skip` bit 12; auth runs in step 19)
- [x] Step 14 GMU firmware load (gen71100_gmu.bin) + version readback
- [x] Step 15 GMU start / reset out
- [x] Step 16 HFI message queues up
- [x] Step 17 GX power + speed request (550 MHz seen in log)
- [x] Step 18 Ring + SQE microcode (gen71100_sqe.fw), stream1 off
- [x] Step 19 Zap shader load (TZ authenticated, PASS 2026-12-22)
- [x] Step 20 Command processor start
- [x] Step 21 Secure mode out / kept for system (`adreno_keep=1`)
- [~] qfprom offsets verified, adreno_skip bits removed one by one (2026-12-30 audit: `adreno_skip=6148` = `0x1804` = bits `2`/`11`/`12`; step `10` GMU memory is already enabled; steps `11`/`12` are look-only diagnostics; step `2` `qfprom` hangs on `cliffs`/SM8635)
- [x] Privileged-only ring & fence SMMU isolation (`gpu_private=1`, `CP_APRIV_CNTL=0x6e`, `PTE_GMU`): **LIVE-VERIFIED 2026-12-30 (`ac9e66c9bc97...`)** — `gputest` `43/45 PASS`, `submits=2275 done_fence=2275 recoveries=0`, `0` SMMU faults
- [ ] RCGR clock rate control (sm8650 offsets hang on cliffs)
- [ ] Full clock cluster enable (wider cluster crashed/restart-looped)
- [~] Stream 1 (second ring/context) enabled (2026-12-30: `adreno_stream1=2` triggered immediate loader restart on `24904e52cc35...` before SSH/adb; reverted to `adreno_stream1=0` on `da2d40e94c17...`; needs A735/cliffs SMMU stream-ID & LPAC context check)
- [x] GPU reset / hang recovery (`gpu_recover=1` verified on `chenfeng` 2026-12-26: hung fence 403 reset & recovered, `THE 3D CORE IS RECOVERED (1 time in this run)`, later submits ok)
- [ ] Clean GPU stop/start across sleep-wake and reboot

## B. Metal / IOGPU translation (Apple-facing)

- [x] Metal device creation for non-excluded processes
- [x] Command buffer submit -> PM4 IBs (submits >2410 in a boot)
- [x] IOSurface-backed render targets presented to framebuffer
- [x] SpringBoard on Metal (2026-12-26: **ENABLED (`metal_not=` empty) & VERIFIED** on `886f2a2d...` with `metal_gmem=1` + 6-SP `privateMemory` — `SpringBoard[30]` (`fence 556`–`643`), `WidgetRenderer_Default[276]` (`fence 768`–`1033`), `iconservicesagent[196]` (`fence 357`–`932`), and `backboardd` all clean: **0 hangs, 0 recoveries, 0 SMMU faults**!)
- [x] iconservicesagent on Metal (2026-12-26: **FIXED & VERIFIED** on `c5fae0ba...` — `CommandQueue::privateMemory()` hardcoded A635's `kSpCores = 2` (`0x400000`), overflowing on A735's 3+ SP cores into adjacent/unmapped VA (`SMMU 0x80000402/0x80000408, WNR=1`). Raising to `6` SP cores on A7xx + zeroing `+0x8000` shader tail eliminated ALL early-boot `iconservicesagent` hangs (`fence 7`–`410` clean, 0 hangs, 0 recoveries, 0 SMMU faults).)
- [x] WidgetRenderer_Default on Metal (2026-12-26: **FIXED & VERIFIED** on `14c0a7db...` with `metal_gmem=1` + 6-SP `privateMemory` fix — `fence 514`–`582` clean, 0 hangs, 0 recoveries, 0 SMMU faults!)
- [x] CollectionsPoster on Metal (verified live on `ba4f144d7e34...`: PID `327` alive alongside `SpringBoard[30]`, `backboardd[35]`, `chronod[55]`, `PosterBoard[128]`, `iconservicesagent[191]`, `WidgetRenderer_Default[292]`; 0 crash-loops, 0 hangs, 0 SMMU faults)
- [x] Runtime-called extractor: log unimplemented Metal/IOGPU calls (`hm_refusal()` via `-forwardInvocation:` in `ArcturusEngineCA.m` logs `(class, selector, caller)` once + powers-of-two counts; live `dmesg` on `59ba0a9df831...`: **0** `ArcturusEngine` refusals)
- [ ] Dyld-cache symbol extractor for full declared Metal API list
- [x] Compute pipelines (kernels, threadgroups, barriers) — 2026-12-26 **FIXED & HARDWARE-VERIFIED (`42/45 gputest PASS`, `9/9 ssbo-probe PASS`, 0 hangs, 0 SMMU faults)!**
  - **Root cause #1 (`pm4.cpp`):** remapped A735 `REG_A6XX_SP_CS_IBO` `0xa9f2 -> 0xa9f8`, `0xa9f3 -> 0xa9f9` (8 bindless bases on A7xx/A8xx).
  - **Root cause #2 (`compiler.cpp` + `compute.cpp` + `kernel.hpp` + `compute.hpp`):** lowered A7xx compute SSBO `load_ssbo`/`store_ssbo`/`ssbo_atomic`/`ssbo_atomic_swap` to 64-bit `ldg`/`stg`/`atomic.g` reading each buffer's GPU VA from a dedicated `ssboAddrsUbo` (`kTableSsboAddrsAt = 7168`), completely bypassing latched `ST6_IBO` slots!
  - **Verified `gputest`:** `compute_gradient` **PASS**, `compute_buffer` **PASS** (`v0=1 v100=301 v1023=3070`), `compute_atomics` **PASS** (`count=256`), `compute_ssbo_rebind` **PASS** (`b2[0]=1 b2[100]=301 b1[0]=deadbeef`). Also ran real iOS `compute_average_luma` and `compute_sum_luma` cleanly!
  - **Verified `ssbo-probe`:** **9/9 PASS** (`first_sentinel`, `same_buffer_again`, `new_buffer`, `check_first_again=0xcafe0000` untouched, `dispatch_threads`, `buffer_index1`, `offset256`, `small_1x64`, `atomics_new=256`, `private_blit`).
  - **CRITICAL PACKAGING TRAP FIXED:** `tmp/chenfeng/EFI/OC/` has **THREE** copies of `root.apfs` (`Kernel/root.apfs`, `RamDisk/root.apfs`, `Darwin/root.apfs`). Always copy fresh `root26-darwin.apfs` to **all three** before running `opencore dual`!
- [x] Blit / copy / fill encoders full coverage (`blit_copy`, `blit_fill_buffer`, `mipmap_generate` PASS + `optimizeContentsForGPUAccess:`/`CPUAccess:`/`optimizeIndirectCommandBuffer:` added & verified on `999494a82dfb...`)
- [x] Render encoder state: depth/stencil, blending, MSAA resolve (`msaa4_resolve`, `layers_composite_blending`, `depth_stencil_state`, `viewport_scissor_cull` all PASS on `60d8c9bd0ebb...`)
- [~] Texture formats: ASTC, ETC2, BC, YUV/biplanar, sRGB, HDR10 (RGBA8/BGRA8/RGBA16F/R8/RG8/RGB10A2/sRGB/Depth32F + ASTC/ETC2 family + YUV + HDR PASS on `60d8c9bd0ebb...`; BC/HDR10 unverified)
- [x] Samplers, mipmaps, anisotropic filtering (`texture_sample`, `mipmap_generate`, `blur_kernel`, `derivatives` PASS on `60d8c9bd0ebb...`)
- [~] Argument buffers, indirect command buffers (`indirect_command_buffer` PASS on `60d8c9bd0ebb...`; argument encoder from function nil)
- [x] Fences/events/timeline sync semantics vs IOGPUCommandQueue (`fence_shared_event` PASS on `60d8c9bd0ebb...`)
- [ ] AGX shader ISA forms coverage (opcode tiles, Asahi/Mesa agx)
- [x] Shader compiler cache on disk (persist across boots, invalidation) (`/private/var/db/arcturus-engine-cache` + read-only seed + `ARCTURUS_ENGINE_CACHE_BUILD` / `arcturus_engine_cache_prune()`; verified live on `chenfeng`: 2,467+ persisted stages across uid `0`/`501`/`276`)
- [ ] MetalFX upscaling, ray tracing (later)
- [ ] VideoToolbox HW decode/encode surfaces (Venus codec, later)
- [ ] Camera ISP -> GPU texture path (separate, later)

## C. Adreno execution correctness + perf

- [x] GMEM tiling (2026-12-26: **ENABLED DEFAULT (`metal_gmem=1`) & VERIFIED** on `14c0a7db...` with 6-SP `privateMemory` (`754b1832`) + VA-span tail fix (`cf0c4562`) + zeroed `+0x8000` shader tail (`de1f8b48`). `backboardd`, `iconservicesagent` (`fence 6`–`699`), and `WidgetRenderer_Default` (`fence 514`–`582`) all run cleanly with **0 hangs, 0 recoveries, 0 SMMU faults**!)
- [x] UBWC compression for render targets (2026-12-26: **ENABLED & VERIFIED** on `1b1b5c05...` by dropping `metal_ubwc_rt=0`; **719+ GPU fences** across `backboardd` up to 50k words / 85 MB, `SpringBoard`, and `WidgetRenderer_Default` with **0 hangs, 0 recoveries, 0 SMMU faults**.)
- [x] UBWC for shared read-only textures (2026-12-26: **ENABLED & VERIFIED** on `e1a91cab...` / `85dd9c5` by dropping `metal_noubwc`; **394+ GPU fences**, 0 hangs, 0 recoveries, 0 SMMU faults. Scanout UBWC still separate.)
- [x] LRZ / early-Z, HSR hidden-surface removal (2026-12-30: **ENABLED DEFAULT (`metal_lrz=1`) & LIVE-VERIFIED** on `16165148eb43...` — fixed `GRAS_LRZ_BUFFER_PITCH.PITCH` entry units (`lrzLayout.pitch / 2u` per Mesa `fdl6_lrz_layout_init`), `LRZ_DIR_LE=1`/`LRZ_DIR_GE=2`, `A7XX_GRAS_LRZ_DEPTH_BUFFER_INFO` `0x8113=DEPTH6_32`, and ARM64 `dc civac`+`dsb sy`. Both **`LESS`** (`1960–2071 µs` vs `2209–2553 µs`, **`center_px=ff1b00ff`**) and **`GREATER`** (`1898–2041 µs` vs `2271–3174 µs`, **`center_px=ff1b00ff`**) are bit-exact & ~18–19% faster steady-state (~2.5× faster cold pass)! **`gputest` `43/45` PASS, `0` recoveries**)
- [x] Tile binning correctness (2026-12-29: **ENABLED (`metal_gmem_binning=1`) & VERIFIED** on `fba21e30c128...` and `60d8c9bd0ebb...` on top of `77392c4a` (`A7XX_RB_CCU_CNTL=0x69u`) + `PC_MODE_CNTL=0x1f1f` + DVFS + UBWC: `gputest` `GPUTEST_DONE` (43/45, **`41–171 µs`**), **`56.7–61.6 fps`**, thermal **`55.9 C`**, **0 hangs, 0 SMMU faults, 0 binning fallbacks, no new glitches or flickering**.)
- [x] Indirect Command Buffer (render + compute: `ArcturusIndirectCommandBuffer`, `ArcturusIndirectRenderCommand`, `ArcturusIndirectComputeCommand`, indirect-range `executeCommandsInBuffer:` in `83be6df0`/`ab263839`/`132632f4`; **`gputest: 43 / 45 PASS`** verified over SSH on `2eee6069...`).
- [x] `ArcturusTexture` & `ArcturusBuffer` backing getters (`isCompressed`, `isShareable`, `numFaces` in `44fd1e34`; `buffer`/`bufferOffset`/`rootResource` in `ab263839`; `heap`/`heapOffset` in `a59f361f`; `responsibleProcess` in `132632f4`). Coverage: `A735/A7xx Branches` **`80/80`**, `PM4/CP` **`154/154`**, `Pixel Formats` **`115/115`**, `ArcturusIndirectCommandBuffer` **`12/12`**, `ArcturusBuffer` **`26/28` (92.9%)**, `ArcturusTexture` **`78/92` (84.8%)**.
- [~] Visual polish queue (parked per user, from 2026-12-26 photos + 2:08 video `VID-20261226-WA0008.mp4` + 2026-12-30 screenshots `glass.png`/`glass2.png`): Control Center Liquid Glass fluctuates frosted ↔ 100% transparent (rims stay crisp) when Wi-Fi popup opens; Wi-Fi popup & Settings scroll double-draw mid-motion; App Library A–Z list blurs cleanly when settled (`glass2.png`) but breaks mid-swipe (`glass.png`, sharp folders visible behind A–Z list); Today View/Home Screen widgets show blank cutout bars (snap clean on lock/wake). **9 controlled tests all ruled out (same symptom in all 9):** `metal_gmem_binning=0` (fixed CC/Island flicker, kept `0`), `metal_ubwc_rt=0`, `metal_gmem=0` (pure sysmem), `metal_nospec`, `metal_noubwc`, `metal_gmem_off=4352` (`metal_paths=0`), disabling `hm_memoryless_take()` pool recycling, **`darwin-nodedup` (`dedupRegs=OFF`, 2026-12-30)**, and **`metal_not=SpringBoard` (2026-12-30, `572a4770dab5...`)**. Proves the mid-swipe glass break is inside **`backboardd`** (CoreAnimation / QuartzCore on Metal). `MiniIOMobileFramebuffer` reports **`0` swaps before GPU work**. Fixed `PC_CCU_RESOLVE_TS` 4-word barrier (`5d636ed1`, locked `59.8–60.1 FPS`, `0 over 34 ms`). Next diagnostic: inspect `backboardd` `VfxU10Xh+Timg*` / `CABackdropLayer` shader lowering in `air_to_nir.c` / `ir3` or test `metal_not=backboardd`.
- [x] Lock screen minor line flicker/glitch (2026-12-29: **FIXED & VERIFIED** by `77392c4a` (`A7XX_RB_CCU_CNTL=0x69u`, `RB_UNKNOWN_8E09=0x7u`) + `d07be418` (`gmemShare` underflow fix) + `38b80690` (`CACHE_CLEAN`+`WAIT_MEM_WRITES`); confirmed clean on `metal_gmem=1` + `metal_gmem_binning=1` + UBWC + `PC_MODE_CNTL=0x1f1f`.)
- [x] deferEnd / frame pacing at 60/90/120 Hz (2026-12-29: **LIVE-VERIFIED** on `c57dd8b929c5...` with `fb_hz=120 fb_beat=1` — **`300/384`**, **`182/242`** frames cleanly paced on the 120 Hz refresh beat (`3.6–5.2 ms` lead), **`100%` (`384/384`) zero-copy scanout**, peak **`123.1 fps`** at `1100 MHz`, **`0` underruns, `0` missed flushes, `0` recoveries, `57.0 C`, no new issue**)
- [x] GPU frequency scaling policy (2026-12-29: **VERIFIED** on `f6517e459d52...` — exact 5-step `chenfeng` `qcom,gpu-pwrlevels` OPP table (`255/500/736/900/1100 MHz` ↔ `gfx.lvl 56/128/256/384/432`), automatic DVFS (`kern.darwin.gpu_dvfs=1`, `255 ↔ 500 ↔ 1100 MHz`) + DDR BCM scaling (`bw 1↔2↔3`) + `1,003.3 fps` (`0.997 ms`) `1024×1024` Metal blur (+23.9% over `850 MHz`), **`0` recoveries, `56.3 C` idle**)
- [x] GPU power collapse / clock gating when idle (battery) (2026-12-29: **LIVE-VERIFIED** on `06b51a53ea2e...` — exact Gen7 IFPC from `chenfeng` `msm_kgsl.ko` `gen7_hfi_send_ifpc_feature_ctrl`: `HFI_FEATURE_CTRL` msg `11`, feature `9`, `enable=1`, hyst `0x1680` / `300 µs`; **`the GMU accepts enable IFPC`**, `submits=4060`, `94` DVFS+BW switches, `230/230` scanout, `0` underruns, `0` faults, `0` recoveries, `61.0 C`)
- [x] Bandwidth: DDR vote interaction, bus scaling (BCM votes) (2026-12-29: **LIVE-VERIFIED** on `edd8cb82f68e...` — 4-level GMU `HFI_BW_TABLE` (`SH0`/`MC0`/`ACV`, `BCM_VOTE` `512/1024`, `2048/4096`, `4096/8192`) coupled to GPU OPP in `adreno_set_speed()` (`220↔550↔850 MHz` ↔ `bw 1↔2↔3`, `adreno_bw=0` kill switch); **`57` live switches, `283/283` scanout, `0` underruns, `0` faults, `0` recoveries**)
- [x] Perf counters / profiling hooks (`kern.darwin.gpu_stats` R/O sysctl in `adreno.c`: `submits`, `done_fence`, `last_fence`, `recoveries`, `dvfs_switches`, `mhz`, `max_idx`, `dvfs`, `idle_ms` + `gpu_log=1` / `gpulog=1`)
- [ ] Long-run stability: hours of UI, memory leak / surface churn
- [~] App coverage: Safari/WebKit GPU, Maps, Photos, games, BGMI-class (2026-12-29 live sweep on `edd8cb82f68e...`: `backboardd` `1192`, `MercuryPosterExtension` `117`, `Games` `83`, `iconservicesagent` `49`, `SpringBoard` `11` `GPUCALL ok:true`, `0` failures; `chronod`/`PosterBoard`/`CollectionsPoster`/`AegirPoster`/`ClockPoster`/`WeatherPoster`/`PhotosPoster`/`Spotlight` + 12 widgets alive with 0 crash-loops; interactive Safari/Maps/Photos/BGMI-class game testing pending)
- [x] Safari css-filter full-screen blur / `devdrm.xyz` (2027-01-01, `hakios-xnu-kernel` **`131e33c4`**, image `f4be784c...`): kept `featureProfile = 1` for `com.apple.WebKit.GPU` and scoped `supportsFamily:1004` (`Apple4`) to `ANGLE` callers via `backtrace()`/`dladdr()`, returning `NO` to `QuartzCore`. **LIVE-VERIFIED:** `https://devdrm.xyz` loads, scrolls, reloads, and handles taps with **0** `downsample_8_compute` / `imageblock` / `coreanimation(13)` / `Metal failed` crashes (`dd2.png`, `dd4.png`, `dd5.png`), and **WebGL 2.0 regression test passes** (`webgl2:true`, `lost:false`, `err:0`, `px:[26,204,76,255]`, `vao:true`, `tex3d:true`, `wgl2.png`).
- [x] Benchmarks vs software rendering (2026-12-29 on `edd8cb82f68e...`: `1024×1024` 3×3 RGBA blur ×20 — **CPU `16.715 ms` (`59.8 fps`) vs Adreno 735 Metal GPU `1.234 ms` (`810.1 fps`, raw CB `1.058–1.198 ms`) = `13.54×` speedup**; 45-scene `gputest` `43/45 PASS`, 30 timed CBs total **`3.495 ms`** (`54–484 µs`, median `87 µs`), `51.1 C`, `0` recoveries)

## D. DPU / display pipeline

- [x] Scanout framebuffer 828x1792 logical, panel lit, present path
- [x] MIPI DSI panel init from bootloader handoff
- [x] Software composition fallback (CoreAnimation render server)
- [x] Backlight: MIPI DCS hardware brightness (`backlight: board chenfeng, backend dcs, 15..16383, 2 bytes MSB first, command mode` verified live 2026-12-29 on `0ca56866fdfa...`)
- [~] Display mode / AlwaysOnLive / panel off-on transitions
- [x] Triple-buffered hardware DPU `fb_flip` (split-LM dual VIG pipes `vig0` `0x0ae05000` + `vig1` `0x0ae07000`, `ctl0` `0x0ae16000`, `flip-region=0x2b00000`, `display-scan` + `dispcc` `0x10000` map): **LIVE-VERIFIED 2026-12-29 (`23802a4d8a17...`)** — 3× `13312 KB` buffers at `0xe3940000`/`0xeb800000`/`0xec500000`, **`2,999–4,957 µs`** driver time (down from `6,752–8,353 µs`), **`0` flushes not taken, `0` underruns, `0` swaps before GPU work, no new glitches**!
- [x] Zero-copy dual-pipe QSEED3 direct `fb_scanout` (`SCANOUT_SLOTS=12`, strict `backboardd` + `PurpleGfxMem` filter, `vig0`+`vig1` hardware bilinear scaling `828×1792 → 1236×2750`): **LIVE-VERIFIED 2026-12-30 (`c11ee93c9062...`)** — **`100%` (`329/329`, `239/239`, `216/216`, `102/102`×6)** zero-copy direct scanout, **`12–17 µs`** driver time, **`0` underruns, `0` missed flushes, `0` `scanout miss:`, `0` horizontal shake**!
- [~] Native resolution scanout 1236x2750 (no upscale) (2026-12-29: hardware 1:1 verified on `d93f7f37197f...` — `8×13840 KB` slots, `0x200000 0x200000`, `100%` `209/209` scanout, `104.7 fps`, `0` underruns; **reverted for UI layout** because `iPhone12,1` `MobileGestalt` hardcodes `@2x` → `618×1375` pt "iPad spacing" even with `fbscale=3`; needs `@3x` identity switch `iPhone14,5`/`15,2` for normal iPhone proportions!)
- [ ] DPU planes: multiple hardware layers, overlay composition
- [ ] Hardware composer (HWC-equivalent) vs GPU composition decision
- [ ] DSC (display stream compression) if panel link needs it
- [x] Refresh rate switching >60 Hz / `fb_hz=120` (2026-12-29: **LIVE-VERIFIED** on `0ca56866fdfa...` — `364 frames in 5002 ms` / **`72 fps` average, `63 fps` burst**, `364/364` zero-copy scanout, **`0` underruns, `0` missed flushes**, **`53.5 C`**, no new glitches; VRR/LTPO still pending)
- [ ] HDR / EDR, Display P3 wide colour, colour management pipeline
- [ ] Gamma / colour correction LUTs, night shift / true tone hooks
- [ ] AOD always-on display low-power mode
- [ ] Tearing / vsync fence correctness, frame deadline misses = 0
- [x] Rotation / orientation change without glitch (`ArcturusTexture -rotation` fixed 2026-12-29 to return `_turn` instead of `0`; live-verified `3e16bce0ef34...`, `1458` `GPUCALL ok:true`, 0 faults)
- [~] Screenshot / screen recording capture path (`MiniIOMobileFramebuffer` selector `200` screenshot capture with cache clean+invalidate works; screen recording pending)
- [ ] External display / USB-C DP alt-mode (hardware permitting)
- [ ] Panel self-refresh, partial update (dirty rects)
- [ ] Brightness: auto-brightness ALS curve, PWM/DC dimming, HBM
- [ ] Boot logo -> lock screen handoff without glitch strip
- [~] Display power sequencing on sleep/wake, ESD recovery (2026-12-30: **double-tap to wake + MIPI DCS `0x28`/`0x29` (`bl_dcs_sleep=1`) LIVE-VERIFIED** on `b3ccf3889ae6...`: power button turns display off, double-tap wakes cleanly at `shown=337 raw=1526` with `0` `NOT SENT` / controller errors; `inject_backlight.c` native idle timer enabled with `sb_idle_hold=1` opt-in & `bl_trace=1` logging; Auto-Lock >60s & ESD recovery pending)

## E. Power, thermal, system integration

- [x] GPU thermal sensors read (`adreno: tsens1 is at 0xc229000`, `gpuss-0..3` sensors `8..11`, **`50.1–68.8 C`** live readings — fixed 2027-01-01 from wrong `0xc228000` sensors `1..2` = `cpuss-0`/`cpuss-1` which hit `90–92 C`!), `thermal=2` active policy (`held back 3 of 14` verified on `60d8c9bd0ebb...`)
- [x] Thermal throttling curve for GPU + DPU under sustained load (2026-12-29: hysteretic `tsens1` curve in `adreno.c`: `>=78 C → 550 MHz`, `>=86 C → 220 MHz`, `<=70 C → full`, sysctls `kern.darwin.gpu_thermal_throttle` + `kern.darwin.gpu_temp_c10`)
- [x] Battery drain measurement: GPU UI vs software UI (2026-12-30 live `battmgr` on `0d7c9d9e5c72...` at `120 Hz` / `1100 MHz` / `LRZ=1` / `IFPC`: **`1,193–1,207 mA @ 3.831–3.838 V = 4.58–4.62 W`** active UI, **`1,306 mA @ 3.862 V = 5.04 W`** boot burst, battery `34.5–39.4 C`, USB in `4.69 V @ 359 mA = 1.68 W`; prior pre-120Hz/pre-IFPC baseline was `893 mA @ 3.904 V = 3.49 W`)
- [ ] Suspend/resume with GPU context preserved or rebuilt
- [x] Watchdog: GPU hang must not hang whole phone (`gpu_recover=1` bounded by `GPU_RECOVERIES=64`, `core_bus_halt()`, `GPUFAULT` dump; proven live on fence 403)
- [x] SMMU fault handling + reporting (`space_faulted()` in `adreno.c` logs `status`/`addr`/`syn` + structured `GPUFAULT {"v":1,"event":"smmu",...}`, zero silent refusals)
- [x] Memory pressure: surface allocation failure paths (`MiniIOSurface.cpp` releases `s`, logs `gSurfaceBytes >> 20`, and returns `kIOReturnNoMemory` cleanly on every OOM/prepare failure)
- [x] Multi-process fairness (`kern.darwin.gpu_fair_ms: 30` in `BoardGPU.cpp`; stress-tested live with 3 concurrent `gputest` processes alongside SpringBoard/backboardd: `gt1/gt2/gt3` all `43/45 PASS`, `submits=2523 done_fence=2523 recoveries=0`, `68.9 C`)
- [ ] Upstream PRs for hardware-proven pieces only (user rule)

## F. Missed / easy to forget

- [x] Firmware file provenance + version pinning (`workspace-files/chenfeng-fw/gpu/` + `root26-darwin-tree/fw/gen71100_*`, live-verified loading `gen71100_*` on `ba4f144d7e34...`: `gen71100_gmu.bin` `80680B` `435c7bac...`, `gen71100_sqe.fw` `66036B` `b6df660d...`, `gen71100_zap.mbn` `12088B` `586ee061...`)
- [x] `adreno_skip=6148` (`0x1804`) bit audit: bit 2 = step 2 (qfprom fuses, hangs on chenfeng), bit 11 = step 11 (TrustZone look-only), bit 12 = step 12 (zap sig look-only; real auth is step 19)
- [x] Config.plist is tracked now (`04781ce` / `d81b25c`) — GPU args verified & documented in `GPU-TESTING.md` and `GPU-TRACKER.md`
- [x] Crash logs: GPU fault dump to adb log for post-mortem (`GPUFAULT` JSON dump in `adreno.c:darwin_gpu_recover()`, verified compiled & running on `0c04c544f54a...`)
- [ ] Deterministic compose hash (timestamps make hashes differ)
- [x] Test matrix script: boot, fps window, submit count, glitch check (`tools/gpu-test-matrix.sh` verified live: `PASS=43 FAIL=2`, `GPUCALL ok=1599 fail=0 faults/recoveries=0`, `59.9 fps`)
- [ ] iPhone14,5 identity switch impact on Metal feature set (later)
- [ ] Accessibility: reduce motion / transparency fallback paths
- [x] Low Power Mode GPU caps (`kern.darwin.gpu_max_speed` R/W `1..gpu_levels-1` in `adreno.c`; verified live on `chenfeng`: `850 MHz → max=2 clamps to 550 MHz → restore max=3 → 220 MHz`)

## Next order (suggested)

1. Remove SpringBoard/iconservices/WidgetRenderer from `metal_not`
   one at a time, fps + glitch check each.
2. GMEM binning on, then UBWC render targets, measure fps/power.
3. Runtime-called extractor -> real coverage denominator.
4. Backlight hardware verify + native-res scanout.
5. Hang recovery + sleep/wake, then app coverage sweep.

## Testing

- Harness + call logger + guide: GPU-TESTING.md + gpu-test/. Expanded 2026-12-23 to 41 scenes, SSH run as /tmp/Games: 36 PASS (device, clear, triangle, varyings, rounded corners, opacity, shadow, blur, scrolling list, glyph atlas, YUV, HDR values, math, derivatives, texture sample, mipmaps, vertex/index/instancing, 8 formats, ASTC/ETC2 family, MSAA4, layers/blending, depth/stencil, viewport/scissor/cull, compute gradient texture, blit copy/fill, large 4096 texture, Safari layer tree, fence/shared event). FAIL: compute_buffer + compute_atomics (SSBO writes zero, submit ok), indirect_command_buffer (not implemented in plug-in), tessellation/raytracing support absent. GPUCALL submits ok, no fail in run.

- SSBO fix 2026-12-23: first SSBO dispatch wrote, later dispatches wrote through stale IBO descriptor into first buffer (probe: sentinel buf0 overwritten, new buffers zero). Cause: descriptor table slab reused at same GPU address, CACHE_INVALIDATE was after CP_LOAD_STATE6 IBO load. Fix in kernel graphics/arcturus/src/compute.cpp: CACHE_INVALIDATE before state loads. Runtime rebuilt, small root SETUP=0+var tmpl, dual image 43654223... composed, flash pending Android volume-up, then iOS press nothing, rerun gputest compute_buffer/atomics.

- SSBO rerun 2026-12-23 23:15 IST after flash 43654223: gputest SSH /tmp/Games 36 PASS / 5 FAIL same. compute_buffer FAIL v0/v100/v1023=0, compute_atomics FAIL count=0, indirect/tessellation/raytracing FAIL. GPUCALL 2496 ok / 0 fail. CACHE_INVALIDATE-before-load fix did NOT fix on hardware; stale descriptor hypothesis incomplete or runtime in image not updated. Next debug SSBO binding/visibility.

- 2026-12-23 23:23: SSBO probe pattern first buffer(0) PASS / new buffer(0) FAIL / buffer(1) PASS;
  direct-IBO fix + Arcturus dialog-off-by-default built in image a9126cd6..., flash pending.
- 2026-12-23 23:30 rerun after flash a9126cd6: dialog off (arcturus_hud=0,
  warmup auto-preloaded 1117 stages; visual confirm pending). SSBO direct-IBO
  REGRESSED compute: gputest 35 PASS / 6 FAIL (compute_gradient now FAIL too),
  ssbo-probe all zero incl first_sentinel + buffer_index1. GPUCALL 1746 ok/0 fail.
  Next: revert/fix direct-IBO, restore stale-descriptor baseline, re-probe.

- 2026-12-23 23:36 SSBO direct-IBO reverted to baseline indirect IBO +
  CACHE_INVALIDATE-before-loads (compute.cpp diff now only that event).
  Dialog-off kept (arcturus_hud=0, warmup auto). Investigation: slab/fence
  recycling is sound (command.cpp finish(): slabs returned only after fence
  wait, before handlers; piece tables 8 KiB from reused 256 KiB slab, first
  table same GPU address across command buffers). HLSQ_INVALIDATE_CMD already
  includes CS_IBO before loads; CACHE_INVALIDATE (A7XX event 51) before loads
  did not fix slot0. Suspects, unproven: address/slot-keyed HLSQ descriptor
  cache not dropped by CS_IBO bit, CP_LOAD_STATE6 ordering needs WFI after
  HLSQ/CACHE invalidate (render batch-start does WFI, compute does not), or
  SP_CS_IBO base must change to force reload. Next probes one at a time:
  (1) WFI after invalidates, (2) full hlsqInvalidateCmdAll bindless bits,
  (3) rotate compute table address/offset per dispatch. Do NOT retry direct
  ST6_IBO (regressed compute all-zero). Baseline image bf9269f1... composed
  (root fe358b0f... x3 EFI), flash pending Android volume-up, iOS press
  nothing, expect back to 36 PASS / 5 FAIL + no dialog.
- 2026-12-23 23:41 baseline bf9269f1 flashed+verified, iOS press
  nothing, arcturus_hud=0 warmup 1178 stages auto, GPUCALL ok.
  gputest SSH /tmp/Games 37 PASS / 5 FAIL of 42 (compute_gradient
  PASS again; FAIL compute_buffer/atomics SSBO zero, indirect,
  tessellation, raytracing). ssbo-probe baseline restored
  (first/same/index1 write, new buffer(0) stale). SSBO tile open.

- 2026-12-26 Session Handoff (commits: `hakios-xnu-kernel` `cf0c4562`, `xnu-uefi` `0d17e88`):
  - **Coverage map (AnyPS5-style):** `tools/gpu-coverage.py` -> `tmp/gpu-coverage.json` + `tmp/gpu-coverage.html`. Note: `Pixel Formats (texture.cpp)` extractor currently reports `0/0` and needs regex update so the denominator includes all pixel formats.
  - **Device SSH toolkit:** `tools/ios-sh-tools/main.c` compiled to `/private/var/darwin/dsh-tools` with 32 applets symlinked in `/private/var/darwin/bin` (`ls`, `cat`, `cp`, `mv`, `rm`, `mkdir`, `ln`, `chmod`, `head`, `tail`, `wc`, `grep`, `find`, `df`, `stat`, `kill`, etc.; `/var/root/.profile` updates `PATH`). Persistent on `/private/var` (181 GB free), zero change to `dual-flash.img`.
  - **Verified fixes (`cf0c4562`):**
    1. `drivers/iokit/BoardGPU.cpp`: VA-span tail fix (`gpuVaSpan` 64 KiB round-up + shared zeroed 4 KiB read-only tail page + unmap `gpuVaSpan`). Result: **0 SMMU faults**.
    2. `graphics/arcturus/src/pm4.cpp`: A735 `SP_CS_IBO` remap `0xa9f2 -> 0xa9f8`, `0xa9f3 -> 0xa9f9` (8 bindless bases on A7xx/A8xx). Result: **`compute_gradient` PASS (`39/45`)** and **`iconservicesagent` `10637`-word CP hang gone** (0 hangs, 0 recoveries).
    3. `PerfPowerServices` re-enabled in `0006-bsd-process.patch` (`exec_deny` default `""`), `mkjobs.py`, and `root26-darwin.sh`. Manual run over SSH verified `0.0% CPU` (`0:00.02` in 5s, thermal `52.7 C`). Pending next `ufs_darwin` rootfs rebuild to restore `/System/Library/LaunchDaemons/com.apple.PerfPowerServices.plist` (currently RO on booted device).
  - **Boot-args:** trimmed unused `soc_mpss_*` / `modem_ipa_fw=0` while `modem_step=0` -> **`713` chars** (~`891/1023` after loader append, 132 chars headroom). Includes `metal_procs=gputest exec_deny=`.
  - **Wi-Fi auto-join finding:** flipped `Enable5GhzAutoJoinScan: False -> True` in `/var/preferences/SystemConfiguration/com.apple.wifi.plist` (preserved by `wifid`), yet cold-boot auto-join still fails on **both 5 GHz and 2.4 GHz**. Next clue: `wifid` logs `Invalid driver cache[...]` and `err -3903` capability ioctls.
  - **Device identity / Dynamic Island:** `chenfeng` dual-camera pill dialed in live via `/private/var/darwin/island.cfg` and saved in `tmp/chenfeng/EFI/OC/config.plist` as **`island_px=33,282,82`** (`108.10 x 30.61 pt, 12.32 pt from top`).
  - **Next immediate tasks (in order):**
    1. Fix `Pixel Formats (texture.cpp)` extractor in `tools/gpu-coverage.py` so the full coverage map has zero blind spots.
    2. Wire A7xx compute bindless descriptor sets (`SP_CS_BINDLESS_BASE[0]` at `0xa9e8`) or lower compute SSBOs to 64-bit `ldg`/`stg` pointers to fix the last 3 `gputest` SSBO failures (`compute_buffer`, `compute_atomics`, `compute_ssbo_rebind`).
    3. Test `metal_gmem=1` (should no longer fault at VA-span tail) and pulling `WidgetRenderer_Default` out of `metal_not`.
    4. ~~Diagnose blank Settings icon rows~~ — **VERIFIED 2026-12-31** (rendering correctly on rebuilt iOS 27.2 `24B119` + `OS4.0.2.0` dual-boot `d2738c98...`); `spaceattributiond` crash-loop (`SASupport` duplicate class) still open.
    5. Fix `wifid` `Invalid driver cache[...]` / cold-boot auto-join.
    6. Rebuild `ufs_darwin` rootfs to restore `com.apple.PerfPowerServices.plist` and confirm ~0% idle CPU under live `com.apple.powerlog.*` XPC traffic.

- 2026-12-27 Liquid Glass / Ghosting / Widget Bisect Update (kernel `d6a3acc9`, image `d90448295e4cf1f4564305c51c99ffb9b9ab2cb93ffb27817658e88ef5067806`):
  - **Fixed & pushed (`hakios-xnu-kernel` `d6a3acc9`):** `src/render.cpp` `programRegister()` now matches A7xx remapped offsets (`0xab1f`, `0xa827`, `0xa83f`, `0xa867`, `0xa898`, `0xab03`) so `appendDeduped()`/`programPart()`/`drawGroupOf()`/`mirror` handle `HLSQ_INVALIDATE_CMD` and `HLSQ_xS_CNTL` properly; removed dead duplicate `if (isA7xx())` branch inside `else`. Host tests: `324 tests, 0 failed checks`. Device `gputest`: **`43 / 45 PASS`**, `0` hangs, `0` SMMU faults, `0` refusals, `0` unsynced swaps.
  - **Additional ruled-out suspects (soft glass unchanged on ALL):**
    - `d6a3acc9` (A7xx `programRegister` offsets + `metal_not=` empty)
    - Live `/private/var/tmp/arcturus-engine-depth` = `1` (61 serialized waits, 15–30 ms each) → rules out inter-command-buffer overlap.
    - Live `/private/var/tmp/arcturus-engine-canary` → **`0 changed of 83,536 checked`**, `0` out-of-order completions, **`0 of 23,579`** pool reuse races → rules out CPU/GPU buffer mutation & pool reuse races.
    - Live `/private/var/tmp/darwin-gmem-off` = `18428931` (`WholeArea | EveryAtt | HeavyBarrier | StoreMemoryless | NoShare | NoLikely | UncondLoadStore | InlineState | UncondDraws`) → rules out all GMEM refinements & draw-state grouping.
  - **Only remaining untested areas for `backboardd` soft glass:**
    1. `dedupRegs = false` (not yet toggleable at runtime)
    2. Actual `QuartzCore` Liquid Glass / `CASDFLayer` / `glassBackground` shader lowering in `air_to_nir.c` / `ir3` (note `gputest` `glass_backdrop_light` passes)
    3. Targeted pass/shader logging while opening Control Center → Connectivity popup
  - **Note on macOS `CASyncFix`:** targets Intel iGPU FPS stalls in macOS Tahoe (not transparency/glass correctness).


- 2026-12-29 GPU coverage probe (`gpu-test/probe.m`, new beside
  `main.m`; gputest scenes untouched at 43/45): **830 pass / 154 fail /
  984 total** on hardware over Wi-Fi SSH, no flash. Log
  `gpu-test/probe-20261229-064343.log`. Breakdown: device 23/60,
  pixel formats 114/152 (SDK-generated table; BC/RGB8/RGB16/RGB32/
  422/Stencil8-alone fail, Depth24/X24 `API_UNAVAILABLE(ios)` abort in
  Metal validation if attempted), queue 7/7, command buffer 11/13,
  buffer 14/15, texture 16/20, heap 10/10, sampler 12/12, event 8/10,
  library 8/8, function 2/3, pipeline 26/35, protocol responds scan
  516/572 (renderEncoder 104/131, blit 17/27, compute 31/39, device
  124/132), exercise render 19/21, compute 8/8, blit 8/10,
  IOSurface 15/15 (incl. Metal texture from surface + readback),
  framebuffer safe 13/13 (IOMobileFramebuffer matched, CAMetalLayer
  offscreen drawable works). Fix-worthy fails: render ICB returns a
  compute command object, visibility-result pass GPU timeout, blit
  optimizeContents unrecognized, argument encoder nil, function
  tables/residency/MTL4 queue nil, shared-event handle nil,
  makeAliasable does not stick, multisample-array/texture-buffer nil,
  alphaToCoverage/One refused. Feature profile stays
  Apple1/Apple2/Common1 (sample counts 4+ report unsupported although
  MSAA4 renders). Untestable from userspace: PM4 packets/register
  state (GPUCALL log only), AIR intrinsics (sampled via shader
  compiles only), tracker tiles (declared denominator), DPU/power
  (panel/120Hz/HDR/AOD/clocks need measurement + boot args),
  presentDrawable timing, framebuffer swap/mode selectors.
  Detail + fail list: GPU-TESTING.md "Coverage probe 2026-12-29".
- css-filter tile fix narrowed to WebKit.GPU only 2027-01-01, image 67d7661c composed NOT flashed (broad NO 545d4644 black wallpaper/glass/home respring); coverage 96.3% 1215/1262.

- css-filter iter2 family-split fix composed 869d8912, not flashed, verify css-filter+home+WebGL2 after flash.

- css-filter iter2 869d8912 FAIL white 98.6% PID churn; home PASS.
