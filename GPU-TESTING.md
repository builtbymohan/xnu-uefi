# Chenfeng GPU testing — guide for humans and other AIs

Device: Xiaomi 14 Civi (chenfeng, SM8635), Adreno 735, iPhone12,1 / iOS 27.2.
Tracker: `GPU-TRACKER.md` (same folder). Harness: `gpu-test/`.
Heads when written 2026-12-23: xnu-uefi `04781ce`, kernel `33c54c32`
(+ uncommitted gpulog logger in kernel, see below).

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
`boot/opencore/opencore dual tmp/chenfeng/EFI --boot workspace-files/chenfeng-backup/Darwin-backup/chenfeng-boot_a-676ca3f3428a.img --arg darwin.keys=invert -o tmp/chenfeng/dual-flash.img`
Add `gpulog=1 gpu_log=1` to boot-args in `tmp/chenfeng/EFI/OC/config.plist`.
Working metal_not: `SpringBoard,iconservicesagent,WidgetRenderer_Default`
(no CollectionsPoster — that config stuck at logo 2026-12-23).

## Flash + run (exact order)
1. Reboot, **hold volume-up -> Android**. Flash boot_a from Android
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
- Never flash without Android (volume-up); iOS boot = press nothing.
- Report after every flash: what changed, verify hash, log result.
- Do not reapply init/init.c var-rename (discarded by user 2026-12-23).
- IPA installer commits were deleted from history; kernel ends GPR audio
  `16106e86` + CMPhoto `33c54c32`. Do not reintroduce unasked.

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
Probe: repeated fill0 dispatch, first buffer PASS, new buffers zero, sentinel in first buffer overwritten = stale IBO descriptor. Fix compute.cpp CACHE_INVALIDATE before CP_LOAD_STATE6 loads (table slab reused same address). Image 43654223798f284896600745ad7b1af03d1e90cc59ef35ac5194e987b60e48ac ready; flash Android volume-up, iOS press nothing, Wi-Fi SSH run /tmp/Games gputest, expect compute_buffer+atomics PASS.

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
(Android volume-up, iOS press nothing, Wi-Fi SSH rerun gputest + ssbo-probe, expect no dialog).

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
(root fe358b0f...), flash Android volume-up, iOS press nothing,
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
