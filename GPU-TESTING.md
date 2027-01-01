# Chenfeng GPU testing — guide for humans and other AIs

Device: Xiaomi 14 Civi (chenfeng, SM8635), Adreno 735, iPhone12,1 / iOS 27.2.
Tracker: `GPU-TRACKER.md` (same folder). Harness: `gpu-test/`.
Heads when written 2026-12-23: xnu-uefi `04781ce`, kernel `33c54c32`
(+ uncommitted gpulog logger in kernel, see below).

## Snapshot 2027-01-01 — WebGL 2.0 & WebGL 1.0 (MSAA) verified on chenfeng

- Hardware: `fdbefd32...` (`boot_a`), Safari on iOS 27.2 (`com.apple.WebKit.GPU` at `featureProfile = 5`, `Apple4`).
- Test page (`http://10.146.188.244:8765/`):
  - WebGL 2.0 `{antialias: false}` & `{antialias: true}`: `lost=false`, `err=0`, `3d=2048`, `arr=2048`, `db=8`, depth test PASS.
  - WebGL 1.0 `{antialias: false}` & `{antialias: true}`: `lost=false`, `err=0`, depth test PASS, all FBO checks (`color`, `d16`, `d16s8`) `0x8cd5` complete, `maxDrawBuffers=8`, `maxColorAtt=8`.
  - **5/5 verified on `fdbefd32...` (`com.apple.WebKit.GPU 284`, 0 refusals):** `shader+UBO+inst+tex2D` PASS, `MRT` (`o0=255,0,0,255 o1=0,255,0,255`) PASS, `tex3D` (`px=20,180,250,255`) PASS, `tex2DArray` (`px=40,40,255,255`) PASS, `3D_cubes_inst_UBO_VAO` (`mid=240,120,30,255`) PASS. Original Safari test page section 5 renders `GL: WebGL 2.0` orange triangle on blue.

## Why not screenshots
Screenshots/videos are ambiguous. This system logs every GPU submission
success/fail with a machine-readable reason, and runs fixed scenes with
framebuffer hashes. Fix the exact failing call, tick the tracker tile.

## Pieces
1. **Call logger (kernel, boot-arg `gpulog=1`)**
   - `drivers/iokit/BoardGPU.cpp`: one line per submission:
     `GPUCALL {"v":1,"ok":true,"pid":N,"proc":"name","cmd":"submit","fence":N,"ibs":N,"words":N,"bos":N,"bytes":N}`
     Fail adds `"ok":false,"reason":"submit_refused"`.
   - `drivers/board/adreno.c`: driver-level fails:
     `ib_count_too_large`, `gpu_not_kept`, `gx_lost`, `ring_full`
     (with room/wanted/last_fence/done_fence).
   - Existing `gpu_log=1` still gives `tl: Q/q` timing lines. Use both:
     boot-args add `gpulog=1 gpu_log=1`. Off by default = zero overhead
     beyond one branch. Shader hash/format are NOT in kernel lines yet
     (they live in arcturus runtime) — tracker tile B, add there next.
2. **Test harness (`gpu-test/main.m`)** — Metal scenes, JSON lines:
   `GPUTEST {"v":1,"test":"clear_red","ok":true,"hash":"...","reason":""}`
   Implemented: device, clear_red, compute_gradient, blit_copy.
   Explicit FAIL `not_implemented_*`: triangle, texture_sample,
   layers_composite — implement these next, do not delete the lines.
3. **Scripts (`gpu-test/`)**: `collect-logs.sh` (adb log + parse),
   `parse_gpucall.py` (ok/fail/reasons/procs + test results),
   `frame-diff.py a.rgba b.rgba W H` (pixel diff %).

## Build
```sh
cd ~/Desktop/xnu-uefi/gpu-test && ./build.sh   # Mac, Xcode iPhoneOS SDK -> ./gputest
```
Kernel: `cd ~/Desktop/xnu-uefi && export DK=$PWD/workspace-files/darwin_kernel && tools/ios/build.sh kernel chenfeng`
then copy kernel to `tmp/chenfeng/EFI/OC/Kernel/kernel`, compose:
`boot/opencore/opencore dual tmp/chenfeng/EFI --boot workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-d6345667aa4f.img --arg darwin.keys=menu -o tmp/chenfeng/dual-flash.img`
Add `gpulog=1 gpu_log=1` to boot-args in `tmp/chenfeng/EFI/OC/config.plist`.
Working metal_not: `SpringBoard,iconservicesagent,WidgetRenderer_Default`
(no CollectionsPoster — that config stuck at logo 2026-12-23).

## Flash + run (exact order)
1. Reboot, **choose Android in boot menu**. Flash boot_a from Android
   (backup, push, sha256 verify, dd, readback verify).
2. Reboot, **press nothing -> iOS**.
3. Run harness on phone (SSH over Wi-Fi). Sign first with workspace-files/darwin_kernel/bin/ldid -S gpu-test/gputest (ldid not on PATH). IMPORTANT: Metal device hidden from non-whitelisted process names (no_metal_device; ArcturusEngine log lists them; fix = boot-arg metal_procs=gputest or metal_all=1 next flash). Without reflash scp under whitelisted name /tmp/Games and run that.
   Or embed in small image root. Capture stdout.
4. Collect: `gpu-test/collect-logs.sh /tmp/gpu-log.txt`

## Interpret fail reasons -> tracker
| reason | meaning | tracker |
|---|---|---|
| ring_full | CP stopped reading ring, fence stuck | A hang recovery, gpu_recover=1 |
| gx_lost / gpu_not_kept | GX power/clock lost or GPU not kept | A GDSC/clocks, sleep-wake |
| ib_count_too_large | submission > ring | B submission splitting |
| submit_refused | BoardGPU/adreno refused | check preceding adreno: lines |
| no_metal_device | Metal device creation failed | B device creation, metal_not |
| shader_compile_failed | AIR->IR3 translation gap | B/C shader coverage |
| hash mismatch / frame diff >0 | rendering correctness | C GMEM/UBWC/formats |
| SMMU fault in log | bad GPU VA mapping | A SMMU, gpu_va |

## Open-source help (licenses checked 2026-12-23)
- Khronos WebGL conformance (MIT): adapt test ideas for Safari/WebGL.
- xiongnemo/ios-system-check, UniXNU/NativeMetal, limonetexd/ios-sweet:
  **no license found = reference only, do not copy code.** Ideas/approach
  only, write our own. NativeMetal/ios-sweet are shader-translation
  references for tracker B.
- No existing app logs all GPU calls with driver fail reasons; that is
  why this harness exists. gfxbench/3DMark = score only.

## Rules for the next AI
- One tracker tile at a time; PASS = harness/log evidence on hardware.
- Update GPU-TRACKER.md counts + snapshot after each verified tile.
- Never flash without Android (choose in boot menu); iOS boot = choose in boot menu.
- Report after every flash: what changed, verify hash, log result.
- Do not reapply init/init.c var-rename (discarded by user 2026-12-23).
- IPA installer commits were deleted from history; kernel ends GPR audio
  `16106e86` + CMPhoto `33c54c32`. Do not reintroduce unasked.

## Verified run 2027-01-01 (Safari + Liquid Glass + MiniIOSurface)
- **Image `70c2ab40...` (A7xx `SP_FS_BINDLESS_PREFETCH_CMD` `0xa9a3 + i`):**
  - Control Center, keyboard transparency, Dock, Safari pill, and App Library mid-scroll Liquid Glass all render frosted properly (user confirmed).
  - Safari local suite `http://10.146.188.244:8765/` (`open1.png`): all small images (`108 png/jpg`, `56 circ`, `512→54/28`, CSS `bg`) + `400×400` + Canvas 2D `"2D OK"` PASS.
  - Google Images `"4k wallpaper"` (`safari_prefetch2.png`, `ubwc_on.png`): favicons (`4K`, `Unsplash`, `Morphic`), tabs row, and images PASS **including with `darwin-ubwc-shared` ON** (temporary gate reverted).
- **Image `3a81a567...` (`MiniIOSurface.cpp` live `gSurfaceClients` ref check replacing stale `seen[512]`):**
  - 10/10 consecutive reloads on `http://10.146.188.244:8765/`: `fix_r1.png`–`fix_r10.png` all `191837` bytes, byte-for-byte identical, `GET / HTTP/1.1 200` on every reload (previously failed on Reload #2 across all 7 runtime flags and with WebGL disabled).
  - Swipe-home check: `backboardd` remained alive at PID `35` (`swipe_home_ok.png`, `1603036` bytes).
- **Open:** WebGL `GL: null | err=37442`, app-launch lag.

## Verified run 2026-12-23 22:48 IST (SSH, no flash)
Phone 10.112.4.162, gpulog kernel already flashed. As gputest: FAIL no_metal_device (not whitelisted). As /tmp/Games: device PASS
(Adreno 642L label, chip 0x43030b00), clear_red PASS, blit_copy PASS,
compute_gradient FAIL — submit ok (GPUCALL ok, Games 6 submits, total
1925 ok / 0 fail) but texture unchanged (hash identical to clear_red;
strict G/B check added, first loose check false-passed on leftover red).
triangle/texture_sample/layers_composite FAIL not_implemented_*.
Next tile: compute dispatch writes nothing (or getBytes stale) — B compute.

## Expanded run 2026-12-23 22:55 IST (SSH as /tmp/Games)
36 PASS / 5 FAIL of 41. PASS includes all UI scenes above, compute_gradient
(texture write) now PASS. FAIL: compute_buffer (v0/v100/v1023 all zero),
compute_atomics (count 0) — SSBO writes from text-source kernel not visible;
indirect_command_buffer create_failed (plug-in not implemented, stderr says so);
tessellation_support + raytracing_support absent (feature profile Apple1/2/Common1).
Next fix tile: compute SSBO buffer write visibility/binding in arcturus.

## SSBO stale-descriptor fix 2026-12-23
Probe: repeated fill0 dispatch, first buffer PASS, new buffers zero, sentinel in first buffer overwritten = stale IBO descriptor. Fix compute.cpp CACHE_INVALIDATE before CP_LOAD_STATE6 loads (table slab reused same address). Image 43654223798f284896600745ad7b1af03d1e90cc59ef35ac5194e987b60e48ac ready; flash from Android chosen in boot menu, iOS chosen in boot menu, Wi-Fi SSH run /tmp/Games gputest, expect compute_buffer+atomics PASS.

## SSBO rerun 2026-12-23 23:15 IST
Flashed 43654223, Wi-Fi SSH /tmp/Games: 36 PASS / 5 FAIL, compute_buffer v0/v100/v1023=0, atomics count=0. GPUCALL 2496 ok / 0 fail. Fix not verified; do not mark SSBO tile done.

## SSBO probe + dialog-off 2026-12-23 23:23 IST (SSH, no flash)
Phone ArcturusEngine hash = root-tree hash efd9ff1b...: CACHE_INVALIDATE runtime WAS in flashed image, hypothesis incomplete.
Probe gpu-test/ssbo-probe.m as /tmp/Games: first_sentinel PASS, same_buffer_again PASS,
new_buffer FAIL zero, dispatch_threads FAIL, buffer_index1 PASS, offset256 FAIL, small FAIL,
atomics_new FAIL, private_blit FAIL. Pattern: later buffer(0) descriptor stale, buffer(1) fresh.
Next fix built: compute IBO descriptors loadDirect inline instead of loadIndirect from reused
table (compute.cpp). Arcturus dialog off by default: inject_shader_hud.m + ArcturusEngineCA.m
only show/wait with arcturus_hud=1; config boot-arg arcturus_hud=0; warmup compiles automatically.
Image a9126cd6f4585bbb5441c793ba3e14e97308db590b01acd6cebc5793c139fda0 ready for next flash
(Android/iOS chosen in boot menu, Wi-Fi SSH rerun gputest + ssbo-probe, expect no dialog).

## Dialog+SSBO rerun 2026-12-23 23:30 IST (flash a9126cd6, Wi-Fi SSH /tmp/Games)
arcturus_hud=0 in cmdline; log: cache warmup preloaded 1117 stages automatically
(no dialog in log; user visual confirm pending). metal_not=SpringBoard,iconservicesagent.
gputest: 35 PASS / 6 FAIL of 41 — compute_gradient flipped PASS->FAIL,
compute_buffer v0/v100/v1023=0, compute_atomics count=0, indirect/tessellation/
raytracing FAIL. ssbo-probe: ALL zero incl first_sentinel (sentinel unchanged)
and buffer_index1 (was PASS) — direct-IBO change regressed compute writes
entirely, worse than stale-descriptor state. GPUCALL 1746 ok / 0 fail
(backboardd 1668, MercuryPosterExt 28, WidgetRenderer 15, Games 35).
Next: revert/fix direct-IBO in compute.cpp, re-probe; do not mark SSBO done.

## SSBO direct-IBO revert 2026-12-23 23:36 IST
Direct ST6_IBO regressed compute all-zero (35/6), reverted to baseline
indirect IBO + CACHE_INVALIDATE-before-loads. Dialog-off kept
(arcturus_hud=0). Slab/fence audit: slabs recycle only after fence wait
(command.cpp finish), table address repeats across command buffers.
HLSQ CS_IBO invalidate + CACHE_INVALIDATE already present, slot0 still
stale. Next single-variable probes: WFI after invalidates; full
bindless HLSQ invalidate; rotate compute table address. Image
bf9269f138eaf2dafe001bf6820a8cc709926653a21b0f041a598443a50e61b3
(root fe358b0f...), flash from Android chosen in boot menu, iOS chosen in boot menu,
Wi-Fi SSH rerun gputest + ssbo-probe, expect 36/5 baseline, no dialog.

## Baseline revert rerun 2026-12-23 23:41 IST (flash bf9269f1, Wi-Fi SSH /tmp/Games)
Flashed bf9269f138eaf2dafe001bf6820a8cc709926653a21b0f041a598443a50e61b3
verified in place, iOS press nothing. arcturus_hud=0, cache warmup
preloaded 1178 stages automatically, GPUCALL ok fence 58+ at first
capture, no dialog in log. gputest: 37 PASS / 5 FAIL of 42 scenes
(earlier 36/5-of-41 was a miscount; compute_gradient PASS again).
FAIL: compute_buffer v0/v100/v1023=0, compute_atomics count=0,
indirect/tessellation/raytracing. ssbo-probe baseline restored:
first_sentinel + same_buffer_again + buffer_index1 write correctly,
new_buffer/dispatch_threads/offset256/small/atomics_new/private_blit
zero, check_first_again shows stale writes landed in first buffer.
Direct-IBO regression fully reverted. Next SSBO probes: WFI after
invalidates; full bindless HLSQ invalidate; rotate table address.

## Current state 2026-12-29 (gputest 43/45, widget white, coverage rule)

**Rule: update coverage on every GPU work session** — regenerate
`tmp/gpu-coverage.html` (`python3 tools/gpu-coverage.py`) and update
`GPU-TRACKER.md` + this file before reporting done. A fix without a
coverage/tracker/testing update is not done.

## Verified A7xx translation runs 2026-12-29 (`38b80690` → `7d862bba` → `f7f97557` → `77392c4a`)
- Reference cross-check: `UniXNU/NativeMetal` (`cpp/pm4-a740`) + Mesa generated `a6xx.xml.h`.
- **`d07be418`:** fixed `gmemShare()` A735 `uint32_t` underflow (`0x174000` top vs A642L's `0x74000`) + A735 CCU flush/invalidate barriers on GMEM entry & exit. Confirmed Lock Screen & Control Center flickering/tears **gone** with `metal_gmem=0`.
- **`38b80690`:** `pm4.cpp` emits `CACHE_CLEAN` (49) + `CP_WAIT_MEM_WRITES` (0x12) before `A7XX_CACHE_INVALIDATE7` (51) so dirty L2 UCHE lines are never discarded; `render.cpp` emits 1-word `CCU_RESOLVE_CLEAN` (26) before WFI + UCHE inv in GMEM `fbRead` barrier.
- **`7d862bba`:** `pm4.cpp` translates A6xx `HLSQ_INVALIDATE_CMD` (`0x000fffff`) → A7xx `A7XX_SP_UPDATE_CNTL` (`0xab1f`, `0x01fffeffu`) so all 8 `CS_BINDLESS` + 8 `GFX_BINDLESS` slots invalidate; `a6xx.hpp` adds `SP_PERFCTR_SHADER_MASK` (`0xae0f = 0x3f`) and `A7XX_TPL1_BICUBIC_WEIGHTS_TABLE[0..4]` (`0xb608..0xb60c`); `render.cpp` uses `FLUSH_PER_OVERLAP` in GMEM mode (`FLUSH_PER_OVERLAP_AND_OVERWRITE` in sysmem). Verified live on device: `UEFI000001`, Wi-Fi SSH, 0 hangs/faults, `gputest`: `GPUTEST_DONE`.
- **`f7f97557`:** audited `TPL1_DBG_ECO_CNTL1` (`0xb602 = 0x00040724`, bit 18 `TP_UBWC_FLAG_HINT` already set) and `texture.cpp` (`TEX_CONST` UBWC dwords 0..10 match `descriptors_a740.cpp` bit-for-bit); unified `0x01fffeffu` into shared `spUpdateCntlAll()` helper (`a6xx.hpp`, `pm4.cpp`, `compute.cpp`). Verified `BUILD_OK`.
- **`77392c4a`:** `A7XX_RB_CCU_CNTL` (`0x8e07`) set to `0x69u` (`GMEM_FAST_CLEAR_DISABLE | CONCURRENT_RESOLVE_MODE_2 | CONCURRENT_UNRESOLVE_MODE_FULL`) and `RB_UNKNOWN_8E09` set to `0x7u`. Flashed over Fastboot (`--arg darwin.keys=menu`, `boot_a` SHA-256 `6af463ec2b8b...`), kept `gpulog=1 gpu_log=1` on. Verified live: `GPUCALL ok:true` through fence `1993` (`backboardd`, `MercuryPosterExt`, `SpringBoard`, `WidgetRenderer_D`), 0 hangs/faults, `gputest`: `GPUTEST_DONE`.
- **Live GPU DVFS sysctls verified 2026-12-29 (`adreno.c`):** added mutex-guarded quiet `HFI_GX_BW_PERF_VOTE` helper + `kern.darwin.gpu_speed` (R/W) and `kern.darwin.gpu_mhz` (R/O). Verified live switching on `chenfeng` Adreno 735: `850 MHz (3) -> 220 MHz (1) -> 550 MHz (2) -> 850 MHz (3)` with zero hangs/faults (`gpu_speed_test` removed after test). Next: wire automatic idle downclocking on top of `adreno_set_speed()`.

- `gputest`: **43/45 PASS** on hardware (2026-12-26/27); only
  tessellation + raytracing absent. SSBO/compute and indirect
  command buffer PASS; 0 hangs, 0 SMMU faults.
- Screenshot automation white % after seed-at-completion fix
  (`aa815222`): page **13.2%**, scroll **20.2%**, top **13.6%**,
  Search **42.9%**. Lock/unlock fixes (full redraw). Re-measure the
  same four scenes after flashing the 2026-12-29 build, without
  lock/unlock, and record white % here + tracker + coverage.
- Cache/CCU/seed fixes in tree: ring-head CACHE_CLEAN +
  WAIT_MEM_WRITES before CACHE_INVALIDATE7, HLSQ-all + WFI,
  quick-batch HLSQ+WFI, unconditional deferred CCU flush,
  joined-Load forces store, seed at completion + per-surface
  coalescing, chronod on Metal, mask fill for indexed/indirect
  mask draws, screenshot capture selector 200.
- 2026-12-29 (unverified): shadow refresh at draw/dispatch/blit/
  useResource/argument-encoder, seed-change copy retry, memoryless
  sampled-later store (backdrop), depth/stencil shadow targets,
  MiniIOSurface SetTiled/timestamps/detach storage, trap-10 alias.
- Missing CA/IOSurface edges to test when touched:
  WrapClientImage(6)/WrapClientMemory(7)/CommPageAddress(32)
  unsupported; no surface-change damage notification (seed poll at
  draw is the path); ICB textures not shadow-refreshed;
  presentDrawable atTime/afterMinimumDuration ignore time;
  BoardGPU SetParam/GemCpuFini/SubmitQueueClose no-op,
  Madvise/SubmitQueueNew/Query fake-success.
- Flash/run order unchanged: choose **Android in boot menu** to
  flash, choose **iOS in boot menu** to boot (volume-up does
  nothing). Report hash + white % + gputest after every flash.

## Coverage probe 2026-12-29 (gpu-test/probe.m, hardware, no flash)

New harness beside `main.m` (gputest scenes untouched, still 43/45):
`gpu-test/probe.m` + `build-probe.sh` + `probe-run.sh`. Every feasible
userspace coverage method, one line per check:
`PROBE {"test":"...","ok":true,"reason":"..."}` plus a final
`PROBE_SUMMARY pass=N fail=N total=N`. Optional argv prefix runs one
section/check only (crash isolation). Build: arm64e, iPhoneOS SDK,
`workspace-files/darwin_kernel/bin/ldid -S`; run copied to the phone as
`/private/var/tmp/gputest` (Metal hidden from non-whitelisted names;
`metal_procs=gputest`) over Wi-Fi SSH `root@10.100.192.162` with
`workspace-files/darwin_kernel/ssh/id_phone` (scp needs `-O`, dropbear
has no SFTP subsystem). Log: `gpu-test/probe-20261229-064343.log`
(+ `.err` Arcturus stderr).

**Result: 830 pass / 154 fail / 984 total** (single process, completed).

| category | pass/total | category | pass/total |
|---|---|---|---|
| device properties/features | 23/60 | library | 8/8 |
| pixel formats (all SDK) | 114/152 | function | 2/3 |
| queue | 7/7 | pipeline states | 26/35 |
| command buffer | 11/13 | responds (protocol scan) | 516/572 |
| buffer | 14/15 | exercise render | 19/21 |
| texture | 16/20 | exercise compute | 8/8 |
| heap | 10/10 | exercise blit | 8/10 |
| sampler | 12/12 | IOSurface | 15/15 |
| event/shared/fence | 8/10 | framebuffer (safe) | 13/13 |

Coverage method: pixel-format table generated from the SDK
`MTLPixelFormat.h` at build time (152 formats, 6 usage/storage combos
each); responds = `protocol_copyMethodDescriptionList` (required +
optional) for MTLDevice/queue/commandBuffer/render/compute/blit/
parallel encoders, buffer/texture/heap/sampler/event/sharedEvent/
library/function/render+compute pipeline/depthStencil/fence/ICB/
resource/allocation against the live Arcturus objects; exercise = the
safe subset actually called in real passes with data verification
where possible (blit copies, compute fill, IOSurface render readback).

Failures with reasons (full list in the log):
- Device feature profile Apple1/Apple2/Common1 only: Apple3–9,
  Common2/3, Mac1/2, Metal3, raytracing, function pointers, dynamic
  libraries, barycentrics, pull-model, query-LOD, 32-bit float
  filtering/MSAA, BC compression, raster order groups, programmable
  sample positions, placement sparse all false; `supportsTextureSampleCount`
  4/8/16/32 false (1 and 2 true — note MSAA4 render still passes in
  gputest); vertex amplification 2 false; counterSets empty;
  `recommendedMaxWorkingSetSize` and `maxThreadgroupMemoryLength`
  return 0 (Arcturus: not implemented, returns zeros);
  `sparseTileSize...` 0x0x0; readWriteTextureSupport tier 0.
- Pixel formats 38 fail: R8/RG8 sRGB, A1BGR5, ABGR4, RGB8/RGB16/RGB32
  (all variants, iOS 27 additions), RGB10A2Uint, RGB9E5Float, all BC1–BC7,
  GBGR422/BGRG422, Stencil8 alone, Depth24Unorm_Stencil8 + X24_Stencil8
  (`API_UNAVAILABLE(ios)`; attempting creation aborts in
  `MTLDebugValidateMTLPixelFormat`, verified EXIT=134, so the probe
  records them without attempting). ASTC (sRGB/LDR/HDR), ETC2/EAC, PVRTC,
  depth16/depth32/depth32+stencil8 all create.
- Responds 56 missing: renderEncoder 27 (tile-stage setters,
  visible/intersection function tables, `textureBarrier`,
  depth-test bounds, counter sampling), blitEncoder 10 (synchronize*,
  ICB copy/reset/optimize, texture access counters, counter
  sample/resolve, copy-to-buffer-with-options), computeEncoder 8
  (function tables, imageblock, stage-in region, counter sampling),
  device 8 (`isLowPower/isHeadless/isRemovable`,
  `isDepth24Stencil8PixelFormatSupported`,
  `recommendedMaxWorkingSetSize`, `maxThreadgroupMemoryLength`,
  sparseTileSize x2), computePipeline `forwardProgressUsage`,
  ICB `gpuResourceID`, resource `setOwnerWithIdentity:`.
- Exercise/creation bugs worth fixing: render ICB
  `indirectRenderCommandAtIndex:` returns an
  `ArcturusIndirectComputeCommand` (drawPrimitives raises);
  visibility-result render pass GPU-times-out (5 s, cb error);
  blit `optimizeContentsForGPUAccess:` unrecognized selector;
  argument encoder from function nil (x2); visible/intersection
  function tables nil; residency set nil; MTL4 command queue nil;
  acceleration-structure create unrecognized selector (sizes query
  answers); resource-state and acceleration-structure encoders nil;
  shared-event handle nil (so handle round-trip fails);
  `makeAliasable` does not stick (buffer + texture);
  2DMultisampleArray and TextureBuffer textures nil;
  texture view with levels/slices nil; alphaToCoverage/alphaToOne
  pipeline refused ("neither is served"); counter sample buffer
  (no counter sets); dynamic library (unsupported, matches feature bit).
- IOSurface 15/15: create BGRA + NV12/420v, lock/unlock + seed,
  read-only lock, plane/component getters, set/copy/remove value(s),
  lookup by ID, Mach port round-trip, use count, property
  max/alignment, Metal texture from surface + render clear + CPU
  readback of the green pixel.
- Framebuffer safe 13/13: IOKit matching finds `IOMobileFramebuffer`
  (AppleCLCD/AppleCLCD2/shim/IOFramebuffer/scaler/BoardGPU/MiniIOSurface
  absent, as expected on this stack), read-only registry properties,
  CAMetalLayer create/configure and even offscreen `nextDrawable`
  (texture present), `hw.machine=iPhone12,1`.

Untestable from userspace (not counted above):
- PM4 packets / CP ring / register state: kernel-internal; only
  observable indirectly via `gpulog=1` GPUCALL lines and hangs.
- AIR intrinsics / shader ISA coverage: compiler-internal; only
  sampled by compiling shader source (gputest scenes + probe library),
  no per-intrinsic enumeration API.
- Tracker tiles: declared denominator in GPU-TRACKER.md, not an API;
  a tile is done only with hardware evidence.
- DPU/power: panel modes, 120 Hz, HDR, AOD, brightness/backlight,
  GPU clocks/voltage/thermal/power states need display/power
  measurement and boot-arg changes, not a Metal call.
- Also not exercised: `presentDrawable` timing (no on-screen drawable
  from SSH; responds only), IOMobileFramebuffer user-client selectors
  (swap/mode calls would disturb the live display), tessellation and
  raytracing execution (feature absent), MTL4 encoders (queue nil).

## Verified automatic GPU DVFS run 2026-12-29 (Fastboot `56863545979a...`)
- Built & flashed `dual-flash.img` (`--arg darwin.keys=menu`, `56863545979a...`,
  `metal_gmem=1`, `gpulog=1 gpu_log=1`).
- `adreno.c`: added zero-poll `thread_call_t` idle downclocking (`dvfs_idle_call`):
  - `kern.darwin.gpu_dvfs`: `1` (boot-arg `adreno_dvfs=0/1`, R/W)
  - `kern.darwin.gpu_idle_ms`: `150` (clamped `20..5000`, R/W)
  - `adreno_dvfs_touch()` boosts back to `gpu_boost_speed_idx` (`850 MHz`) on
    every valid `darwin_gpu_submit()` and arms `dvfs_idle_call`.
  - `adreno_dvfs_idle_tick()` drops to index `1` (`220 MHz`) after `gpu_idle_ms` idle.
- Live SSH + `dmesg` verification on `chenfeng` (`UEFI000001`):
  - `sysctl` confirmed `kern.darwin.gpu_dvfs: 1`, `kern.darwin.gpu_idle_ms: 150`.
  - Live clock transitions observed in both `dmesg` and back-to-back `sysctl`
    samples (`0.5 s` apart): `kern.darwin.gpu_speed: 1 / 220 MHz` →
    `kern.darwin.gpu_speed: 3 / 850 MHz` → `220 MHz`.
  - `gputest` passed (`GPUTEST_DONE`, 43/45 expected; only tessellation and
    raytracing absent), zero hangs, zero SMMU faults, zero failed `GPUCALL`s.
  - Thermal reading dropped to `61.4 C` (vs `64.2–67.0 C` locked at `850 MHz`).

## Verified hardware GMEM binning run 2026-12-29 (Fastboot `fba21e30c128...`)
- Flipped `metal_gmem_binning=0` → `metal_gmem_binning=1` in
  `tmp/chenfeng/EFI/OC/config.plist` (single-variable test on top of
  `77392c4a` + `1daba4dd` DVFS kernel).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest`: `GPUTEST_DONE` (43/45 expected; only tessellation and
    raytracing absent), zero hangs, zero SMMU faults, zero failed `GPUCALL`s,
    zero binning fallbacks in `dmesg`.
  - Per-CB GPU times in `gputest` dropped to `63–210 µs` (vs `150–7350 µs`
    with `metal_gmem_binning=0`).
  - Heavy UI burst FPS rose to `34–58.8 fps` (`longest 36–41 ms` steady).
  - Thermals dropped to **`56.6–57.4 C`** (vs `61.4 C` DVFS-only,
    `64.2–67.0 C` locked at `850 MHz`).
  - User visual check: **no new glitches or flickering** on Lock Screen,
    Control Center, Dynamic Island, or Home Screen/widgets.

## Verified UBWC enabled run 2026-12-29 (Fastboot `2e39bb2c5f31...`)
- Removed leftover `metal_noubwc` flag from `tmp/chenfeng/EFI/OC/config.plist`
  (single-variable test on top of `metal_gmem=1` + `metal_gmem_binning=1` +
  `1daba4dd` DVFS kernel).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest`: `GPUTEST_DONE` (43/45 expected; only tessellation and
    raytracing absent), zero hangs, zero SMMU faults, zero failed `GPUCALL`s.
  - Live FPS windows: `52.5–57.3 fps` during transitions/motion and
    `59.9–60.0 fps` steady (`longest 22–27 ms`, **`0` frames > 34 ms**).
  - Automatic DVFS (`220 MHz ↔ 850 MHz`) stayed active cleanly throughout.
  - User visual check: **no new glitches or flickering**.

## Verified `PC_MODE_CNTL=0x00001f1f` run 2026-12-29 (Fastboot `f3c22e151375...`)
- Updated `kStaticStateA735` `REG_A6XX_PC_MODE_CNTL` (`0x9804`) from
  `0x0000001f` → `0x00001f1f` (`a6xx.hpp`, rebuilt `ArcturusEngine` +
  `root26-darwin.apfs` with `-z --plain fw`, staged to `OC/Darwin/root.apfs`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `GPUCALL ok:true` past fence **`2879`** (`backboardd` submits up to 15.3k words),
    zero hangs, zero SMMU faults, zero failed `GPUCALL`s.
  - FPS up to `60.5 fps` (`longest 22 ms`, `0` frames > 34 ms), thermal
    `61.8 C` (`held back 4 of 14`).
  - Automatic DVFS (`220 MHz ↔ 850 MHz`) active throughout.
  - User visual check: **no new glitches or flickering**.
  - Note: SSH `10.100.192.162` returned `No route to host` on this boot (DHCP
    IP change or brief drop), so `gputest` rerun pending next SSH session.

## Verified `ArcturusEngineCA.m` stub fixes run 2026-12-29 (Fastboot `60d8c9bd0ebb...`)
- Fixed 3 genuine stub bugs in `ArcturusEngineCA.m`:
  - `ArcturusBuffer`: `-makeAliasable` now sticks (`_aliasable = YES`, returned by `-isAliasable`).
  - `ArcturusTexture`: `-makeAliasable` now sticks (`_aliasable = YES`, returned by `-isAliasable`).
  - `ArcturusTexture`: `-swizzleKey` now packs `_swizzle` channels when `_swizzled` is set (instead of always returning `0`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest`: **`GPUTEST_DONE` (43/45 expected; only tessellation & raytracing absent)** — per-CB GPU times down to **`41–171 µs`**.
  - Live FPS: **`56.7–61.6 fps`** (`longest 22–25 ms`, `0` frames > 34 ms).
  - Thermals: **`55.9 C`** (`held back 3 of 14`).
  - Automatic DVFS (`220 MHz ↔ 850 MHz`) active throughout.
  - Zero hangs, zero SMMU faults, zero failed `GPUCALL`s.
  - User visual check: **no new glitches or flickering**.

## Verified `ArcturusBlitCommandEncoder` optimize selectors 2026-12-29 (Fastboot `999494a82dfb...`)
- Added `optimizeContentsForGPUAccess:` (+ `slice:level:`),
  `optimizeContentsForCPUAccess:` (+ `slice:level:`), and
  `optimizeIndirectCommandBuffer:withRange:` to `ArcturusBlitCommandEncoder`
  (`ArcturusEngineCA.m`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest`: `GPUTEST_DONE` (43/45 expected; only tessellation & raytracing absent).
  - Zero hangs, zero SMMU faults, zero failed `GPUCALL`s, thermal `56.6 C`.
  - User visual check: **no new glitches or flickering**.

## Verified `pm4.cpp` A7xx branch-hint fix 2026-12-29 (Fastboot `cb72bf8ddfc3...`)
- Removed false-unlikely `__builtin_expect(a6xx::isA7xx(), 0)` hints in
  `pm4.cpp` (`registers()` and `packet()`).
- Updated `GPU-TRACKER.md` for already-proven `gpu_recover=1` (`[x]`, fence 403)
  and `Multi-process fairness` (`[~]`, `kern.darwin.gpu_fair_ms`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest`: `GPUTEST_DONE` (43/45 expected; only tessellation & raytracing absent).
  - Zero hangs, zero SMMU faults, zero failed `GPUCALL`s, `59.6 fps` steady.
  - User visual check: **no new glitches or flickering**.

## Verified `GPUFAULT` dump, atomic seed bumps & test matrix 2026-12-29 (Fastboot `0c04c544f54a...`)
- `BoardGPU.cpp`: changed `seed++` in `gpuSeedApplyLocked()` and
  `gpuSeedQueueLocked()` to `__atomic_fetch_add(..., 1u, __ATOMIC_RELEASE)`.
- `adreno.c`: added structured `GPUFAULT` JSON post-mortem dump at the start
  of `darwin_gpu_recover()` (`rbbm_status`, `rptr`, `wptr`, `last_fence`,
  `done_fence`, `mhz`).
- Added `tools/gpu-test-matrix.sh` (one-shot SSH + `adb` matrix).
- Live verification on `chenfeng` (`UEFI000001`):
  - `tools/gpu-test-matrix.sh`: `gputest: PASS=43 FAIL=2` (`GPUTEST_DONE`),
    `GPUCALL ok=1599 fail=0 faults/recoveries=0`, `59.9 fps` steady.
  - User visual check: **no new glitches or flickering**.

## Verified SMMU `GPUFAULT`, `gpu_max_speed` & firmware provenance 2026-12-29 (Fastboot `9da1d37e3508...`)
- `adreno.c`: added structured `GPUFAULT {"v":1,"event":"smmu",...}` line in
  `space_faulted()` and `kern.darwin.gpu_max_speed` R/W Low Power Mode cap
  (`1..gpu_levels-1`, clamps DVFS boost and active clock).
- `GPU-TRACKER.md`: pinned SHA-256 + sizes for `gen71100_gmu.bin` (`80680B`),
  `gen71100_sqe.fw` (`66036B`), and `gen71100_zap.mbn` (`12088B`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `tools/gpu-test-matrix.sh`: `kern.darwin.gpu_max_speed: 3`,
    `gputest: PASS=43 FAIL=2` (`GPUTEST_DONE`), `GPUCALL ok=1596 fail=0 faults/recoveries=0`,
    thermal `56.6 C`.
  - User visual check: **no new glitches or flickering**.

## Verified `kern.darwin.gpu_stats` profiling sysctl 2026-12-29 (Fastboot `e47876a168e8...`)
- Added `kern.darwin.gpu_stats` R/O sysctl (`submits`, `done_fence`,
  `last_fence`, `recoveries`, `dvfs_switches`, `mhz`, `max_idx`, `dvfs`,
  `idle_ms`) in `adreno.c` and wired it into `tools/gpu-test-matrix.sh`.
- Updated `GPU-TRACKER.md` (`Perf counters / profiling hooks` + `Watchdog` `[x]`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `kern.darwin.gpu_stats: submits=1830 done_fence=1830 last_fence=1830 recoveries=0 dvfs_switches=37 mhz=220 max_idx=3 dvfs=1 idle_ms=150`
  - `gputest: PASS=43 FAIL=2` (`GPUTEST_DONE`), `GPUCALL ok=1510 fail=0 faults/recoveries=0`.
  - User visual check: **no new glitches or flickering**.

## Verified GPU thermal throttling curve 2026-12-29 (Fastboot `6c9474b20746...`)
- Added hysteretic `tsens1` thermal throttling curve in `adreno.c`:
  `>=78.0 C → 550 MHz`, `>=86.0 C → 220 MHz`, `<=70.0 C → full` (rate-limited
  to `500 ms`, bounded by `kern.darwin.gpu_max_speed`).
- Added sysctls `kern.darwin.gpu_thermal_throttle` (R/W) and
  `kern.darwin.gpu_temp_c10` (R/O, tenths of °C) and wired into
  `tools/gpu-test-matrix.sh`.
- Live verification on `chenfeng` (`UEFI000001`):
  - `kern.darwin.gpu_thermal_throttle: 1`, `kern.darwin.gpu_temp_c10: 523` (`52.3 C`),
    `kern.darwin.gpu_mhz: 220`, `submits=3086`, `dvfs_switches=52`, `recoveries=0`.
  - `gputest: PASS=43 FAIL=2` (`GPUTEST_DONE`, `55–191 µs`),
    `GPUCALL ok=1580 fail=0 faults/recoveries=0`.
  - `thermal: 49.9–53.5 C`, **`held back 0 of 14`** (zero throttling!).
  - User visual check: **no new glitches or flickering**.

## Verified persistent shader cache & OOM paths 2026-12-29 (SSH, no flash)
- Live SSH check on `chenfeng` (`6c9474b20746...`):
  - `/private/var/db/arcturus-engine-cache`: `2,467+` persisted compiled stages
    across uid `0` (155), `501` (1111), and `276` (1201), invalidated by
    `ARCTURUS_ENGINE_CACHE_BUILD` via `arcturus_engine_cache_prune()`.
  - `kern.darwin.gpu_temp_c10: 491` (**`49.1 C`**), `submits=3561 done_fence=3561`,
    `dvfs_switches=63`, `recoveries=0`.
- Audited `MiniIOSurface.cpp` lines 766–987: every allocation/prepare failure
  cleanly releases resources and returns `kIOReturnNoMemory` (no panics/leaks).

## Verified live `kern.darwin.gpu_max_speed` clamp 2026-12-29 (SSH, no flash)
- Temporary `sysctlbyname()` probe (`gpu_cap_test`, removed after run):
  - `set speed=3`: `rc=0 mhz=850`
  - `set max=2`: `rc=0 mhz=550 max=2` (immediately clamped active clock)
  - `restore max=3`: `rc=0 mhz=550 max=3`
  - `set speed=1`: `rc=0 mhz=220`

## Verified A7xx `GRAS_LRZ_CNTL2` / `RB_LRZ_CNTL2` clear 2026-12-29 (Fastboot `59ba0a9df831...`)
- Added `REG_A7XX_GRAS_LRZ_CNTL2` (`0x810b`) and `REG_A7XX_RB_LRZ_CNTL2`
  (`0x8899`) to `a6xx.hpp` and zeroed both on `a6xx::isA7xx()` in `render.cpp`'s
  `lrzOff` block (rebuilt `ArcturusEngine` + `OC/Darwin/root.apfs`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `tools/gpu-test-matrix.sh`: `submits=1836 done_fence=1836 recoveries=0`,
    `dvfs_switches=79`, `gpu_temp_c10: 574` (`57.4 C`),
    `gputest: PASS=43 FAIL=2` (`GPUTEST_DONE`, `51–220 µs`).
  - User visual check: **no new glitches or flickering**.
  - Live `dmesg` refusal check (`ArcturusEngineCA.m` `hm_refusal()` via
    `-forwardInvocation:`): **`0` unimplemented Metal/IOGPU refusals**.

## Verified `fw/gen71100_*` firmware rename 2026-12-29 (Fastboot `ba4f144d7e34...`)
- Renamed staged firmware in `root26-darwin-tree/fw/` from `a660_*` →
  `gen71100_*` and updated `adreno.c` (`fw_gmu_name`, `fw_sqe_name`,
  `fw_zap_mdt_name`, `fw_zap_b02_name`) to load `gen71100_*` on `gen7_gpu()`
  (keeping `a660_*` for A6xx boards).
- Live verification on `chenfeng` (`UEFI000001`):
  - `dmesg` confirmed: `fw/gen71100_gmu.bin` (80680B), `fw/gen71100_sqe.fw`
    (66036B), `fw/gen71100_zap.b02` (1012B), `fw/gen71100_zap.mdt` (4044B).
  - `tools/gpu-test-matrix.sh`: `submits=1990 done_fence=1990 recoveries=0`,
    `dvfs_switches=36`, `gputest: PASS=43 FAIL=2` (`GPUTEST_DONE`),
    `GPUCALL ok=1477 fail=0 faults/recoveries=0`.
  - User visual check: **no new glitches or flickering**.
  - Live `ps aux` confirmed all 7 core Metal processes alive with 0 crash-loops:
    `SpringBoard[30]`, `backboardd[35]`, `chronod[55]`, `PosterBoard[128]`,
    `iconservicesagent[191]`, `WidgetRenderer_Default[292]`, `CollectionsPoster[327]`.
  - `iconservicesagent[191]` also confirmed live `function constants` specialization
    (`fa16dhipa4`, 136 bytes) and `makeAliasable` running cleanly.

## Verified multi-process GPU fairness stress test 2026-12-29 (SSH, no flash)
- Launched 3 concurrent `gputest` instances (`gt1`, `gt2`, `gt3`) simultaneously
  alongside live `SpringBoard` / `backboardd` (`kern.darwin.gpu_fair_ms: 30`):
  - `gt1 pass=43 fail=2`, `gt2 pass=43 fail=2`, `gt3 pass=43 fail=2` (all expected).
  - `kern.darwin.gpu_stats: submits=2523 done_fence=2523 recoveries=0 dvfs_switches=60`.
  - Peak `kern.darwin.gpu_temp_c10: 689` (`68.9 C`, below `78 C` throttle point).

## Live 45-scene `gputest` benchmark 2026-12-29 (SSH, no flash)
- Full `gputest` (`43/45 PASS`, `30` GPU command buffers) on `ba4f144d7e34...`:
  - First submit `made 263098517` µs → last completion `done 263179078` µs
    = **`80.5 ms` end-to-end** (compile + alloc + render + readback + verify).
  - GPU CB time range: **`52–265 µs`** (median **`~80 µs`**).
  - DVFS auto-boosted `220 → 850 MHz` in 1 switch (`dvfs_switches: 65 → 66`).
  - `submits: 2525 → 2555` (`+30`), `recoveries=0`, `gpu_temp_c10: 563` (`56.3 C`).

## Verified mixed render+compute ICB, blit ICB copy/reset & live `GPUFAULT` dump 2026-12-29 (Fastboot `5ce1e95851de...`)
- `ArcturusEngineCA.m`:
  - `ArcturusIndirectCommandBuffer` now keeps both `_commands` (render) and
    `_computeCommands` (compute) when `commandTypes` contains both.
  - `ArcturusBlitCommandEncoder`: added `resetCommandsInBuffer:withRange:` and
    `copyIndirectCommandBuffer:sourceRange:destination:destinationIndex:`.
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `Games`): **`pass=837 fail=147 total=984`** (up from
    `834/150`): `exercise.render.executeCommandsInBuffer_ICB`,
    `exercise.compute.executeCommandsInBuffer_ICB`,
    `exercise.blit.reset_copyIndirectCommandBuffer`,
    `resetCommandsInBuffer_withRange_`, and
    `copyIndirectCommandBuffer_sourceRange_destination_destinationIndex_` all
    **PASS**.
  - Live `GPUFAULT` dump & recovery proven end-to-end (triggered by probe's
    intentional `visibilityResultMode` timeout):
    `GPUFAULT {"v":1,"event":"recover","n":1,"rbbm_status":"0x800005","rptr":1234,"wptr":1345,"last_fence":1850,"done_fence":1847,"mhz":220}`
    followed by `THE 3D CORE IS RECOVERED (1 time in this run)`.
  - Clean follow-up `tools/gpu-test-matrix.sh`: `gputest: PASS=43 FAIL=2`
    (`59–218 µs`), `submits=1928 done_fence=1928 recoveries=1`.
  - User visual check: **no new glitches or flickering**.

## Verified A735 `ZPASS_DONE` `WRITE_SAMPLE_COUNT` fix 2026-12-29 (Fastboot `c8bad730aef5...`)
- Root cause (per `a6xx.xml:2733`): `RB_SAMPLE_COUNTER_BASE` (`0x8927`) is only
  used up to A730. On Adreno 735+, `ZPASS_DONE` requires 3-word
  `CP_EVENT_WRITE7` with `WRITE_SAMPLE_COUNT` (`0x1000u`). Previously
  `waitForWordNot(stream, end, ~0u)` hung the 3D core for 5 s.
- Fixed in `render.cpp` (3-word `CP_EVENT_WRITE` with `0x1000u`) and `pm4.cpp`
  (preserve high flag bits with `(words[0] & ~0xffu) | ev`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `Games`): **`pass=838 fail=146 total=984`** (up from
    `834/150` at start of probe fixes):
    `exercise.render.visibilityResultMode` **PASS** (`ok=1 err=-`, zero hang!).
  - `tools/gpu-test-matrix.sh`: `submits=2106 done_fence=2106 recoveries=0`,
    `dvfs_switches=49`, `gputest: PASS=43 FAIL=2` (`54–265 µs`),
    `GPUCALL ok=1552 fail=0 faults/recoveries=0`.
  - User visual check: **no new glitches or flickering**.

## Verified `ArcturusDevice` memory & threadgroup limits 2026-12-29 (Fastboot `effe83ca6455...`)
- Added `recommendedMaxWorkingSetSize` (`sharedMemorySize / 2` = `4,160,225,280`),
  `maxThreadgroupMemoryLength` (`32768`), `isLowPower`/`isHeadless`/`isRemovable`
  (`NO`) to `ArcturusDevice` (`ArcturusEngineCA.m`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `Games`): **`pass=845 fail=139 total=984`** (up from
    `834/150` — **`+11` probe checks PASS** this session!).
  - All 5 new device checks **PASS**.
  - `tools/gpu-test-matrix.sh`: `gputest: PASS=43 FAIL=2`, `GPUCALL ok=1732 fail=0 faults/recoveries=0`,
    `60.0 fps` (`longest 19 ms`, **`0` over 20 ms, `0` over 34 ms**).
  - User visual check: **no new glitches or flickering**.

## Verified `copyFromTexture:toBuffer:options:` overload 2026-12-29 (Fastboot `861faee5dfa0...`)
- Added `copyFromTexture:sourceSlice:sourceLevel:sourceOrigin:sourceSize:toBuffer:destinationOffset:destinationBytesPerRow:destinationBytesPerImage:options:`
  to `ArcturusBlitCommandEncoder` (`ArcturusEngineCA.m`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `Games`): **`pass=846 fail=138 total=984`** (`+12`
    probe checks PASS from `834/150`).
  - `tools/gpu-test-matrix.sh`: `gputest: PASS=43 FAIL=2` (**`45–196 µs`**),
    `submits=1540 done_fence=1540 recoveries=0`, `dvfs_switches=52`,
    `GPUCALL ok=1555 fail=0 faults/recoveries=0`.
  - User visual check: **no new glitches or flickering**.

## Verified `ArcturusDevice` capability getters 2026-12-29 (Fastboot `97682ea768f8...`)
- Added `isDepth24Stencil8PixelFormatSupported`, `supportsBCTextureCompression`,
  `supportsRaytracing`, `supportsRaytracingFromRender`,
  `readWriteTextureSupport`, `sparseTileSizeInBytes`, and
  `sparseTileSizeWithTextureType:pixelFormat:sampleCount:` to `ArcturusDevice`
  (`ArcturusEngineCA.m`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `Games`): **`pass=847 fail=137 total=984`** (`+13`
    probe checks PASS from `834/150`).
  - `tools/gpu-test-matrix.sh`: `gputest: PASS=43 FAIL=2` (`43–218 µs`),
    `submits=1759 done_fence=1759 recoveries=0`, `dvfs_switches=66`,
    `GPUCALL ok=1424 fail=0 faults/recoveries=0`.
  - Thermals: `54.3–59.8 C`, **`held back 0 of 14`**.
  - User visual check: **no new glitches or flickering**.

## Captured `glassdump:` `t3`/`t4`/`t9` pixels & `b1`/`b2` constants 2026-12-30 (Fastboot `856c73686645...`)
- On settled `variable_blur_vert_lph+glass_background_cr_lph` (`fsB=10`, `tex=10`):
  - Large panel (`sc=54,296,720,1496`): `t3=427b0000` (`384×768 BGRA8`, `p0=ff916031 pm=ff96847f`), `t4=43dcd000` (`768×1600 RGBA16Float`, `p0=00000000 pm=00000000`), `t9=24aa0000` (`32×32 BGRA8`, `p0=4a5462c2 pm=6d974b4e`).
  - Search pill (`sc=54,136,582,119`): `t3=214c0000` (`384×64 BGRA8`, `p0=ff66462f pm=ff8d7d70`), `t4=2a2e1000` (`640×128 RGBA16Float`, `p0=00000000 pm=00000000`), `t9=24aa0000`.
  - `b1` holds exact `t3` inverse texel steps (`1/384=0x3b2aaaab`, `1/768=0x3aaaaaab`, `1/64=0x3c800000`); `b2` holds `1.0 (fp16)` / `1.0f`.
  - All textures & constants are valid when settled; next step is capturing the same dump **during an active mid-swipe break**.

## Captured `glassdump:` producer→consumer trace 2026-12-30 (Fastboot `a660a303e058...`)
- Full `backboardd` Liquid Glass pipeline captured live via `darwin-log-draws`
  (`glassdump:` in `ArcturusEngineCA.m`):
  - **Producer (`t4` SDF/glass intermediate, `fmt=115` `RGBA16Float`):**
    `VfxU10Xh+TimgA2Xhfu_Iscd` (`spec=0`, `n=6`, `l=2` Clear, `s=1` Store,
    `tex=0`, `cw=0x1`) renders into a **reused scratch texture**
    `0x31960000` (`192×192 RGBA16Float`) for every icon/tile in turn.
  - **Glass backdrop consumer:**
    `variable_blur_vert_lph+glass_background_cr_lph` (`spec=1`, `n=6`, `l=1`
    Load, `s=1` Store, `vp=0,0,828,1792`, `cw=0x1`, `tex=5`/`10`) samples
    `t3` (blurred backdrop `BGRA8Unorm` `384×768` / `384×64` / `256×256` /
    `192×128` / `128×128`), `t4` (that `RGBA16Float` SDF buffer), and `t9`
    (`32×32` `BGRA8Unorm` LUT).
  - **Glass frame/border consumer:**
    `VfxU10Xh+TdkfBvcmA3Xhf_Isrc` (`spec=0`, `n=6`, `l=1`, `s=1`, `cw=0x1`)
    runs immediately after a second `VfxU10Xh+TimgA2Xhfu_Iscd` clear+draw into
    the same `0x31960000` (`192×192 RGBA16Float`), reading `t3=t4=0x31960000`.
  - Next lead: verify inter-pass synchronization / contents when `0x31960000`
    (`t4`) is cleared and reused across tiles within a single command buffer.

## Captured `backboardd` Liquid Glass `drawdump` 2026-12-30 (on `d7d66b3a3807...`)
- Verified `metal_not=backboardd` is ignored by `ArcturusEngineCA.m:3326` (`backboardd` always stays on Metal), then removed it from `config.plist`.
- Captured live `darwin-log-draws` dump from `backboardd` (300 draws, `828×1792`, `mrt=0x6`):
  - `variable_blur_vert_lph+glass_background_cr_lph` (`n=6`, `tex=10`, `sc=54,136,582,119` & `sc=54,296,720,1496`)
  - `VfxU10Xh+TdkfBvcmA3Xhf_Isrc` (`n=6`, `tex=10`, `sc=56,138,578,100` & `sc=56,298,716,1494`)
  - `std_vert1_lph+luma_boost_lph` (`n=6`, `tex=10`, full-screen)
  - `VfxU10Xh+TimgA3Xhfn_Isrc` (141×), `VfxU10Xh+TimgA3Xhf_IalpCcl` (32×), `VfxXh+A3Xhf` (30×), `VfxU10Xh+TimgA3Xhf_Ialp` (24×), `VfxU10Xh+TimgBvcmA3Xhf_Ialp` (17×), `VfxU10Xh+TcimA3Xhf_Isi1` (12×)
- Note: `render.cpp:1777` `event(stream, PC_CCU_RESOLVE_TS)` is valid on A7xx (`pm4.cpp:247` maps `26u` to 1-word `A7XX_CCU_RESOLVE_CLEAN`).

## Bisected Soft Glass / App Library mid-swipe break 2026-12-30 (Fastboot `572a4770dab5...`)
- Compared live screenshots `glass.png` (mid-swipe: sharp folder grid behind
  A–Z list) vs `glass2.png` (settled at top: clean frosted blur).
- **`darwin-nodedup` (`dedupRegs=OFF`)** over SSH: **still breaks** (ruled out).
- **`metal_not=SpringBoard`** (`572a4770dab5...`): **still breaks** (ruled out
  `SpringBoard`; proves the bug is inside **`backboardd`** CoreAnimation /
  QuartzCore on Metal). Reverted `metal_not=SpringBoard` from `config.plist`.

## Verified `ArcturusComputePipelineState -supportIndirectCommandBuffers` 2026-12-30 (Fastboot `fbac81d1a4e0...`)
- Stored `_supportIndirectCommandBuffers` from `[descriptor supportIndirectCommandBuffers]`
  on `ArcturusComputePipelineState` (`ArcturusEngineCA.m`) instead of hardcoding `NO`.
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe`: **`pass=861 fail=123 total=984`** (`+27` from `834/150`;
    `responds.computePipeline.supportIndirectCommandBuffers` and
    `exercise.compute.executeCommandsInBuffer_ICB` **PASS**).
  - `gputest`: **`PASS=43 FAIL=2`** (`tessellation_support`, `raytracing_support`).
  - GPU stats: `submits=1228 done_fence=1228 last_fence=1228 recoveries=0 dvfs_switches=46 mhz=255 bw=1`, `gpu_temp_c10=630` (`63.0 C`).
  - Coverage: **`96.3% (1210/1257)`** (`ArcturusComputePipelineState` **`11/11 (100.0%)`**).

## Verified Tracker B `A1BGR5Unorm` & `readWriteTextureSupport=Tier1` 2026-12-30 (Fastboot `f8e0c4c60e4a...`)
- Added `A1BGR5Unorm` (`FMT6_1_5_5_5_UNORM` linear TP / `FMT6_5_5_5_1_UNORM`
  `rbFmt`, `WXYZ`, per Mesa 25.0.7 `fd6_format_table.c:409-432`) in `a6xx.hpp`,
  `texture.hpp`, and `texture.cpp`.
- Switched `ArcturusDevice -readWriteTextureSupport` to `MTLReadWriteTextureTier1`
  (`ArcturusEngineCA.m:4025`, matching `compute.cpp:303`'s `read_write` image IBO support).
- Included reverted `0/0` split-LM `MiniIOMobileFramebuffer.cpp` in the kernel rebuild.
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `/private/var/tmp/gputest`): **`pass=860 fail=124 total=984`**
    (`+26` from `834/150`; `A1BGR5Unorm` and `device.readWriteTextureSupport` **PASS**).
  - `gputest`: **`PASS=43 FAIL=2`** (`tessellation_support`, `raytracing_support`).
  - GPU stats: `submits=3158 done_fence=3158 last_fence=3158 recoveries=0 dvfs_switches=79 mhz=500 bw=2`, `gpu_temp_c10=773` (`77.3 C`).

## Tested Tracker A `adreno_stream1=2` probe 2026-12-30 (Fastboot `24904e52cc35...`)
- `adreno_stream1=2` (empty `context 2` for SMMU stream 1) caused an immediate
  **"The loader asked for a restart"** before SSH/adb came up.
- Reverted to `adreno_stream1=0` (keeping `bl_dcs_sleep=1` + `gpu_private=1`)
  and reflashed `da2d40e94c17...`.

## Verified Tracker A `adreno_skip=6148` audit & `gpu_private=1` 2026-12-30 (Fastboot `ac9e66c9bc97...`)
- `adreno_skip=6148` (`0x1804`) audit in `adreno.c`:
  - Bit `2` (step 2 `qfprom` fuses): known hang on `cliffs`/SM8635, kept skipped.
  - Bit `11` (step 11 TrustZone PAS list) & bit `12` (step 12 zap header check):
    read-only diagnostics (actual zap load runs in step 19), kept skipped.
  - Bit `10` (step 10 GMU memory): already **enabled**.
- Enabled `gpu_private=1` (maps ring and fence page as `PTE_GMU`, matching Linux
  `MSM_BO_MAP_PRIV`, with `cp_apriv_cntl = 0x6e`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `adb shell log`: `adreno: gpu_private=1: the ring and the fences are the core's privileged accesses' alone`, `adreno: 20: gpu cp_apriv_cntl (0x3d02110) = 0x6e`, `0` SMMU faults/recoveries.
  - `gputest`: **`PASS=43 FAIL=2`** (`tessellation_support`, `raytracing_support`).
  - GPU stats: `submits=2275 done_fence=2275 last_fence=2275 recoveries=0 dvfs_switches=50 mhz=255 bw=1`, `gpu_temp_c10=650` (`65.0 C`).

## Verified Tracker D MIPI DCS `0x28`/`0x29` sleep/wake 2026-12-30 (Fastboot `b3ccf3889ae6...`)
- Enabled `bl_dcs_sleep=1` in `tmp/chenfeng/EFI/OC/config.plist` boot-args
  (note: `hw.backlight.dcs_sleep` sysctl lacks `CTLFLAG_ANYBODY` and minimal
  `shelltools` `sysctl` is read-only).
- Live verification on `chenfeng` (`UEFI000001`):
  - Power button turns the panel off (MIPI DCS `0x28` Display Off) and double-tap
    wakes cleanly (MIPI DCS `0x29` Display On, restoring `hw.backlight.shown=337`,
    `hw.backlight.raw=1526`).
  - `adb shell log`: `0` `NOT SENT`, `0` DSI controller errors; `submits=1646 done_fence=1646 recoveries=0`, `53.9 C`.

## Verified Tracker B pixel formats & `ArcturusBuffer -setOwnerWithIdentity:` 2026-12-30 (Fastboot `57ac2e936b68...`)
- Added 5 Mesa 25.0.7 (`a6xx.xml` / `fd6_format_table.c`) native pixel formats
  in `a6xx.hpp`, `texture.hpp`, and `texture.cpp`:
  - `R8Unorm_sRGB` (`FMT6_8_UNORM`, `srgb=true`), `RG8Unorm_sRGB`
    (`FMT6_8_8_UNORM`, `srgb=true`), `ABGR4Unorm` (`FMT6_4_4_4_4_UNORM`,
    `XYZW`), `RGB10A2Uint` (`FMT6_10_10_10_2_UINT`, `WZYX`), `RGB9E5Float`
    (`FMT6_9_9_9_E5_FLOAT`, `WZYX`).
- Added `-setOwnerWithIdentity:` to `ArcturusBuffer` (`ArcturusEngineCA.m`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `/private/var/tmp/gputest`): **`pass=858 fail=126 total=984`**
    (all 6 new checks **PASS**: `R8Unorm_sRGB`, `RG8Unorm_sRGB`, `ABGR4Unorm`,
    `RGB10A2Uint`, `RGB9E5Float`, and `responds.resource.setOwnerWithIdentity_`;
    `cb.scheduled_completed_handlers` flaked `True→False` with same
    `scheduled=0 completed=1` string).
  - `gputest`: **`PASS=43 FAIL=2`** (`tessellation_support`, `raytracing_support`).
  - GPU stats: `submits=1942 done_fence=1942 last_fence=1942 recoveries=0 dvfs_switches=37 mhz=1100 bw=3 bw_levels=4 max_idx=5`, `gpu_temp_c10=598` (`59.8 C`).
  - Coverage: **`93.5% (1174/1255)`** (`Pixel Formats` `120/120`, `ArcturusBuffer` `28/29`).

## Verified Metal conformance selectors 2026-12-30 (Fastboot `1dd50ca1e28e...`)
- Added 5 selector groups in `ArcturusEngineCA.m`:
  - `ArcturusIndirectCommandBuffer -gpuResourceID`
  - `ArcturusDevice -sparseTileSizeWithTextureType:pixelFormat:sampleCount:sparsePageSize:`
  - `ArcturusTexture -setOwnerWithIdentity:` (note: probe's `responds.resource.setOwnerWithIdentity_` tests `ArcturusBuffer`, so remains failing until added there too)
  - `ArcturusComputePipelineState -forwardProgressUsage`
  - `ArcturusBlitCommandEncoder -synchronizeResource:` & `-synchronizeTexture:slice:level:`
- Live verification on `chenfeng` (`UEFI000001`):
  - `gputest-probe` (as `/private/var/tmp/gputest`): **`pass=853 fail=131 total=984`** (`+6` from `847/137`; `exercise.blit.synchronizeResource_texture` and all 5 new responding checks **PASS**).
  - `gputest`: **`PASS=43 FAIL=2`** (`tessellation_support`, `raytracing_support`).
  - GPU stats: `submits=4286 done_fence=4286 last_fence=4286 recoveries=0 dvfs_switches=55 mhz=1100 bw=3 bw_levels=4 max_idx=5`, `gpu_temp_c10=594` (`59.4 C`).
  - Coverage: **`93.5% (1168/1249)`** (`done=1168`, `partial=52`, `missing/bug=29`).

## Verified `ArcturusTexture -rotation` fix & WidgetRenderer isolation 2026-12-29 (Fastboot `3e16bce0ef34...`)
- Fixed `ArcturusTexture -rotation` (`ArcturusEngineCA.m:6855`) to return `_turn`
  instead of hardcoded `0` (matching `darwinSetTurned:rotation:`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `adb shell log`: **`1458` `GPUCALL ok:true`**, `0` `ok:false`, `0`
    `GPUFAULT`, `0` `hung`, `0` `recoveries` (through `fence 3690`).
  - Coverage: **`92.8% (1146/1235)`** (`ArcturusTexture` `89.4%`, `84/94`).
  - User visual check: **no new glitches or flickering**.
- `WidgetRenderer_Default` blank-on-scroll investigation (parked for now):
  - `metal_not=WidgetRenderer_Default` (CPU) **fixed** blank-on-scroll widgets.
  - `methodCreatePort` GPU fence wait (`done=1`, real pixels `0xff235990`/`0xff467fb5` on `surface 66`) **did not fix** it (reverted).
  - `metal_ubwc_rt=0 metal_noubwc` **did not fix** it (reverted).
  - Temporary boot-args reverted; `config.plist` clean (`metal_not=` empty).

## Verified dual-pipe split-LM DPU `fb_flip` run 2026-12-29 (Fastboot `23802a4d8a17...`)
- UEFI shell `peek` confirmed `chenfeng`'s split-LM DisplayDxe setup:
  - `vig0` (`0x0ae05000`): `SRC_SIZE 618×2750`, `SRC_XY (0,0)`, `SRC0_ADDR 0xe3940000`, `YSTRIDE0 4944`, flush bit `0`.
  - `vig1` (`0x0ae07000`): `SRC_SIZE 618×2750`, `SRC_XY (618,0)`, `SRC0_ADDR 0xe3940000`, `YSTRIDE0 4944`, flush bit `1`.
  - `ctl0` (`0x0ae16000`); Android `splash_region = 0xe3940000..0xe643ffff` (`0x2b00000` bytes).
- Implemented dual-pipe split-LM `fb_flip` (`MiniIOMobileFramebuffer.cpp`), wired `scanout-pipe`/`scanout-flush-bit`/`ctl0` (`soc.dtsi`), `screen { statusbar-leading-shift = <0>; flip-region = <0x2b00000>; }` + `"display-scan"` (`board.dts`), and raised `dispcc` map size from `0x4000` → `0x10000` (`adreno.c`, required for `cliffs` `gdscr 0x9000` & `ahb 0x80a4`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `split-LM companion pipe at 0xae07000 also fetches 0xe3940000`
  - `3 frames of 13312 KB at 0xe3940000 0xeb800000 0xec500000`
  - Driver time dropped from **`6,752–8,353 µs` → `2,999–4,957 µs`** (~40–50% faster!).
  - **`0` flushes not taken in 25 ms, `0` underruns, `0` swaps before GPU work**.
  - `kern.darwin.gpu_stats`: `submits=2702 done_fence=2702 recoveries=0 dvfs_switches=74 mhz=220`, `64.2 C`.
  - User visual check: **no new glitches or flickering**.

## Verified 100% zero-copy dual-pipe QSEED3 direct `fb_scanout` 2026-12-29 (Fastboot `5028e3d07059...`)
- Implemented split-LM dual-pipe QSEED3 scaling (`pipeScaleHalf`, `fPipeSaved2[13]`) in `MiniIOMobileFramebuffer.cpp`, splitting `828×1792` evenly across `vig0` (`SRC_XY=(0,0)`, `414×1792 → 618×2750`) and `vig1` (`SRC_XY=(414,0)`, `414×1792 → 618×2750`).
- First test (`995ac07c069b...`) hit `34/51` (`2/3`) scanout with `1/3` CPU bilinear fallback, causing a subtle horizontal shake from subpixel phase alternation between QSEED3 and CPU scalers (`945–1,498 µs`).
- Raised `SCANOUT_SLOTS` `4 → 8` in `MiniIOSurface.cpp` (`5028e3d07059...`).
- Live verification on `chenfeng` (`UEFI000001`):
  - **`100%` zero-copy direct scanout:** `292/292`, `235/235`, `148/148`, `137/137`, `134/134`, `91/91`, `63/63`, `55/55`, `52/52`, `51/51`.
  - **Driver frame time:** **`11–13 µs`** (down from **`6,752–8,353 µs`** — **`~600×` faster**!).
  - **`0` flushes not taken in 25 ms, `0` underruns, `0` swaps before GPU work, `0` recoveries**.
  - User visual check: **shake is completely gone, no new glitches or flickering**.

## Verified `fb_hz=120` + MIPI DCS backlight 2026-12-29 (Fastboot `0ca56866fdfa...`)
- Dropped stale `surftrace=48 surftrace_of=WidgetRenderer` boot-args and enabled `fb_hz=120` (first flash `85eaee11b6ce...` hit a transient picker hang before kernel entry; `0ca56866fdfa...` booted cleanly).
- Live verification on `chenfeng` (`UEFI000001`):
  - **Past 60 Hz:** `364 frames in 5002 ms` (**`72 fps`** avg, **`364/364` zero-copy scanout**, `430 µs`/frame), `317 frames in 5003 ms` (**`63 fps`**, **`317/317` scanout**), idle drops back cleanly to `52 frames in 5004 ms` (**`13 µs`/frame**).
  - **`0` flushes not taken in 25 ms, `0` underruns, `0` swaps before GPU work, `0` recoveries**.
  - **MIPI DCS backlight active:** `backlight: board chenfeng, backend dcs, level 350` (`15..16383`, 2 bytes MSB first, command mode).
  - `kern.darwin.gpu_stats`: `submits=2502 done_fence=2502 recoveries=0 dvfs_switches=55 mhz=850`, **`53.5 C`**.
  - User visual check: **no new issues**.

## Verified native `1236×2750` 1:1 zero-copy direct scanout 2026-12-29 (Fastboot `d93f7f37197f...`)
- Enabled `fbwidth=0 fbheight=0` alongside `fb_hz=120` and dual-pipe `fb_scanout`.
- Live verification on `chenfeng` (`UEFI000001`):
  - `MiniIOSurface: scanout: 8 pieces of 13840 KB below 4 GB put aside for the window server's 1236x2750 frames`
  - `MiniIOMobileFramebuffer: scanout: the window server's 1236x2750 surfaces (stride 4992) stretched to the panel by both split-LM pipes' scaler, phase steps 0x200000 0x200000` (exact `1:1`)
  - **`100%` zero-copy direct scanout:** `209/209`, `78/78`, `53/53`, `51/51`.
  - **Peak FPS (true native `1236×2750`):** **`104.7 fps`** (`64 in 611 ms`); idle **`13–16 µs`/frame** (`10 fps`).
  - *(Previous `828×1792` `fb_hz=120` peak on `0ca56866fdfa...`: **`115.7 fps`**, `14 ms` longest, `0` over 20 ms!)*
  - **`0` flushes not taken in 25 ms, `0` underruns, `0` recoveries** (`submits=5303 done_fence=5303`, `66.2 C`).

## Verified dynamic 4-level GMU `HFI_BW_TABLE` DDR BCM scaling 2026-12-29 (Fastboot `edd8cb82f68e...`)
- Upgraded `adreno.c` `HFI_BW_TABLE` from `1` level (`0x40000000`, off) → `4` levels (`SH0`/`MC0`/`ACV` using `BCM_VOTE`: off, `512/1024`, `2048/4096`, `4096/8192`), coupled to GPU OPP in `step_core_power()` and `adreno_set_speed()` (`adreno_bw=0` kill switch), plus `bw=`/`bw_levels=` in `kern.darwin.gpu_stats`.
- Live verification on `chenfeng` (`UEFI000001`):
  - `adreno: gpu_speed set to 220 MHz (index 1, bw 1)` / `550 MHz (index 2, bw 2)` / `850 MHz (index 3, bw 3)` — **`57` live switches**!
  - `kern.darwin.gpu_stats`: `submits=2505 done_fence=2505 last_fence=2505 recoveries=0 dvfs_switches=57 mhz=220 bw=1 bw_levels=4 max_idx=3 dvfs=1 idle_ms=150`.
  - `283/283` zero-copy scanout, **`0` missed flushes, `0` underruns, `0` GPUFAULTs, `0` recoveries**, `69.3 C`.
  - User visual check: **no new issues**.

## Verified GPU vs software rendering benchmark 2026-12-29 (`edd8cb82f68e...`)
- Apples-to-apples `1024×1024` RGBA8 3×3 box blur (20 iterations, warmup excluded, SSH as `/private/var/tmp/Games`):
  - **CPU software (single-thread arm64e `-O2`):** **`16.715 ms/frame`** (`59.8 fps`)
  - **Adreno 735 Metal compute (`blur3x3`, `16×16` TG):** **`1.234 ms/frame`** (`810.1 fps`; raw `tl: M` GPU CB `1.058–1.198 ms`)
  - **Speedup:** **`13.54×` faster on GPU**
- 45-scene `gputest` rerun: **`PASS=43 FAIL=2`**, 30 timed GPU CBs total **`3.495 ms`** (`54–484 µs`, median `87 µs`), `326.5 ms` incl. SSH, `51.1 C`, `0` recoveries.

## Live Metal app coverage sweep 2026-12-29 (`edd8cb82f68e...`)
- Active `GPUCALL` submitters: `backboardd` (`1192`), `MercuryPosterExtension` (`117`), `Games` (`83`), `iconservicesagent` (`49`), `SpringBoard` (`11`) — **`0` failures**.
- Metal device initialized & alive with `0` crash-loops: `backboardd`, `SpringBoard`, `chronod`, `iconservicesagent`, `PosterBoard`, `CollectionsPoster`, `AegirPoster`, `ClockPosterExtension`, `WeatherPoster`, `PhotosPosterProvider`, `EmojiPosterExtension`, `GradientPosterExtension`, `Spotlight`, `WidgetRenderer_Default`, plus 12 widget extensions.
- Interactive Safari/WebKit, Maps, Photos, and BGMI-class game testing still pending (`[~]`).

## LRZ layout helper host test 2026-12-29
- Added `Texture::LrzLayout` + `Texture::computeLrzLayout()` (`texture.hpp`/`texture.cpp`, matching `fdl6_lrz_layout_init` for 1x/2x/4x/8x MSAA depth targets).
- Verified via host test `make -C graphics/arcturus test`: **`ok lrz_layout_matches_fdl6`** (324/325 pass; 1 pre-existing unrelated failure in `a_gmem_pass_split_by_a_draw_stores_what_dontcare_would_drop`). `o.lrzOff` remains `true` until buffer allocation + per-pass LRZ direction/clear tracking are wired and tested on hardware.

## Verified exact Gen7 IFPC (`HFI_FEATURE_IFPC`) 2026-12-29 (Fastboot `06b51a53ea2e...`)
- Pulled `chenfeng`'s live `/vendor_dlkm/lib/modules/msm_kgsl.ko` read-only from Android (`hwcg=1`, `ifpc=1`, `ifpc_count` `0x4E3 → 0x525`).
- Disassembled `gen7_hfi_send_ifpc_feature_ctrl` (`0x7e944`) & `a6xx_gmu_probe` (`0x51fc4`): Gen7 enables IFPC via `HFI_FEATURE_CTRL` (`msg=11`), `feature=9` (`HFI_FEATURE_IFPC`), `enable=1`, `hysteresis=0x1680` (`5760` ticks @ 19.2 MHz = `300 µs`) — NOT via `GMU_PWR_COL_INTER_FRAME_CTRL` (`0x50c0`).
- *(Also recorded Android `gpu_available_frequencies`: `255/353/500/633/684/736/835/900/950/1000/1100 MHz`.)*
- Wired into `adreno.c` with `adreno_ifpc=0` kill switch (`darwin_gpu_recover()` already holds `GMU_PWR_COL_KEEPALIVE=1`).
- Live verification on `chenfeng` (`UEFI000001`):
  - `adreno: 17: about to send the GMU enable IFPC: message 11, 4 words, number 6`
  - `adreno: 17: the GMU accepts enable IFPC`
  - `adreno: 17: Gen7 IFPC enabled (feature 9, hyst 0x1680 ticks)`
  - `kern.darwin.gpu_stats`: `submits=4060 done_fence=4060 recoveries=0 dvfs_switches=94 mhz=850 bw=3 bw_levels=4`, `61.0 C`.
  - `100%` zero-copy scanout (`230/230`, `142/142`, `98/98`, `88/88`, `65/65`, `51/51`), **`0` missed flushes, `0` underruns, `0` GPUFAULTs, `0` recoveries**.
  - User visual check: **no new issues**.

## Verified exact `chenfeng` 5-step Adreno 735 OPP table up to `1100 MHz` 2026-12-29 (Fastboot `f6517e459d52...`)
- Replaced placeholder `220/550/850 MHz` (`64/128/192` — `850 MHz` had only `633 MHz`'s voltage!) with exact `qcom,gpu-pwrlevels` from `chenfeng` `device-tree.dtb` (matched 1:1 against live `gfx.lvl`):
  - `255 MHz` (`56`), `500 MHz` (`128`), `736 MHz` (`256`, default), `900 MHz` (`384`), **`1100 MHz` (`432`, max)**.
- Live verification on `chenfeng` (`UEFI000001`):
  - `adreno: chenfeng: Adreno 735 (chip 0x43030b00), 5 speeds up to 1100 MHz, default 736 MHz`
  - `adreno: 17: the GMU accepts enable IFPC`
  - Live switching: `255 MHz (index 1, bw 1)` ↔ `500 MHz (index 2, bw 2)` ↔ `1100 MHz (index 5, bw 3)` (**`68` switches**).
  - **`1024×1024` Metal `blur3x3` benchmark (×20):** **`0.997 ms/frame` (`1,003.3 fps`, raw CB `853–959 µs`)** — **`+23.9%` faster** than `850 MHz` (`1.234 ms`, `810.1 fps`).
  - `kern.darwin.gpu_stats`: `submits=2552 done_fence=2552 recoveries=0 dvfs_switches=68 mhz=255 bw=1 bw_levels=4 max_idx=5`, **`56.3 C`** idle.

## Verified `fb_beat=1` 120 Hz frame pacing 2026-12-30 (Fastboot `c57dd8b929c5...`)
- Enabled `fb_beat=1` alongside `fb_hz=120`, `adreno_speed=5` (`1100 MHz`), Gen7 IFPC, DDR BCM scaling, and 100% zero-copy dual-pipe QSEED3 `fb_scanout`.
- Live verification on `chenfeng` (`UEFI000001`):
  - `384 frames in 5005 ms (76 fps), 127 us driver, 300/384 waited 3601 us for next refresh`
  - `242 frames in 5006 ms (48 fps), 386 us driver, 182/242 waited 4404 us for next refresh`
  - **`100%` zero-copy scanout** (`384/384`, `242/242`, `161/161`, `123/123`, `110/110`), **`0` missed flushes, `0` underruns, `0` swaps before GPU work**.
  - `kern.darwin.gpu_stats`: `submits=2926 done_fence=2926 recoveries=0 dvfs_switches=58 mhz=1100 bw=3 bw_levels=4 max_idx=5`, **`57.0 C`**.
  - User visual check: **no new issue**.
  - *(Note: prior `1100 MHz` peak FPS bursts on `f6517e459d52...` hit **`123.1 fps`** / **`120.9 fps`** longest `12 ms`, `0` over 20 ms!)*

## Double-tap to wake + display power/sleep sequencing + `gen71100_*` firmware restore 2026-12-30 (Fastboot `bad33db1a474...`)
- `input.c` + `backlight.c`: added `darwin_backlight_is_dark()` (`power == 0`) and double-tap-to-wake filter (`450 ms`, `8000` norm units, `1500 ms` wake pass-through, `touch_dt2w=0` / `kern.darwin.touch_dt2w` toggle, buttons & 5-finger exit always bypass). **LIVE-VERIFIED** on `chenfeng` (`bad33db1a474...`).
- `backlight.c`: factored `dcs_send_words()` + added `dcs_send_cmd()` for MIPI DCS `0x28`/`0x29` Display Off/On behind opt-in `bl_dcs_sleep=1` / `hw.backlight.dcs_sleep` (default `0`).
- `inject_backlight.c`: removed default `+24h` padding on `-[SBBacklightIdleTimer _effectiveTimeoutForBaseTimeout:]` (`sb_idle_hold=1` opt-in, `bl_trace=1` logs timeouts). Auto-Lock deferred (user waited 30s on Home Screen where Auto-Lock is 60s).
- Root cause fix for missing GPU/black wallpapers after `root26-darwin.sh` rebuild: restored `gen71100_gmu.bin`/`_sqe.fw`/`_zap.mdt`/`_zap.b02` in `kernel/firmware/chenfeng/fw/` (byte-identical to `a660_*`). Verified live on `bad33db1a474...`: **`Gen7 IFPC enabled`**, `submits=2988 done_fence=2987 recoveries=0 dvfs_switches=71 mhz=1100 bw=3 bw_levels=4 max_idx=5`, `54/54` zero-copy scanout, `0` underruns, wallpapers back.
- Fresh iOS Data reset performed over Android `adb` by writing `workspace-files/darwin_kernel/var-apfs/var-apfs.tmpl` (3 runs, `49,283,072` blocks) onto `/dev/block/sda32` at block `3145728` (`NXSB` verified, 12 GiB System volume untouched).

## LRZ early-Z pass & per-draw state wired 2026-12-30 (host tests)
- `graphics/arcturus/include/arcturus-engine/render.hpp`: added `RenderPass::lrzGpuAddress` and `render::Options::lrzEnable` (keeping `alignof(Options) == 1`).
- `graphics/arcturus/src/render.cpp`: emits per-pass `GRAS_LRZ_BUFFER_BASE`/`PITCH`/`FAST_CLEAR_BUFFER_BASE` + A7xx `CNTL2` clear, and per-draw `GRAS_LRZ_CNTL`/`RB_LRZ_CNTL` handling `Less`/`LessEqual` (`dir=2`), `Greater`/`GreaterEqual` (`dir=1`, `GREATER`), `hasKill` (drops `LRZ_WRITE`/`DIR_WRITE`), `depthRegid` (disables LRZ), and `Always` (disables LRZ).
- `graphics/arcturus/validation/render_test.cpp`: added LRZ pass & per-draw test cases. `make test` (`-Wall -Wextra -Werror`): **`324/325` PASS** (only pre-existing `a_gmem_pass_split_by_a_draw_stores_what_dontcare_would_drop` failure). Runtime LRZ buffer allocation + `metal_lrz=1` live benchmark pending.

## Verified LRZ `GREATER` early-Z speedup + `SCANOUT_SLOTS=12` zero-shake fix 2026-12-30 (Fastboot `c11ee93c9062...`)
- **LRZ runtime wiring + A7xx fixes:**
  - `command.hpp`, `arcturus_engine.h`, `c_api.cpp`, `render.cpp`: added `CommandBuffer::setLrz()` / `arcturus_engine_cb_set_lrz()`, per-pass LRZ buffer via `piece()` on `LoadAction::kClear` with ARM64 `dc civac` + `dsb sy`.
  - `ArcturusEngineCA.m`: added `hm_lrz_on()` reading `metal_lrz=` + live `/private/var/tmp/darwin-lrz` override (default `0`).
  - Fixed from Mesa 25.0.7 `a6xx.xml` / `tu_lrz.cc`: `LRZ_DIR_LE=1`, `LRZ_DIR_GE=2` (were inverted), removed A6xx-only `DISABLE_ON_WRONG_DIR` & `DIR_WRITE` without FC buffer, and added **`REG_A7XX_GRAS_LRZ_DEPTH_BUFFER_INFO` (`0x8113`) = `DEPTH6_32`**.
  - Live `gputest`: **`43/45 PASS` (`0` hash/result diffs vs LRZ=0, `0` recoveries)**.
  - Live 32-layer depth overdraw benchmark (`lrz_bench_gt.m`): `GREATER` **`3.068→2.328 ms` (`325.9→429.5 fps`, `+31.8%`!)**, repeat `2.733→2.377 ms` (`gpu 2216–2382 → 1820–1923 µs`), **`center_px=ff1b00ff` bit-exact**. `LESS` (`memset(0xff)`) still returned `000000ff` (needs hardware `LRZ_CLEAR` / `Z16_UNORM` 2D clear).
- **LRZ `LESS` mode fixed & verified live on `16165148eb43...` (`GRAS_LRZ_BUFFER_PITCH.PITCH` entry units):**
  - Found in Mesa 25.0.7 `fdl6_lrz_layout_init` (`freedreno_lrz_layout.h:58-64`) & `tu_lrz.cc:87`: `PITCH` takes **16-bit entries** (`lrzLayout.pitch / 2u`), not bytes (`2×` too wide read past `lrzPiece`).
  - Live `LESS` (`lrz_bench.m`): **`center_px=ff1b00ff` bit-exact!** GPU time **`2209–2553 → 1960–2071 µs`** (warmup **`6807/5114/6347 → 2408/2753 µs`**).
  - Live `GREATER` (`lrz_bench_gt.m`): **`center_px=ff1b00ff` bit-exact!** GPU time **`2271–3174 → 1898–2041 µs`** (warmup **`6691/5170 → 2390/3072 µs`**).
  - Live `gputest` with `LRZ=1`: **`43/45 PASS`**, `submits=5039`, **`0` recoveries**. Flipped `hm_lrz_on()` default to `1` (`metal_lrz=0` kill switch).

## Verified `0d7c9d9e5c72...` health + `WidgetRenderer_Default` cutout geometry 2026-12-30
- **Live health on `0d7c9d9e5c72...` (`LRZ=1` default, `SCANOUT_SLOTS=12`, `left_ftch=0/right_ftch=0`):**
  - `100%` direct zero-copy scanout (`102/102`, `229/229`, `121/121`, `74/74`, `51/51`), **`14–15 µs`** driver time, **`0` underruns**, `submits=1888 recoveries=0 mhz=1100 bw=3`.
  - Split-LM overfetch note: `left_ftch=4/right_ftch=4` with `SSPP_SRC_SIZE == srcW` skewed DPU line fetch (reverted cleanly to `0/0`). Future seam fix must adjust `SSPP_SRC_XY` and `SSPP_SRC_SIZE` together per `dpu_hw_sspp.c`.
- **`WidgetRenderer_Default` blank-on-scroll geometry pinned down (`wp_view.png`, `ctrl_view.png`, `stk_view.png`):**
  - Added `@synchronized(self)` around `_shadowBase`/`_shadowSeed` in `ArcturusEngineCA.m` (real thread-safety fix) and enabled `darwin-log-draws` for `WidgetRenderer_Default`.
  - Ruled out `dedupRegs` (`darwin-nodedup` still broke on stack scroll) and `kGmemInlineState` (`1052672` still broke).
  - Exact pixel measurements show every affected white card leaves **two `88 px` (`44 pt` corner-radius) end caps** and drops the **middle stretched bar** along the major axis: wide `712×333` (`88 | 536 GAP | 88`), small `333×333` (`88 | 157 GAP | 88`). Only `WidgetRenderer_Default`'s white rounded-rect card breaks; Notes/Batteries/Maps stay intact.
- **Horizontal shake fix (`SCANOUT_SLOTS=12` + strict `PurpleGfxMem`):**
  - Diagnosed via `scanout miss:` log: `surface 68` had `addr=0 phys=0` after `no piece put aside free` dropped scanout to `2/3` (`34/51`, `149/224`, `~1,437–2,404 µs` CPU bilinear fallback).
  - Kept strict `strcmp(who, "backboardd") == 0 && region != NULL && region->isEqualTo("PurpleGfxMem")` filter and raised `SCANOUT_SLOTS` `8 → 12`.
  - Live verification on `c11ee93c9062...`: **`100%` direct zero-copy scanout (`329/329`, `239/239`, `216/216`, `102/102`×6)**, **`12–17 µs`** driver time, **`0` underruns, `0` `scanout miss:`, `0` shake**.

## Verified `OS4.0.2.0` dual-boot + Settings icons rendering 2026-12-31 (Fastboot `d2738c987275...`)
- Rebuilt `tmp/chenfeng/dual-flash.img` (`d2738c987275e6cc7b8058c4b0da1752de31034081eea957a6a74db77c129e02`) from `OS4.0.2.0_XNCMIXM_chenfeng_by_MrKK_Ashiyan/images/boot.img` (`d6345667aa4f...`, header v4, `image_size=0x22a0000`) + freshly rebuilt iOS 27.2 (`24B119`) `system27-full.apfs` (`075c533a39b6...`, stored directly in `workspace-files/darwin_kernel/ios27/`).
- Flashed `boot_a` via `fastboot flash boot_a` (`vbmeta`/`vbmeta_system`/`vendor_boot`/`recovery` untouched); added the generic ROM-update patching guide to `DUAL-BOOT-GUIDE.md`.
- Live verification on `UEFI000001`: iOS 27.2 booted cleanly, `0` SMMU faults, `0` hang/GPUCALL failures, `thermal: hottest sensor 60.2 C`.
- User confirmed **Settings icons are rendering correctly now** (updated `tools/gpu-coverage.py` and `GPU-TRACKER.md`; coverage now **`96.3%` (`1212/1258`), `partial=19`, `missing/bug=27`**).

## devdrm.xyz Safari white-page bisect 2027-01-01 (local WiFi test server)
- Served test pages from Mac LAN (python http.server) and opened each in chenfeng Safari via rwtouch open URL + screenshot white%:
  HTML/JS/module/fetch/canvas/WebGL1/WebGL2 (red triangle on green)/fonts/React-like module/Spline viewer script all render (white 0.9-3.5%).
- Real https://devdrm.xyz initially 98.1% white; mirrored copy with error beacon: React JS runs, rootHTML=7634, no JS error/rejection. JS-only variant renders dark; full CSS variant initially 97.8% white.
- CSS bisect: oklch/color-mix/gradient/backdrop-filter/opacity/transform/shadow/radial pass; large filter:blur/drop-shadow and mix-blend-mode:screen intermittently white (97.8-98.6%), small elements pass. Same page later renders (mirror footer visible, white 0.2%), so this is intermittent compositor/filter-surface seed/damage (same class as widget white), not WebGL/WebKit JS failure.
- After repeated filter pages + real site open, display went black (screenshot 1236x2750 all zero, SSH alive, many ReportCrash/MTLCompilerService processes). No hot-swap fix applied; next: capture GPUCALL/WebKit.GPU log during first cold load, check filter offscreen IOSurface seed/alpha and MTLCompiler crash.
- Retest 2027-01-01 after WiFi reconnect: home baseline white 11.3%. PASS f-blur-small 2.7%, blend-screen 0.4%, blur-300/500/700-20 0.3%, vh100-screen 3.4% (home recovers 11.3% after each). FAIL white css-filter 97.9%, f-dropshadow 97.8%, vh100-blur 97.8%, devdrm-mirror 97.8%, https://devdrm.xyz 98.1%. WebKit.GPU PID churned 394->495->591->675->1022 across pages (crash/restart), ReportCrash present, 6 MTLCompilerService alive. 3 stress cycles: intermittent flips to PASS (devdrm-mirror 0.1% all cycles, vh100-blur/f-dropshadow pass by cycle 2-3), then white stuck 97.8% (lock/home no recovery), respring -> black 100% (828x1792 all zero), lock/home no recovery, SSH/SpringBoard/backboardd alive. Black reproduced only after repeated filter stress + respring, not single page.

## css-filter white page root cause + fix 2027-01-01 (composed, NOT flashed)
- Cold repro (killall MobileSafari, rwtouch open http://10.146.188.244:8899/css-filter.html): white 97.9% (828x1792), home recovers 12.6%. WebKit.GPU PID churned 492->525->546->568->590 and again 677->686->688->691->700->714->734->760, ReportCrashService per death, MobileSafari: GPUProcessCrashedTooManyTimes.
- oslog evidence (the crash, every cycle): `com.apple.WebKit.GPU fault com.apple.coreanimation:Metal Metal failed to build compute pipeline / label=com.apple.coreanimation.blur_copy_compute / the front end refused it: interface: an imageblock input`. Not IOSurface seed/damage: CA builds its tile-shader blur kernel, Mesa AIR front end refuses imageblocks, CA treats the failed pipeline as fatal and the GPU process aborts.
- Why only WebKit.GPU / full-screen filter: profile 5 (Apple4, given to com.apple.WebKit.GPU for WebGL 2.0 in a50f57c4) made the base class answer supportsTileShaders=YES (no override existed); other processes at profile 1 answer NO and CA takes the non-tile blur path. Small blurs pass because CA only picks blur_copy_compute for large/full-screen filters.
- Fix (kernel repo, graphics/arcturus/runtime/ArcturusEngineCA.m): explicit `-supportsTileShaders { return NO; }` beside supportsRaytracing -- this GPU has no tile memory at any profile; WebGL 2.0 keeps Apple4.
- Built ArcturusEngine 687b92d5fa2bd8b8c05baa0fd6d4f72d191eefe2fba918f63b469a6d353e5b7e (9309824 bytes, -[ArcturusDevice supportsTileShaders] in nm), swapped into root26 tree, remade root26-darwin.apfs 43d3d624c4e3eba49dc9f41301030fff4fd2140f80aae3ae5fbfc32141be6ff1, staged to EFI OC/Darwin+Kernel root.apfs, composed tmp/chenfeng/dual-flash.img 545d4644db2ad1126a9fa3a3c3d3d31b182f0ce817242b1275eebc944571b064 (100663296 bytes; previous c2d2ae58... backed up as dual-flash-prev-c2d2ae.img). verify-dual-install exit 0, Android kernel identical to stock, boot-menu-only. NOT flashed; /darwin is read-only on the phone so no SSH hot-swap. Verify after flash: css-filter white% low + WebKit.GPU PID stable + home recovers, then mark tile done.

## css-filter tile fix narrowed 2027-01-01 (composed, NOT flashed)
- Broad supportsTileShaders=NO image 545d4644 flashed: wallpaper black 100%, soft glass broken, home respring (user + screenshot).
- Narrowed in ArcturusEngineCA.m: NO only to com.apple.WebKit.GPU, [super supportsTileShaders] for every other process (SpringBoard/backboardd keep profile answer).
- Rebuilt small root 6a34573a, staged RamDisk/Darwin/Kernel root.apfs, composed menu dual-flash.img 67d7661c922e4a4e034055ffbabd4a7b7673093180154e4bfc28c68a5db395f8, verify-dual exit 0. NOT flashed. Verify: wallpaper/glass/home first, then css-filter only.

## css-filter narrow tile fix verify 2027-01-01 (ee695522 flashed, FAIL)
- Home PASS: wallpaper/glass back, screenshot black 0.9% white 3.7% nonzero 99.2% (broad-NO black wallpaper fixed by narrowing).
- css-filter FAIL: cold Safari GET /css-filter.html 304, screenshot white 98.4% then 97.9% (dark 1.0%), WebKit.GPU PID churn 448->545, MobileSafari 427 stable. Narrow supportsTileShaders=NO only WebKit.GPU did not stop white/crash; CA may check Apple4 family directly or cached device answer. Next: oslog blur_copy confirm on this build, then fix CA blur path / profile answer.

- 2027-01-01 css-filter iter2: narrow tile NO still white97.9 PID churn; CA keys tile blur off family not supportsTileShaders. supportsFamily WebKit.GPU YES Apple4(1004) only, NO Apple1-3/Common, others unchanged. Image 869d8912 menu, new OS4 boot d6345667, not flashed.

- 2027-01-01 iter2 869d8912 verify: home black 1.0% white 11.2% PASS; css-filter white 98.6% FAIL, WebKit.GPU PID 396->472 churn. Family-split did not stop CA blur_copy crash.

## devdrm.xyz / css-filter imageblock crash FIXED 2027-01-01 (`131e33c4`, `f4be784c`)
- Root cause confirmed live via `oslog` (`devdrm_live.log`): `com.apple.WebKit.GPU` crashed 4× in 15s (`domain:coreanimation(13) code:10`) on `label=com.apple.coreanimation.downsample_8_compute` (`interface: an imageblock input`) because `featureProfile = 5` / `supportsFamily:1004` returned `YES` to CoreAnimation too.
- Fix (`hakios-xnu-kernel` `131e33c4`, `ArcturusEngineCA.m`): keep `featureProfile = 1` for `com.apple.WebKit.GPU` and answer `supportsFamily:1004` (`Apple4`) as `YES` only when `backtrace()`/`dladdr()` finds `ANGLE` before `QuartzCore` (`QuartzCore` gets `NO`, others get `[super supportsFamily:family]`).
- Flashed `tmp/chenfeng/dual-flash.img` (`f4be784c108d2276c331e0dff57a1dfdfd600886a4424efbca3f384a7348debc`, `96 MiB`, `ArcturusEngine` `9383248` B, `boot-args` `811` B).
- Verified live on `root@10.146.188.162`:
  - `https://devdrm.xyz` loads, renders, scrolls, reloads (`dd2.png`, `dd4.png`, `dd5.png`). Across load (`34,197` lines), reload (`27,828` lines), and 6 taps (`40,402` lines): **0** `downsample_8_compute`, **0** `imageblock`, **0** `coreanimation(13)`, **0** `Metal failed`, **0** `WebKit.GPU` exit handlers.
  - WebGL 2.0 + CSS `filter: blur(12px)` + `backdrop-filter: blur(16px)` test passed (`webgl2:true`, `version:"WebGL 2.0"`, `lost:false`, `err:0`, `px:[26,204,76,255]`, `vao:true`, `tex3d:true`, `wgl2.png`).

## chenfeng GPU TSENS bug FIXED 2027-01-01 (`9139784b`)
- Live Android DT (`thermal-zones` + `tsens*@*`) proved `0xc228000` sensors `1..2` are **`cpuss-0` (`87.6 C`) / `cpuss-1` (`69.7 C`)**, while **`gpuss-0..3` (`55.7–58.5 C`)** are **`tsens1@c229000` sensors `8..11`**.
- Prior builds read `cpuss-0`/`cpuss-1` as GPU temp, jumping `52.7 -> 90.3 -> 92.3 C` in <1 s under WebKit layout bursts and throttling the GPU down to **`255 MHz` / `bw=1`** mid-animation.
- Fixed `arch/arm64/boot/dts/chenfeng/soc.dtsi` (`adreno.tsens = <0x0c229000>`) and `drivers/board/adreno.c` (`adreno_tsens_range()`: `first=8, count=4` for `0x0c229000`).
- Flashed `tmp/chenfeng/dual-flash.img` (`9139784b6559671b18a4b922196e27d8a35c9eb5d075c03ec45b8ed41edf04e4`, `boot_a` read-back verified over Android ADB).
- Verified live on iOS (`root@10.146.188.162`):
  - `kern.darwin.gpu_temp_c10`: **`50.1–68.8 C`** (real `gpuss-0..3`), GPU boosts straight to **`1100 MHz` / `bw=3`**, `0` recoveries.
  - Controlled Safari 20-div mouse-trail A/B benchmark before vs after:
    - `trail_tf`: `101.1 -> 113.3 fps` (`p95 18 -> 9 ms`)
    - `blobs_blend`: `56.5 -> 102.0 fps` (`p95 25 -> 15 ms`)
    - `blobs_blur`: `55.8 -> 89.6 fps` (`p95 26 -> 16 ms`)
    - `blobs_blur_blend` (`devdrm.xyz` exact combo): `7.6–64.1 fps (p95 286 ms) -> 67.8 fps (avg 14.8 ms, p95 20 ms)`
    - `blobs_blur_blend_tf`: `104.7 -> 105.1 fps` (`p95 13 ms`)
