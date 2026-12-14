#!/bin/sh
# Start HakiOS on the @TITLE@ from the phone's RAM (macOS and Linux). Nothing is flashed:
# "fastboot boot" is the only thing this does to it, and a reboot brings Android back. (The loader that then runs keeps
# its log in the phone's logdump partition, if there is one.)
#
#   ./start.sh          check the file and the phone, ask, start
#   ./start.sh -y       do not ask
#
# SERIAL=...   which phone, when more than one is connected
# FASTBOOT=... ADB=...   the tools, when they are not on PATH (or put platform-tools/ beside this file)
set -u

PRODUCTS="@PRODUCT@"
SHA256="@SHA256@"
HERE=$(cd "$(dirname "$0")" && pwd) || exit 1
IMAGE="$HERE/boot.img"
ASK=1
[ "${1:-}" = "-y" ] && ASK=

stop() { echo "start.sh: $*" >&2; exit 1; }
tool() {
	if [ -x "$HERE/platform-tools/$1" ]; then echo "$HERE/platform-tools/$1"; else command -v "$1"; fi
}

FASTBOOT=${FASTBOOT:-$(tool fastboot)}
ADB=${ADB:-$(tool adb)}
[ -n "$FASTBOOT" ] || stop "fastboot is not installed: Android's platform-tools (INSTALL.md, step 1)"

# 1. the file is the one that was packed
[ -f "$IMAGE" ] || stop "boot.img is not beside this script: unpack the whole zip"
if command -v sha256sum > /dev/null 2>&1; then
	found=$(sha256sum "$IMAGE")
elif command -v shasum > /dev/null 2>&1; then
	found=$(shasum -a 256 "$IMAGE")
else
	stop "neither sha256sum nor shasum is here to check boot.img with"
fi
[ "${found%% *}" = "$SHA256" ] || stop "boot.img is damaged or is not this package's: download the zip again"

# 2. the phone, in its bootloader
fb() { "$FASTBOOT" ${SERIAL:+-s "$SERIAL"} "$@" 2>&1; }
phones() { "$FASTBOOT" devices 2> /dev/null | grep -c . ; }
if [ "$(phones)" = 0 ]; then
	if [ -n "$ADB" ] && "$ADB" ${SERIAL:+-s "$SERIAL"} get-state > /dev/null 2>&1; then
		echo "Restarting the phone into its bootloader..."
		"$ADB" ${SERIAL:+-s "$SERIAL"} reboot bootloader || stop "adb could not restart the phone"
		waited=0
		while [ "$(phones)" = 0 ]; do
			[ $waited -ge "${WAIT_SECONDS:-120}" ] && stop "the phone did not show up in fastboot (try another cable or port)"
			sleep 2
			waited=$((waited + 2))
		done
	else
		stop "no phone in fastboot: switch it off, hold power and volume down, plug in the cable"
	fi
fi
[ -n "${SERIAL:-}" ] || [ "$(phones)" = 1 ] || stop "more than one phone is connected: SERIAL=... ./start.sh"

# 3. the right phone, unlocked
getvar() { fb getvar "$1" | sed -n "s/^(bootloader) $1: *//p; s/^$1: *//p" | head -1 | tr -d '\r '; }
product=$(getvar product)
match=
for name in $(echo "$PRODUCTS" | tr ',' ' '); do
	[ "$product" = "$name" ] && match=1
done
[ -n "$match" ] || stop "this phone says it is \"$product\"; this package is for \"$PRODUCTS\". Nothing was started."
case $(getvar unlocked) in
no | false | 0) stop "the bootloader is locked: \"fastboot boot\" needs it unlocked (INSTALL.md, step 2)" ;;
esac
limit=$(getvar max-download-size)
if [ -n "$limit" ]; then
	size=$(wc -c < "$IMAGE" | tr -d ' ')
	limit=$(printf '%d' "$limit" 2> /dev/null) || limit=0
	if [ "$limit" -gt 0 ] && [ "$size" -gt "$limit" ]; then
		stop "boot.img ($size bytes) is larger than this bootloader takes ($limit)"
	fi
fi

# 4. start it
if [ -n "$ASK" ]; then
	printf 'Start HakiOS on this %s from RAM now? [y/N] ' "$product"
	read -r answer || answer=
	case $answer in
	y | Y | yes) ;;
	*) echo "Nothing was started."; exit 0 ;;
	esac
fi
said=$(fb boot "$IMAGE") || { echo "$said" >&2; stop "fastboot boot failed"; }
case $said in
*FAILED*) echo "$said" >&2; stop "fastboot boot failed" ;;
esac
echo "Sent. The phone runs from RAM. To go back to Android: hold power for 15 seconds."
