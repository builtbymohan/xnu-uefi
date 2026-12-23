#!/bin/sh
# On Mac, phone in iOS: collect adb log + parse. Usage: ./collect-logs.sh [out.txt]
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
OUT="${1:-/tmp/gpu-log.txt}"
adb shell log > "$OUT" 2>/dev/null || { echo "adb log failed: phone in iOS? cable?"; exit 1; }
grep -E "GPUCALL|GPUTEST|adreno:|MiniIOMobileFramebuffer|SMMU|panic" "$OUT" | tail -100
python3 "$(dirname "$0")/parse_gpucall.py" "$OUT"
