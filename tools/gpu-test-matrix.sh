#!/usr/bin/env bash
# One-shot GPU verification matrix for chenfeng (Adreno 735)
# Runs gputest over Wi-Fi SSH, reads DVFS sysctls, and summarizes adb dmesg FPS/thermals/faults.
set -euo pipefail

PHONE_IP="${1:-10.100.192.162}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY="$ROOT/workspace-files/darwin_kernel/ssh/id_phone"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=no -o ConnectTimeout=6 "root@$PHONE_IP")

echo "=== GPU sysctls ($PHONE_IP) ==="
"${SSH[@]}" "sysctl kern.darwin.gpu_dvfs kern.darwin.gpu_idle_ms kern.darwin.gpu_max_speed kern.darwin.gpu_thermal_throttle kern.darwin.gpu_temp_c10 kern.darwin.gpu_speed kern.darwin.gpu_mhz kern.darwin.gpu_stats"

echo "=== gputest ==="
"${SSH[@]}" "cat > /private/var/tmp/gputest" < "$ROOT/gpu-test/gputest"
OUT="$("${SSH[@]}" "/private/var/darwin/bin/chmod 0755 /private/var/tmp/gputest && /private/var/tmp/gputest && /private/var/darwin/bin/rm /private/var/tmp/gputest")"
PASS=$(printf '%s\n' "$OUT" | grep -c '"ok":true' || true)
FAIL=$(printf '%s\n' "$OUT" | grep -c '"ok":false' || true)
echo "gputest: PASS=$PASS FAIL=$FAIL"
printf '%s\n' "$OUT" | grep '"ok":false' || true
printf '%s\n' "$OUT" | grep 'GPUTEST_DONE'

echo "=== dmesg summary ==="
LOG="$(adb shell dmesg 2>/dev/null || true)"
OK_CALLS=$(printf '%s\n' "$LOG" | grep -c 'GPUCALL.*"ok":true' || true)
BAD_CALLS=$(printf '%s\n' "$LOG" | grep -c 'GPUCALL.*"ok":false' || true)
FAULTS=$(printf '%s\n' "$LOG" | grep -cE 'GPUFAULT|SMMU.*fault|THE 3D CORE IS RECOVERED' || true)
echo "GPUCALL ok=$OK_CALLS fail=$BAD_CALLS faults/recoveries=$FAULTS"
printf '%s\n' "$LOG" | grep -E 'fps:|thermal:|adreno: gpu_speed' | tail -n 12 || true
