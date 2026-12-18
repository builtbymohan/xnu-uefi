#!/usr/bin/env bash
# Makes the work directory for tools/ios/build.sh, once: hakios-xnu-kernel at the commit these scripts know, with
# darwin-mac.patch; the iPhoneOS 16.5 SDK's headers (theos/sdks); procursus' ldid; and on a Mac, LZFSE as a library and a
# case-sensitive volume for the IPSW (the system volume has names that differ in case only). Each step is skipped when
# its result is there. Needs git and curl; on a Mac the Command Line Tools (xcode-select --install), no Xcode.
#
#   tools/ios/prepare.sh              what is missing is fetched (some 400 MB), nothing of Apple's but the SDK's headers
#   tools/ios/prepare.sh --check      what is there and what is not, nothing fetched
#
# The tools of TOOLS (env.sh) are not fetched here unless micromamba is on the PATH; with Homebrew instead:
#   brew install bash gawk gnu-sed coreutils sevenzip bison flex python@3.12 && python3.12 -m pip install cryptography
# (bison 3 and flex for Mesa's shader compiler, build.sh metal: macOS's own bison 2.3 is too old for it)
# and TOOLS=a directory where those come first.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
check=0
[ "${1:-}" = --check ] && check=1
say() { echo "prepare: $*"; }
todo() { say "missing: $*"; [ $check = 1 ] || return 1; }
mkdir -p "$DK/bin"

if [ ! -f "$KERNEL_TREE/Makefile" ]; then
	todo "$KERNEL_TREE (hakios-xnu-kernel)" || {
		git clone -q -b common "$UPSTREAM_URL" "$KERNEL_TREE"
		git -C "$KERNEL_TREE" -c advice.detachedHead=false checkout -q -b opencore "$UPSTREAM_COMMIT"
		# its own names are darwin's here (darwin-names.py says which stay), and the patch is written in them
		python3 "$OC_REPO/tools/ios/darwin-names.py" "$KERNEL_TREE"
		git -C "$KERNEL_TREE" add -A
		git -C "$KERNEL_TREE" -c user.name=opencore -c user.email=opencore@localhost commit -q -m "The kernel's names: darwin for hakios"
		git -C "$KERNEL_TREE" -c user.name=opencore -c user.email=opencore@localhost am -q "$OC_REPO/tools/ios/darwin-mac.patch"
		say "hakios-xnu-kernel at $UPSTREAM_COMMIT, in darwin's names, with darwin-mac.patch"
	}
else
	say "ok: $KERNEL_TREE ($(git -C "$KERNEL_TREE" log -1 --format=%h))"
fi
if [ ! -d "$DARWIN_SDK/usr/include" ]; then
	todo "$DARWIN_SDK" || {
		git clone -q --depth 1 --filter=blob:none --sparse https://github.com/theos/sdks "$DK/sdks"
		git -C "$DK/sdks" sparse-checkout set iPhoneOS16.5.sdk
	}
else
	say "ok: the iPhoneOS 16.5 SDK"
fi
if [ ! -x "$LDID" ]; then
	todo "ldid" || {
		case "$(uname -s)-$(uname -m)" in
		Darwin-arm64) f=ldid_macosx_arm64 ;; Darwin-x86_64) f=ldid_macosx_x86_64 ;;
		Linux-aarch64) f=ldid_linux_aarch64 ;; *) f=ldid_linux_x86_64 ;;
		esac
		curl -sSL --fail -o "$LDID" "https://github.com/ProcursusTeam/ldid/releases/download/v2.1.5-procursus8/$f"
		chmod +x "$LDID"
	}
else
	say "ok: ldid"
fi
if [ ! -x "$TOOLS/bash" ] || [ ! -x "$TOOLS/7z" ] || [ ! -x "$TOOLS/gawk" ]; then
	if command -v micromamba > /dev/null && [ $check = 0 ]; then
		MAMBA_ROOT_PREFIX=$DK/mamba micromamba create -y -q -p "$DK/env" -c conda-forge python=3.12 cryptography gawk \
			sed grep findutils coreutils bash 7zip xz openssl bison flex
	else
		say "missing: GNU bash 5, gawk and 7-Zip in $TOOLS (the head of this script says how)"
	fi
else
	say "ok: the tools in $TOOLS"
fi
if [ "$(uname -s)" = Darwin ]; then
	if [ ! -f "$LZFSE_LIB" ]; then
		todo "$LZFSE_LIB" || {
			printf '%s\n' '#include <compression.h>' \
				'size_t lzfse_decode_buffer(unsigned char *d, size_t n, const unsigned char *s, size_t m, void *w)' \
				'{ return compression_decode_buffer(d, n, s, m, w, COMPRESSION_LZFSE); }' > "$DK/lzfse_shim.c"
			cc -O2 -dynamiclib -o "$LZFSE_LIB" "$DK/lzfse_shim.c" -lcompression
		}
	fi
	if ! mount | grep -q " on $IOS "; then
		[ -d "$DK/ios27.sparsebundle" ] || todo "the case-sensitive volume $DK/ios27.sparsebundle" ||
			hdiutil create -size 120g -type SPARSEBUNDLE -fs "Case-sensitive APFS" -volname ios27 "$DK/ios27.sparsebundle" > /dev/null
		if [ -d "$DK/ios27.sparsebundle" ] && [ $check = 0 ]; then
			mkdir -p "$IOS"
			hdiutil attach "$DK/ios27.sparsebundle" -mountpoint "$IOS" -nobrowse -owners on > /dev/null
		fi
	fi
	mount | grep -q " on $IOS " && say "ok: $IOS, case-sensitive"
fi
say "done"
