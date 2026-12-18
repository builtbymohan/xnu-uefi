#!/usr/bin/env bash
# The kernel and Darwin 27's images for the phones of this repository, from your own IPSW (tools/ios/prepare.sh first).
# Nothing of Apple's is put anywhere but IOS (env.sh): not in the repository, not in a kit or a ZIP.
#
#   tools/ios/build.sh firmware [BOARD] the phone's own firmware (touch, GPU, Wi-Fi, Bluetooth, DSP), read from its
#                                      partitions through Darwin OpenCore's UEFI (opencore firmware): it stays here
#   tools/ios/build.sh kernel          the kernel, with a row for every phone package of arch/arm64/boot/dts, and the
#                                      FocalTech touch firmware where firmware found one (FOCALTECH_FW=FILE: that one)
#   tools/ios/build.sh unpack IPSW     the IPSW decrypted and unpacked into IOS (iPhone12,1_27.2_24B119_Restore.ipsw)
#   tools/ios/build.sh cache           the shared cache's PAC instructions rewritten for ARMv8.2 cores, its FIPS HMAC put right
#   tools/ios/build.sh libs            the libraries the kernel inserts into Darwin's processes, arm64e
#   tools/ios/build.sh metal           the Metal driver (Arcturus Engine) CoreAnimation draws with on the GPU; fetches
#                                      Mesa's release archive once (archive.mesa3d.org, its hash checked)
#   tools/ios/build.sh small [BOARD]   the small image (/hakios) and the launchd jobs, with BOARD's firmware (fw/)
#   tools/ios/build.sh system          the system image for RAM (under 4 GiB: the big user apps left out)
#   tools/ios/build.sh identity        which iPhone Darwin is told it is (identity.bin, from the IPSW's device tree)
#   tools/ios/build.sh all IPSW        every step above, in order
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
BASH5=$TOOLS/bash
say() { echo "build: $*"; }
die() { echo "build: $*" >&2; exit 1; }
[ -f "$HAKIOS/Makefile" ] || die "no $HAKIOS: tools/ios/prepare.sh"
# a few scripts of hakios-xnu-kernel's say sed -i '' on a Mac, which GNU sed (TOOLS) takes for a file name
mkdir -p "$DK/bsd"
[ "$(uname -s)" != Darwin ] || ln -sf /usr/bin/sed "$DK/bsd/sed"

# every package of this repository's, but those hakios-xnu-kernel has of its own (the emulator, the template)
devices() {
	rm -rf "$HAKIOS_DEVICES"
	mkdir -p "$HAKIOS_DEVICES"
	local d name
	for d in "$OC_REPO"/arch/arm64/boot/dts/*/; do
		name=$(basename "$d")
		[ -f "$d/board.dts" ] && [ ! -e "$HAKIOS/arch/arm64/boot/dts/$name" ] || continue
		cp -R "$d" "$HAKIOS_DEVICES/$name"
	done
	(cd "$HAKIOS" && "$PYTHON3" tools/boards.py check) | tail -1
}

# the FocalTech touch firmware the kernel sends a panel that keeps none (board/goodix.c): FOCALTECH_FW, else the only one
# firmware found, of any board (one kernel carries one)
focaltech() {
	local found
	if [ -n "${FOCALTECH_FW:-}" ]; then
		found=$FOCALTECH_FW
	else
		found=$(ls "$HAKIOS"/firmware/*/touch/focaltech*.bin 2> /dev/null || true)
		if [ "$(printf '%s' "$found" | grep -c .)" -gt 1 ]; then
			say "more than one FocalTech firmware (FOCALTECH_FW=FILE says which): $(echo $found)"
			found=
		fi
	fi
	local tree header
	tree=$(source "$HAKIOS/kernel/env.sh" > /dev/null 2>&1; echo "$XNU_SRC")
	header=$tree/bsd/dev/board/focaltech_fw.h
	if [ -n "$found" ] && [ -d "$tree/bsd/dev/board" ]; then
		"$PYTHON3" "$HAKIOS/tools/mk-focaltech-fw.py" "$found" "$header.new"
		if ! cmp -s "$header.new" "$header"; then mv "$header.new" "$header"; else rm -f "$header.new"; fi
		say "the FocalTech touch firmware in the kernel: $(basename "$found")"
	fi
}

step() {
	case $1 in
	firmware)
		local board=${2:-}
		if [ -z "$board" ]; then
			board=$(fastboot getvar board 2>&1 | sed -n 's/^board: *//p')
		fi
		[ -n "$board" ] || board=$(adb shell log 2>/dev/null | sed -n 's/^board: \([a-z][a-z0-9_-]*\) .*/\1/p' | tail -1)
		"$OC_REPO/boot/opencore/opencore" firmware ${board:+--board "$board"} -o "$HAKIOS/firmware/${board:-phone}"
		;;
	kernel)
		devices
		focaltech
		# (the build's own status, not grep's: a failed build leaves the last kernel in place, which is no kernel of this)
		{ (cd "$HAKIOS" && "$BASH5" kernel/build.sh); echo "kernel/build.sh: $?" > "$DK/kernel-status"; } |
			grep -E '^build.sh|error:|Error' || true
		grep -q ': 0$' "$DK/kernel-status" || die "the kernel did not build (above: its errors)"
		[ -s "$KERNEL" ] || die "no kernel"
		say "the kernel: $KERNEL, for $(ls "$HAKIOS_DEVICES" | tr '\n' ' ')" ;;
	unpack)
		[ -f "${2:-}" ] || die "unpack IPSW: no IPSW given"
		(cd "$HAKIOS" && "$BASH5" darwin/tools/unpack.sh "$2" "$IOS") ;;
	cache)
		(cd "$HAKIOS" && cc -O2 -I"$TOOLS/../include" -o arch/arm64/tools/pacstrip arch/arm64/tools/pacstrip.c \
			-L"$TOOLS/../lib" -lcrypto -Wl,-rpath,"$TOOLS/../lib")
		mkdir -p "$IOS/dyld-strip"
		(cd "$HAKIOS" && arch/arm64/tools/pacstrip cache "$IOS/dyld-strip" "$IOS"/dyld/dyld_shared_cache_arm64e \
			"$IOS"/dyld/dyld_shared_cache_arm64e.[0-9]*) | tail -3
		# (27.2's two values, from its first boot's log: "In variable" and "MAC generated")
		[ "$(build_of_ipsw)" = "$IPSW_BUILD" ] || die "the FIPS values here are $IPSW_BUILD's, the IPSW is $(build_of_ipsw)'s"
		(cd "$HAKIOS" && "$PYTHON3" darwin/tools/fips26.py "$IOS/dyld-strip" \
			AE2C707EB9149A03BA76C9B332CA5C2FBF758191271C221E28EACA40D8065C18 \
			F0BBB5196E13FC74FEF80014965B915B0882AD557535BCAA07E34BA4959771D1) ;;
	libs)
		(cd "$HAKIOS" && PATH=$DK/bsd:$PATH "$BASH5" darwin/userland/inj26.sh) | tail -2 ;;
	metal)
		# the Metal driver (Arcturus Engine): Mesa's shader compiler, fetched once from archive.mesa3d.org and checked
		# against its hash, and the plug-in CoreAnimation draws with on the GPU; "small" puts it into the small image
		(cd "$HAKIOS" && PATH=$DK/bsd:$PATH "$BASH5" darwin/userland/arcturus.sh) | tail -3 ;;
	small)
		(cd "$HAKIOS" && PATH=$DK/bsd:$PATH BOARD=${2:-} "$BASH5" darwin/userland/root26-darwin.sh) | tail -4 ;;
	system)
		rm -f "$IOS/system27-ram.apfs"
		# (METAL=1: the shader libraries of MetalPerformanceShaders and RenderBox, without which SpringBoard stops as
		# soon as the Metal driver gives it a GPU; 56 MB before compression)
		(cd "$HAKIOS" && METAL=1 RAM_APPS=0 LAUNCHDAEMONS=$IOS/jobs26 WORK=$IOS/image-tree-ram \
			"$PYTHON3" darwin/tools/mkimage26.py --prune "$IOS/system27-ram.apfs") | tail -3 ;;
	identity)
		(cd "$HAKIOS" && "$PYTHON3" arch/arm64/boot/mkidentity.py --blob "$IOS/identity.bin" "$IOS/DeviceTree.bin") ;;
	*) sed -n '2,16p' "$0"; exit 1 ;;
	esac
}
build_of_ipsw() {
	"$PYTHON3" -c "import plistlib, sys; print(plistlib.load(open(sys.argv[1], 'rb'))['ProductBuildVersion'])" "$IOS/BuildManifest.plist"
}

case "${1:-}" in
all)
	for s in firmware kernel "unpack ${2:?all IPSW}" cache libs metal "small ${BOARD:-}" system identity; do
		say "### $s"
		# shellcheck disable=SC2086  # (unpack IPSW: two words)
		step $s
	done ;;
*) step "$@" ;;
esac
