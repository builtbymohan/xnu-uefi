#!/bin/sh
# Snapshot the loader/kernel live log while the phone runs Darwin, once every N seconds.
# Usage: cap-loader-log.sh OUTDIR [SECS] [DURATION_S]
set -u
OUT=${1:?outdir}
INT=${2:-5}
DUR=${3:-900}
mkdir -p "$OUT"
n=0
end=$(( $(date +%s) + DUR ))
while [ "$(date +%s)" -lt "$end" ]; do
	adb wait-for-device >/dev/null 2>&1 || { sleep 2; continue; }
	dev=$(adb shell getprop ro.product.device 2>/dev/null | tr -d '\r')
	if [ "$dev" = "chenfeng" ]; then
		echo "$(date +%T) android" >> "$OUT/state.txt"
		sleep 3
		continue
	fi
	n=$((n + 1))
	adb shell log > "$OUT/live.$n" 2>/dev/null
	echo "$(date +%T) snapshot $n $(wc -c < "$OUT/live.$n") bytes" >> "$OUT/state.txt"
	sleep "$INT"
done
echo "$(date +%T) done $n snapshots" >> "$OUT/state.txt"
