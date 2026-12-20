#!/usr/bin/env bash
# Darwin 27 on a phone from RAM, through the UEFI already on it: by adb where it answers adb (adb push FILE /ram/, then its
# start), else by the loader's fastboot (one started with fastboot boot; ADB=0 for that way where both are there): the system
# image, then the kernel with the small image, the identity and the boot arguments. Nothing is
# written to the phone's storage, and a restart brings back what was there. Which phone it is the loader says
# (getvar board), and the kernel has to know it (build.sh kernel builds one with every package of this repository).
#
#   tools/ios/run.sh check         the phone and what has been built; changes nothing
#   tools/ios/run.sh system        the system image into the phone's RAM (some minutes over USB 2; in pieces under 4 GiB)
#   tools/ios/run.sh run [SECS]    the kernel started; its log fetched as it runs, until it comes back (default 600 s)
#                                  (ARGS with root_apfs=DEV: no system push -- the payload carries flashboot.apfs as
#                                   its resident image, md0, the small image md1, and ufs=2 is added if absent, so
#                                   the system is read from the phone's flash: the persistent boot, tested from RAM)
#   tools/ios/run.sh log           the loader's log, and the kernel's so far
#   tools/ios/run.sh screen [PNG]  a picture of the phone's screen
#   tools/ios/run.sh stop          the kernel asked to come back to the loader
#
# The boot arguments: the board's own (boot { } of its board.dts) with PROFILE's over them (default phone_first: one core,
# drawn in software, nothing of the phone's but the screen; PROFILE= none for the board's alone), and ARGS="name=value ..."
# over those. LOGS: where the logs go ($DK/logs).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
LOGS=${LOGS:-$DK/logs}
SYSTEM=${SYSTEM:-$IOS/system27-ram.apfs}
SMALL=${SMALL:-$IOS/root26-darwin.apfs}
FLASHBOOT=${FLASHBOOT:-$IOS/flashboot.apfs}
IDENTITY=${IDENTITY:-$IOS/identity.bin}
PROFILE=${PROFILE-phone_first}
mkdir -p "$LOGS"
say() { echo "run: $*"; }
die() { echo "run: $*" >&2; exit 1; }
fb() { timeout "${T:-15}" fastboot "$@" 2>&1; }
# the phone's UEFI on adb (its serial), when it is there and ADB is not 0
on_adb() { [ "${ADB:-1}" != 0 ] && adb devices | sed -n 's/^\(UEFI[^[:space:]]*\)[[:space:]]*device$/\1/p' | head -1; }
SERIAL=$(on_adb || true)
ua() { adb -s "$SERIAL" "$@"; }
var() { fb getvar "$1" | sed -n "s/^$1: *//p" || true; }   # (a fastboot that timed out is no value, not the end of the script)

# the payload's "firmware" entry: patterns of the files the board's package names (OcFirmwareLib.wants)
fwlist() {
	"$PYTHON3" - "$BOARD" "$1" "$OC_REPO/boot/opencore" "$OC_REPO/tools" <<'PY' || : > "$1"
import sys
sys.path[:0] = [sys.argv[3], sys.argv[4]]
from Library import OcFirmwareLib as F
import boards
board = boards.usable(sys.argv[1], 'run.sh')[1].get(sys.argv[1], {})
open(sys.argv[2], 'w').write(''.join(p + '\n' for p in F.patterns(F.wants(board, None))))
PY
}

# the loader's fastboot, switched to from its adb if need be
loader() {
	[ "$(var product)" = xnuloader ] && return 0
	if adb devices | grep -q '^UEFI'; then
		say "the UEFI answers adb: its port becomes fastboot's"
		adb shell fastboot > /dev/null 2>&1 || true
		for _ in $(seq 15); do
			sleep 2
			[ "$(var product)" = xnuloader ] && return 0
		done
	fi
	die "the phone's UEFI is not on USB (adb devices, fastboot devices): start it, cable in"
}

# the board the loader took the phone for (its log says "platform NAME"); the kernel has to have its row
board() {
	if [ -n "${BOARD:-}" ]; then
		:       # (named: BOARD=NAME)
	elif [ -n "$SERIAL" ]; then
		# (the loader's line, or after a run the kernel's: "board: NAME (...)"; whole lines only: iOS's own wifid says
		# "for platform phone")
		BOARD=$(ua shell log | sed -n -e 's/^platform \([a-z][a-z0-9_-]*\) *$/\1/p' -e 's/^board: \([a-z][a-z0-9_-]*\) .*/\1/p' |
			tail -1)
	else
		BOARD=$(var board)
	fi
	[ -n "$BOARD" ] || die "the loader names no board for this phone"
	"$PYTHON3" -c 'import sys; sys.exit(b"\0" + sys.argv[2].encode() + b"\0" not in open(sys.argv[1], "rb").read())' \
		"$KERNEL" "$BOARD" || die "the kernel does not know $BOARD: tools/ios/build.sh kernel, with its package in arch/arm64/boot/dts"
}

args() {
	local own profile=
	own=$(cd "$OC_REPO" && "$PYTHON3" - "$BOARD" <<'PY'
import sys
sys.path.insert(0, 'tools')
import boards
found = boards.usable(sys.argv[1], 'run.sh')[1]
boot = found.get(sys.argv[1], {}).get('boot', {})
print(' '.join(boot.get('bootargs', [])), f"cpus={boot['cpus']}" if boot.get('cpus') else '')
PY
) || die "$BOARD: no package of it here (arch/arm64/boot/dts)"
	# (PICKER=SECONDS: the loader's menu before Darwin, keys from the package: spmi { } + buttons { };
	#  Misc > Boot > ShowPicker alone does nothing here -- that config feeds the dual image, and even there
	#  LOADER_PICKER gates it; a RAM payload's arguments are these, so the picker is asked for here)
	if [ -n "${PICKER:-}" ]; then
		local pick
		pick=$(cd "$OC_REPO" && "$PYTHON3" - "$BOARD" "$PICKER" <<'PYEOF'
import sys
sys.path.insert(0, 'tools')
import boards
socs, found = boards.usable(sys.argv[1], 'run.sh')
board = found[sys.argv[1]]
spmi, keys = socs[sys.argv[1]]['spmi'], board['buttons']
values = (spmi['core'], spmi['cnfg'], spmi['observer'], spmi.get('ee', 0), keys['pon'], keys['volume_up'])
print(f"picker={sys.argv[2]} pickerkeys=" + ','.join(f'0x{v:x}' for v in values))
PYEOF
) || die "$BOARD: no spmi/buttons for the picker"
		own="$own $pick"
	fi
	[ -z "$PROFILE" ] || profile=$(cd "$KERNEL_TREE" && "$PYTHON3" tools/defconfig.py "$PROFILE")
	# (one of each name, the last given: the profile's over the board's, ARGS and what run.sh adds over both)
	# (and Bluetooth off, though its firmware is in the small image: bt=2 has not been tried on a phone this way. ARGS=bt=2)
	"$PYTHON3" - "$own $profile bt=0 ${ARGS:-} $*" <<'PY'
import sys
out = {}
for a in sys.argv[1].split():
    out[a.split('=', 1)[0]] = a
print(' '.join(out.values()))
PY
}

fetch_log() { # FILE
	T=15 fb oem log | grep -q OKAY && T=60 fb get_staged "$1.raw" > /dev/null && tr -d '\0' < "$1.raw" > "$1" && rm -f "$1.raw"
}

size_of() { wc -c < "$1" | tr -d ' '; }

case "${1:-check}" in
check)
	for f in "$KERNEL" "$SYSTEM" "$SMALL" "$IDENTITY"; do
		if [ -s "$f" ]; then say "ok       $(basename "$f"): $(($(size_of "$f") / 1048576)) MB"; else say "missing  $f"; fi
	done
	if adb devices | grep -q '^UEFI'; then
		say "the phone, in the UEFI: $(adb shell info | sed -n 2,3p | tr -s ' ' | tr '\n' ';')"
	elif [ "$(var product)" = xnuloader ]; then
		board
		say "the phone, in the loader: $BOARD; boot arguments: $(args)"
	else
		say "no UEFI of ours on USB"
	fi ;;
system)
	board
	if [ -n "$SERIAL" ]; then
		[ -s "$SYSTEM" ] || die "no $SYSTEM: tools/ios/build.sh system"
		t0=$(date +%s)
		ua push "$SYSTEM" /ram/ || die "the push failed: adb shell images says what the phone has"
		ua shell images
		say "$(($(size_of "$SYSTEM") / 1048576)) MB in $(($(date +%s) - t0)) s"
		exit 0
	fi
	loader
	[ -s "$SYSTEM" ] || die "no $SYSTEM: tools/ios/build.sh system"
	size=$(size_of "$SYSTEM")
	piece=$((4000 << 20))
	t0=$(date +%s)
	fb oem ramdisk | grep -q OKAY || die "the loader refused the RAM disk (no memory window?)"
	at=0
	while [ "$at" -lt "$size" ]; do
		# (fastboot says a download's size in 32 bits: what is past 4 GiB - 1 goes after it, "oem ramdisk append")
		if [ "$at" -gt 0 ]; then fb oem ramdisk append | grep -q OKAY || die "the loader refused to append"; fi
		if [ "$size" -le $((at + piece)) ] && [ "$at" = 0 ]; then
			part=$SYSTEM
		else
			part=$DK/system.part
			dd if="$SYSTEM" of="$part" bs=1048576 skip=$((at >> 20)) count=$((piece >> 20)) 2> /dev/null
		fi
		T=1800 fb stage "$part" | grep -q OKAY || die "the upload failed at $((at >> 20)) MB"
		at=$((at + piece))
	done
	rm -f "$DK/system.part"
	say "$((size / 1048576)) MB in $(($(date +%s) - t0)) s" ;;
run)
	[ -n "$SERIAL" ] || loader
	board
	secs=${2:-600}
	a=$(args "loader_return_after=$secs" "epoch=$(date +%s)")
	# root_apfs=DEV: the system is on the phone's flash, not pushed. The payload then carries flashboot.apfs as its
	# resident image (md0, stage0; the small image is md1, init switches root to /dev/DEV), as the flashed EFI does,
	# and the kernel reads the flash through the loader, which only serves that with ufs=2 (run.c block_start).
	resident=
	case " $a " in
	*" root_apfs="*)
		[ -s "$FLASHBOOT" ] || die "no $FLASHBOOT: tools/ios/build.sh small $BOARD"
		resident="resident=$FLASHBOOT"
		case " $a " in *" ufs="*) ;; *) a="$a ufs=2" ;; esac
		say "root on the flash: resident $(basename "$FLASHBOOT"), no system push" ;;
	esac
	say "$BOARD: $a"
	# which of the phone's firmware the loader reads for the kernel, from the phone's partitions (fwread.c): the board
	# package's own names; the loader adds what the phone's device tree says it has
	fwlist "$DK/run-firmware.txt"
	# shellcheck disable=SC2086  # (resident=FILE or nothing)
	"$PYTHON3" "$KERNEL_TREE/arch/arm64/boot/mkpayload.py" -o "$DK/run-payload.bin" kernel="$KERNEL" ramdisk="$SMALL" \
		$resident identity="$IDENTITY" firmware="$DK/run-firmware.txt" --cmdline "$a" > /dev/null
	stamp=$(date +%H%M%S)
	if [ -n "$SERIAL" ]; then
		[ -n "$resident" ] || ! ua shell images | grep -q '^system *none' ||
			die "no system in the phone's RAM: run.sh system first"
		ua push "$DK/run-payload.bin" /ram/ > /dev/null || die "the push failed"
		ua shell start
		# (the loader stays on a core of its own and answers adb while the system runs: its log, as it grows)
		deadline=$(($(date +%s) + secs + 100))
		while [ "$(date +%s)" -lt "$deadline" ]; do
			sleep 10
			if ua shell log > "$LOGS/$stamp-run.log.new" 2> /dev/null && [ -s "$LOGS/$stamp-run.log.new" ] &&
				[ -z "$(tail -c 1 "$LOGS/$stamp-run.log.new")" ]; then	# (cut off in a line: the cable was pulled)
				mv "$LOGS/$stamp-run.log.new" "$LOGS/$stamp-run.log"
				tail -2 "$LOGS/$stamp-run.log" | sed 's/^/  | /'
			else
				say "no answer: busy, or the phone reset"
			fi
		done
		say "the log: $LOGS/$stamp-run.log"
		exit 0
	fi
	T=120 fb stage "$DK/run-payload.bin" | grep -q OKAY || die "the upload failed"
	fb oem run > /dev/null
	deadline=$(($(date +%s) + secs + 100))
	result=
	while [ "$(date +%s)" -lt "$deadline" ]; do
		sleep 10
		result=$(var result)
		fetch_log "$LOGS/$stamp-run.log.live" 2> /dev/null && tail -2 "$LOGS/$stamp-run.log.live" | sed 's/^/  | /'
		case "$result" in running*) ;; "") say "no answer: busy, or the phone reset" ;; *) break ;; esac
	done
	say "result: ${result:-none}"
	if fetch_log "$LOGS/$stamp-run.log"; then say "the log: $LOGS/$stamp-run.log"; fi ;;
log)
	if [ -n "$SERIAL" ]; then ua shell log; exit 0; fi
	loader
	fetch_log "$LOGS/loader.log" && cat "$LOGS/loader.log" ;;
screen)
	# (the UEFI's adb has no picture of the screen: that is the loader's fastboot's, ADB=0)
	[ -z "$SERIAL" ] || die "a picture is the loader's fastboot's: ADB=0 run.sh screen, which leaves adb for fastboot"
	loader
	out=${2:-$LOGS/screen.png}
	fb oem screenshot | grep -q OKAY && T=60 fb get_staged "$LOGS/screen.raw" > /dev/null
	# shellcheck disable=SC2046  # (width, height, stride)
	"$PYTHON3" - "$LOGS/screen.raw" "$out" $(var screen) <<'PY'
import struct, sys, zlib
raw, out, w, h, stride = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:6])
data, rows = open(raw, 'rb').read(), bytearray()
for y in range(h):
    line = data[y * stride:y * stride + w * 4]
    rgb = bytearray(w * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]      # the panel's BGRX
    rows += b'\0' + rgb
chunk = lambda k, b: struct.pack('>I', len(b)) + k + b + struct.pack('>I', zlib.crc32(k + b))
open(out, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
                      chunk(b'IDAT', zlib.compress(bytes(rows), 6)) + chunk(b'IEND', b''))
PY
	rm -f "$LOGS/screen.raw"
	say "$out" ;;
stop)
	if [ -n "$SERIAL" ]; then ua shell stop; else fb oem stop; fi ;;
*)
	sed -n '2,19p' "$0" ;;
esac
