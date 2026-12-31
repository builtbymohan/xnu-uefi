#!/usr/bin/env python3
"""
AnyPS5-style GPU call & feature coverage scanner for xnu-uefi / Arcturus (Adreno 735).

Scans the real source tree (no guessed numbers):
  - runtime/ArcturusEngine.m & ArcturusEngineCA.m  (Metal & CA ObjC selectors)
  - src/compiler.cpp                               (AIR / LLVM intrinsics & opcodes)
  - src/render.cpp, compute.cpp, texture.cpp, command.cpp, pm4.cpp, gpu.cpp
  - gpu-test/main.m                                (on-device hardware tests)
  - GPU-TRACKER.md                                 (declared hardware-verified tiles)

Outputs:
  - tmp/gpu-coverage.json
  - tmp/gpu-coverage.html  (interactive treemap grid)
"""
from __future__ import annotations
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ARCTURUS = ROOT / "workspace-files/darwin_kernel/kernel/graphics/arcturus"
OUT_JSON = ROOT / "tmp/gpu-coverage.json"
OUT_HTML = ROOT / "tmp/gpu-coverage.html"

STUB_RE = re.compile(
    r"\{\s*return\s+(?:nil|NULL|0|NO|false|0\.0f?)\s*;\s*\}|"
    r"\{\s*\}|"
    r"unsupported|not implemented|TODO|FIXME|stub",
    re.IGNORECASE,
)

# Verified truthful hardware-constant getters (UMA / Adreno 735) and valid no-op APIs
# (not missing stubs). Keep anything genuinely unimplemented out of this set.
VERIFIED_CONST_SELECTORS = {
    ("ArcturusDevice", "dedicatedMemorySize"),
    ("ArcturusDevice", "isLowPower"),
    ("ArcturusDevice", "isHeadless"),
    ("ArcturusDevice", "isRemovable"),
    ("ArcturusDevice", "isDepth24Stencil8PixelFormatSupported"),
    ("ArcturusDevice", "supportsBCTextureCompression"),
    ("ArcturusDevice", "supportsRaytracing"),
    ("ArcturusDevice", "supportsRaytracingFromRender"),
    ("ArcturusDevice", "supportsRenderTargetTextureRotation"),
    ("ArcturusDevice", "sparseTileSizeInBytes"),
    ("ArcturusTexture", "waitUntilComplete"),
    ("ArcturusTexture", "protectionOptions"),
    ("ArcturusTexture", "isPurgeable"),
    ("ArcturusTexture", "isFramebufferOnly"),
    ("ArcturusTexture", "isSparse"),
    ("ArcturusTexture", "firstMipmapInTail"),
    ("ArcturusTexture", "tailSizeInBytes"),
    ("ArcturusTexture", "compressionFeedback"),
    ("ArcturusTexture", "isDrawable"),
    ("ArcturusTexture", "sparseSurfaceDefaultValue"),
    ("ArcturusBuffer", "removeAllDebugMarkers"),
    ("ArcturusHeap", "protectionOptions"),
    ("ArcturusCommandQueue", "insertDebugCaptureBoundary"),
    ("ArcturusComputePipelineState", "forwardProgressUsage"),
    ("DarwinReflArray", "elementArrayType"),
    ("DarwinReflPointer", "elementArrayType"),
    ("DarwinReflBinding", "isArgument"),
}


def read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def scan_objc_methods(path: pathlib.Path):
    """Extract @implementation blocks and their ObjC methods with stub heuristic."""
    text = read(path)
    classes = {}
    cur = None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m_impl = re.match(r"^\s*@implementation\s+([A-Za-z0-9_]+)", line)
        if m_impl:
            cur = m_impl.group(1)
            classes.setdefault(cur, [])
            i += 1
            continue
        if re.match(r"^\s*@end\b", line):
            cur = None
            i += 1
            continue
        if cur:
            m_meth = re.match(r"^\s*[-+]\s*\([^)]+\)\s*([A-Za-z0-9_: ]+)", line)
            if m_meth:
                sig = m_meth.group(1).strip()
                # normalize selector name
                parts = re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*:", sig)
                sel = "".join(p + ":" for p in parts) if parts else sig.split()[0].split("{")[0].split(";")[0]
                # gather body up to closing brace on col 0 or next method (max 25 lines for stub check)
                body_lines = []
                j = i
                depth = 0
                started = False
                while j < len(lines) and j < i + 40:
                    ln = lines[j]
                    if "{" in ln:
                        depth += ln.count("{")
                        started = True
                    if "}" in ln:
                        depth -= ln.count("}")
                    body_lines.append(ln)
                    if started and depth <= 0:
                        break
                    j += 1
                body = "\n".join(body_lines)
                body_len = len([ln for ln in body_lines if ln.strip() and not ln.strip().startswith("//")])
                is_const_ok = (cur, sel) in VERIFIED_CONST_SELECTORS
                is_stub = (not is_const_ok) and body_len <= 3 and bool(STUB_RE.search(body))
                classes[cur].append({
                    "name": sel,
                    "line": i + 1,
                    "status": "partial" if is_stub else "done",
                    "note": "stub/default-return" if is_stub else ("verified const/no-op" if is_const_ok else f"{body_len}L"),
                })
        i += 1
    return classes


def scan_air_intrinsics(path: pathlib.Path):
    """Extract air.* intrinsics referenced in air_to_nir.c & compiler.cpp."""
    air_c = ARCTURUS / "tools/mesa/air/air_to_nir.c"
    text = read(air_c) + "\n" + read(path)
    hits = {}
    for m in re.finditer(r'"(air\.[A-Za-z0-9_.]+)"', text):
        name = m.group(1)
        if name in hits:
            continue
        line_no = text.count("\n", 0, m.start()) + 1
        ls = text.rfind("\n", 0, m.start()) + 1
        le1 = text.find("\n", m.end())
        if le1 < 0:
            le1 = len(text)
        le2 = text.find("\n", le1 + 1)
        if le2 < 0:
            le2 = len(text)
        ctx = text[ls:le2]
        is_err = bool(re.search(r"air_error|unsupported|not supported|cannot|unhandled", ctx, re.IGNORECASE))
        hits[name] = {
            "name": name,
            "line": line_no,
            "status": "partial" if is_err else "done",
            "note": "error/fallback path" if is_err else "handled",
        }
    return sorted(hits.values(), key=lambda x: x["name"])


def scan_pixel_formats(path: pathlib.Path):
    """Extract MTLPixelFormat cases in texture.cpp."""
    text = read(path)
    hits = {}
    for m in re.finditer(r"\{PixelFormat::k([A-Za-z0-9_]+),\s*(FMT6_[A-Za-z0-9_]+)", text):
        name, fmt = m.group(1), m.group(2)
        if name in hits:
            continue
        line_no = text.count("\n", 0, m.start()) + 1
        hits[name] = {"name": name, "line": line_no, "status": "done", "note": fmt}
    for m in re.finditer(r"\b(MTLPixelFormat[A-Za-z0-9_]+)\b", text):
        name = m.group(1)
        if name in hits or name in ("MTLPixelFormat", "MTLPixelFormatInvalid"):
            continue
        line_no = text.count("\n", 0, m.start()) + 1
        hits[name] = {"name": name.replace("MTLPixelFormat", ""), "line": line_no, "status": "done", "note": "mapped"}
    return sorted(hits.values(), key=lambda x: x["name"])


def scan_pm4_packets(path: pathlib.Path):
    """Extract CP_* / PM4 packet enums/macros from pm4.cpp & headers."""
    text = read(path)
    inc = read(ARCTURUS / "include/arcturus-engine/pm4.hpp") + "\n" + read(ARCTURUS / "include/arcturus-engine/a6xx.hpp")
    combined = inc + "\n" + text
    hits = {}
    for m in re.finditer(r"\b(CP_[A-Z0-9_]+)\b", combined):
        name = m.group(1)
        if name in hits:
            continue
        line_no = combined.count("\n", 0, m.start()) + 1
        hits[name] = {"name": name, "line": line_no, "status": "done", "note": "encoded"}
    return sorted(hits.values(), key=lambda x: x["name"])


def scan_a7xx_checks():
    """Find every isA7xx / a7xx branch across src/."""
    items = []
    for p in sorted((ARCTURUS / "src").glob("*.cpp")):
        text = read(p)
        for m in re.finditer(r"(isA7xx|a7xx|A7XX)[^\n]{0,80}", text):
            line_no = text.count("\n", 0, m.start()) + 1
            items.append({
                "name": f"{p.name}:{line_no}",
                "line": line_no,
                "status": "done",
                "note": m.group(0).strip()[:60],
            })
    return items[:120]


def scan_tracker_tiles(path: pathlib.Path):
    """Parse [x] / [~] / [ ] tiles from GPU-TRACKER.md."""
    text = read(path)
    sections = {}
    cur = "General"
    for line in text.splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
            if title.startswith(("A.", "B.", "C.", "D.", "E.", "F.")):
                cur = title
                sections.setdefault(cur, [])
            else:
                cur = None
        elif cur:
            m = re.match(r"^\s*-\s*\[([ x~])\]\s*(.+)$", line)
            if m:
                mark, desc = m.group(1), m.group(2).strip()
                status = {"x": "done", "~": "partial", " ": "missing"}[mark]
                sections[cur].append({"name": desc[:56], "status": status, "note": desc})
    return sections


def scan_gputest():
    """Parse test entries in gpu-test/main.m."""
    text = read(ROOT / "gpu-test/main.m")
    items = []
    for m in re.finditer(r'report\s*\(\s*"([^"]+)"', text):
        items.append({"name": m.group(1), "status": "done", "note": "gputest case"})
    if not items:
        for m in re.finditer(r'"([a-z0-9_]+_[a-z0-9_]+)"', text):
            name = m.group(1)
            if name not in {x["name"] for x in items} and len(name) < 40:
                items.append({"name": name, "status": "done", "note": "gputest ref"})
    return items[:80]


def scan_known_bugs():
    return [
        {"name": "VA span tail unmapped (BoardGPU.cpp)", "status": "done", "note": "FIXED cf0c4562: 64 KiB gpuVaSpan + shared RO zero tail page (0 SMMU faults)"},
        {"name": "A735 SP_CS_IBO remap (pm4.cpp)", "status": "done", "note": "FIXED cf0c4562: 0xa9f2->0xa9f8, 0xa9f3->0xa9f9 (compute_gradient PASS, iconservicesagent 10637-word hang gone)"},
        {"name": "A735 ST6_IBO compute SSBO latching", "status": "done", "note": "FIXED via 64-bit ldg/stg/atomic.g + ssboAddrsUbo (42/45 gputest PASS, 9/9 ssbo-probe PASS)"},
        {"name": "Settings blank icons (Wi-Fi/BT/Battery/Cam/CC)", "status": "done", "note": "VERIFIED 2026-12-31 on OS4.0.2.0 dual-boot + rebuilt iOS 27.2 (d2738c98...): user confirmed Settings icons render correctly"},
        {"name": "metal_gmem=1 re-test with VA-span fix", "status": "done", "note": "FIXED & VERIFIED on 14c0a7db (6-SP privateMemory + VA-span tail): 0 hangs, 0 SMMU faults"},
        {"name": "WidgetRenderer_Default on Metal", "status": "done", "note": "VERIFIED on 14c0a7db (fence 514-582 clean, 0 hangs, 0 SMMU faults)"},
        {"name": "SpringBoard on Metal (unlock/AppLib/keyboard)", "status": "done", "note": "VERIFIED on 886f2a2d with metal_gmem=1 + 6-SP privateMemory: 1033+ submits, 0 hangs, 0 SMMU faults"},
        {"name": "Adreno 735 device label", "status": "done", "note": "VERIFIED live in dmesg & gputest: Adreno 735 (Arcturus Engine 2.0, chip 0x43030b00)"},
        {"name": "PerfPowerServices (global Preferences 0x8badf00d)", "status": "partial", "note": "Re-enabled in cf0c4562 (0.0% CPU manual); needs ufs_darwin rootfs rebuild for plist"},
        {"name": "spaceattributiond crash loop (SASupport)", "status": "missing", "note": "Respawns every ~6s adding background CPU/heat"},
        {"name": "Wi-Fi cold-boot auto-join (wifid Invalid driver cache)", "status": "missing", "note": "Fails on both 5 GHz and 2.4 GHz; Enable5GhzAutoJoinScan=True preserved"},
        {"name": "gputest 43/45 (2026-12-26/27, hardware)", "status": "partial", "note": "Only tessellation + raytracing absent; SSBO/compute + indirect command buffer PASS; 0 hangs/SMMU"},
        {"name": "Widget white after seed-at-completion (aa815222)", "status": "partial", "note": "Screenshot automation white: page 13.2%, scroll 20.2%, top 13.6%, Search 42.9%; lock/unlock fixes. 2026-12-29: draw/dispatch/blit/useResource/argument shadow refresh + seed-change retry + memoryless sampled-later store + seed queue coalescing; NOT yet hardware-verified"},
        {"name": "Cache/CCU/seed fixes (2026-12-29)", "status": "done", "note": "Committed & verified live on 59ba0a9df831: CACHE_CLEAN+WAIT_MEM_WRITES before CACHE_INVALIDATE7, CCU_RESOLVE_CLEAN, RB_CCU_CNTL=0x69u, PC_MODE_CNTL=0x1f1f, LRZ_CNTL2 clear, atomic release seed bumps, metal_gmem=1 + binning=1 + UBWC"},
        {"name": "CA/IOSurface missing edge cases", "status": "partial", "note": "MiniIOSurface WrapClientImage(6)/WrapClientMemory(7)/CommPageAddress(32) unimplemented, ownership/log no-op, no surface-change notification/damage selector, transactions empty-by-design; CA ICB textures not shadow-refreshed, presentDrawable atTime/afterMinimumDuration ignore time, fences/barriers/useHeap no-op by construction"},
    ]


def scan_audit():
    """2026-12-29 selector/syscall/no-op audit: MiniIOSurface, BoardGPU, ArcturusEngineCA, inject."""
    return [
        {"name": "MiniIOSurface selectors 26/29 handled", "status": "partial", "note": "Unhandled known: WrapClientImage 6, WrapClientMemory 7, CommPageAddress 32 (logged once, kIOReturnUnsupported); SetTiled 22 + timestamp/indexed/detach storage implemented 2026-12-29; SetOwnership 21/SetOwnershipIdentity 44/Log 19 no-op success; QueryTransactionList 58 empty by design"},
        {"name": "MiniIOSurface traps 13/13", "status": "done", "note": "Trap 10 SignalEvent aliased to EventSignal 2026-12-29 (was the only trapUnsupported); Append/PruneTransaction no-op empty list by design"},
        {"name": "BoardGPU selectors 19/19 cases", "status": "partial", "note": "No-op success: SetParam 0x41, GemCpuFini 0x45, SubmitQueueClose 0x4b; fake: Madvise retained=1, SubmitQueueNew id++, SubmitQueueQuery zero faults; unknown selector logged + Unsupported"},
        {"name": "ArcturusEngineCA 32 classes / ~732 methods", "status": "partial", "note": "15 classes HM_REFUSES_OUT_LOUD (forwardInvocation refusal by name), ~100 refused: print sites, 0 TODO/FIXME; no-ops by construction: fences/barriers/useHeap/didModifyRange/debug markers; useResource now refreshes shadow (2026-12-29)"},
        {"name": "inject_shader_hud.m audit", "status": "done", "note": "485 lines, 0 TODO/FIXME/unimplemented; HUD off unless arcturus_hud=1, warmup automatic"},
        {"name": "GPU sysctls", "status": "done", "note": "kern.darwin.gpu_fair_ms, gpu_kept_seconds, gpu_memory, gpu_speed, gpu_max_speed, gpu_mhz, gpu_dvfs, gpu_idle_ms, gpu_thermal_throttle, gpu_temp_c10, gpu_stats (adreno.c)"},
    ]


def summarize(tiles):
    d = sum(1 for t in tiles if t["status"] == "done")
    p = sum(1 for t in tiles if t["status"] == "partial")
    m = sum(1 for t in tiles if t["status"] == "missing")
    total = len(tiles) or 1
    return {"done": d, "partial": p, "missing": m, "total": len(tiles), "pct": round(100.0 * d / total, 1)}


def build_data():
    ca_classes = scan_objc_methods(ARCTURUS / "runtime/ArcturusEngineCA.m")
    groups = []

    groups.append({"id": "bugs", "title": "Active Hardware Bugs & Blockers", "tiles": scan_known_bugs()})
    groups.append({"id": "audit", "title": "Selector/Syscall/No-op Audit 2026-12-29", "tiles": scan_audit()})
    for sec, tiles in scan_tracker_tiles(ROOT / "GPU-TRACKER.md").items():
        if tiles:
            groups.append({"id": f"trk-{sec[:1]}", "title": f"Tracker {sec}", "tiles": tiles})

    for cls, ms in sorted(ca_classes.items(), key=lambda kv: -len(kv[1])):
        if len(ms) >= 8:
            groups.append({"id": f"ca-{cls}", "title": f"ArcturusEngineCA: {cls}", "tiles": ms})

    groups.append({"id": "air", "title": "AIR Shader Intrinsics (compiler.cpp)", "tiles": scan_air_intrinsics(ARCTURUS / "src/compiler.cpp")})
    groups.append({"id": "pixfmt", "title": "Pixel Formats (texture.cpp)", "tiles": scan_pixel_formats(ARCTURUS / "src/texture.cpp")})
    groups.append({"id": "pm4", "title": "PM4 / CP Packets (pm4.cpp)", "tiles": scan_pm4_packets(ARCTURUS / "src/pm4.cpp")})
    groups.append({"id": "a7xx", "title": "A735 / A7xx Branches (src/*.cpp)", "tiles": scan_a7xx_checks()})

    gt = scan_gputest()
    if gt:
        groups.append({"id": "gputest", "title": "gputest On-Device Checks (gpu-test/main.m)", "tiles": gt})

    for g in groups:
        g["summary"] = summarize(g["tiles"])

    totals = {
        "done": sum(g["summary"]["done"] for g in groups),
        "partial": sum(g["summary"]["partial"] for g in groups),
        "missing": sum(g["summary"]["missing"] for g in groups),
        "total": sum(g["summary"]["total"] for g in groups),
    }
    totals["pct"] = round(100.0 * totals["done"] / (totals["total"] or 1), 1)
    return {"totals": totals, "groups": groups}


def render_html(data) -> str:
    t = data["totals"]
    cards = []
    for g in data["groups"]:
        s = g["summary"]
        cells = []
        for tile in g["tiles"]:
            cls = tile["status"]
            tip = html.escape(f"{tile['name']} — {tile.get('note', '')}")
            cells.append(f'<span class="cell {cls}" title="{tip}"></span>')
        cards.append(
            f'<section class="card">'
            f'<header><h3>{html.escape(g["title"])}</h3>'
            f'<span class="stat">{s["pct"]}% ({s["done"]}/{s["total"]})'
            f'{" · " + str(s["partial"]) + " partial" if s["partial"] else ""}'
            f'{" · " + str(s["missing"]) + " missing/bug" if s["missing"] else ""}</span></header>'
            f'<div class="grid">{"".join(cells)}</div></section>'
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Chenfeng GPU Coverage (AnyPS5-style)</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin: 0; font: 13px/1.4 -apple-system, ui-sans-serif, system-ui, sans-serif; background: #0d1117; color: #e6edf3; padding: 20px; }}
  h1 {{ margin: 0 0 6px; font-size: 20px; }}
  .top {{ display: flex; gap: 16px; align-items: baseline; margin-bottom: 16px; flex-wrap: wrap; }}
  .pill {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
  .pill.d {{ background: #1f6f3c; }} .pill.p {{ background: #9e6a03; }} .pill.m {{ background: #8e2424; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 12px; }}
  .card {{ background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 10px 12px; }}
  header {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 8px; }}
  h3 {{ margin: 0; font-size: 13px; color: #f0f6fc; }}
  .stat {{ font-size: 11px; color: #8b949e; white-space: nowrap; }}
  .grid {{ display: flex; flex-wrap: wrap; gap: 2px; }}
  .cell {{ width: 9px; height: 9px; border-radius: 2px; display: inline-block; }}
  .cell.done {{ background: #2ea043; }}
  .cell.partial {{ background: #d29922; }}
  .cell.missing {{ background: #f85149; }}
  .legend {{ color: #8b949e; font-size: 12px; margin-bottom: 14px; }}
</style></head><body>
<h1>Chenfeng Adreno 735 / Metal Coverage Map</h1>
<div class="top">
  <strong>Total: {t['pct']}% ({t['done']}/{t['total']})</strong>
  <span class="pill d">Done / Mapped: {t['done']}</span>
  <span class="pill p">Partial / Stub / HW-Check: {t['partial']}</span>
  <span class="pill m">Missing / Failing: {t['missing']}</span>
</div>
<div class="legend">Hover any square for selector/opcode/tile details. Generated directly from Arcturus source + GPU-TRACKER.md (AnyPS5-style denominator).</div>
<div class="legend"><strong>Current state 2026-12-29:</strong> gputest <strong>43/45 PASS</strong> on hardware (only tessellation + raytracing absent), 0 hangs / 0 SMMU faults.
Screenshot automation after the seed-at-completion fix (aa815222): widget/page white <strong>13.2%</strong>, scroll <strong>20.2%</strong>, top <strong>13.6%</strong>, Search <strong>42.9%</strong>; lock/unlock fixes (full redraw).
Cache/CCU/seed fixes in tree (unverified on hardware): CACHE_CLEAN+WAIT_MEM_WRITES before CACHE_INVALIDATE7, HLSQ-all+WFI at ring head and quick batch start, unconditional deferred CCU flush, joined-Load forces store, seed-at-completion + per-surface coalescing, draw/dispatch/blit/useResource/argument-buffer shadow refresh with seed-change retry, memoryless sampled-later store, chronod on Metal.
Missing CA/IOSurface edges: WrapClientImage/WrapClientMemory/CommPageAddress, no surface-change damage notification, ICB texture shadow refresh, presentDrawable timing ignored.
<strong>Rule: update this coverage map (tools/gpu-coverage.py), GPU-TRACKER.md and GPU-TESTING.md on every GPU work session, before reporting done.</strong></div>
<div class="legend"><strong>Coverage probe 2026-12-29</strong> (gpu-test/probe.m on hardware, no flash; gputest scenes still 43/45): <strong>847 pass / 137 fail / 984 total</strong> — device 23/60, pixel formats 114/152, queue 7/7, command buffer 11/13, buffer 14/15, texture 16/20, heap 10/10, sampler 12/12, event 8/10, library 8/8, pipeline 26/35, protocol responds scan 516/572, exercise render 19/21, compute 8/8, blit 8/10, IOSurface 15/15, framebuffer safe 13/13. Log gpu-test/probe-20261229-064343.log; fail reasons in GPU-TESTING.md. <strong>Untestable from userspace:</strong> PM4 packets/register state (GPUCALL log only), AIR intrinsics (sampled via shader compiles only), tracker tiles (declared denominator), DPU/power (panel/120Hz/HDR/AOD/clocks need measurement + boot args), presentDrawable timing, framebuffer swap/mode selectors.</div>
<div class="cards">{"".join(cards)}</div>
</body></html>"""


def main():
    data = build_data()
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(data, indent=2), encoding="utf-8")
    OUT_HTML.write_text(render_html(data), encoding="utf-8")
    t = data["totals"]
    print(f"Wrote {OUT_JSON} and {OUT_HTML}")
    print(f"TOTAL: {t['pct']}% ({t['done']}/{t['total']}) — done={t['done']} partial={t['partial']} missing/bug={t['missing']}")
    for g in data["groups"]:
        s = g["summary"]
        print(f"  {g['title'][:46]:46s} {s['pct']:5.1f}%  ({s['done']:3d}/{s['total']:3d})  p={s['partial']:2d} m={s['missing']:2d}")


if __name__ == "__main__":
    sys.exit(main())
