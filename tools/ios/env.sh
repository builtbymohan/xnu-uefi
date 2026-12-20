# shellcheck shell=bash
# What tools/ios/*.sh share: where things are. Sourced, not run. Each can be set before.
#
#   DK         the work directory, outside the repository: the kernel's repository and tree, the SDK, the IPSW and
#              what is made of it (default ~/darwin_kernel). Apple's files stay there and nowhere else.
#   KERNEL_TREE     the checkout of hackios-xnu-kernel the kernel and the images are built from ($DK/kernel)
#   IOS        the unpacked IPSW and the images ($DK/ios27: on a Mac a case-sensitive volume, prepare.sh makes it)
#   TOOLS      a directory of GNU bash 5, gawk, GNU sed, coreutils, 7-Zip and Python 3.12 with cryptography
#              ($DK/env/bin: prepare.sh makes it with micromamba from conda-forge, or name your own)
OC_REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
export OC_REPO
# chenfeng workspace: workspace-files/ in this checkout when it exists (tools/chenfeng-workspace.sh
# makes it), else the legacy home folders, so an existing Mac keeps working unchanged.
# CHENFENG_WS overrides both. Nothing under workspace-files/ is pushed (gitignored).
if [ -z "${CHENFENG_WS:-}" ] && [ -d "$OC_REPO/workspace-files" ]; then
	CHENFENG_WS=$OC_REPO/workspace-files
fi
export CHENFENG_WS=${CHENFENG_WS:-$HOME}
export DK=${DK:-$CHENFENG_WS/darwin_kernel}
export CHENFENG_BACKUP=${CHENFENG_BACKUP:-$CHENFENG_WS/chenfeng-backup}
export CHENFENG_FW=${CHENFENG_FW:-$CHENFENG_WS/chenfeng-fw}
export KERNEL_TREE=${KERNEL_TREE:-$DK/kernel}
export IOS=${IOS:-$DK/ios27}
TOOLS=${TOOLS:-$DK/env/bin}
# (and adb and fastboot from Homebrew's platform-tools when nothing else gives them)
export PATH=$TOOLS:$DK/bin:$PATH:/opt/homebrew/bin
# the phones' packages: this repository's, given to the kernel's build (DARWIN_DEVICES); made by build.sh
export DARWIN_DEVICES=$DK/devices
export DARWIN_SDK=${DARWIN_SDK:-$DK/sdks/iPhoneOS16.5.sdk}
if [ "$(uname -s)" = Darwin ]; then
	export XNU_CLANG_DIR=${XNU_CLANG_DIR:-$(dirname "$(/usr/bin/xcrun --find clang)")}
	# Apple's ld64 links arm64e (the libraries the kernel inserts into Darwin's processes)
	export DARWIN_LD=${DARWIN_LD:-$(/usr/bin/xcrun --find ld)}
	# macOS has LZFSE in libcompression: prepare.sh makes it a library under the name aea.py asks for
	export LZFSE_LIB=${LZFSE_LIB:-$DK/liblzfse.dylib}
fi
export PYTHON3=${PYTHON3:-$TOOLS/python3}
export LDID=${LDID:-$DK/bin/ldid}
# The commit of hackios-xnu-kernel these scripts were made against (its branch darwin)
UPSTREAM_URL=https://github.com/oosexgang/hackios-xnu-kernel.git
UPSTREAM_COMMIT=4c336d72
# The kernel this makes, and the Darwin build the images are for: 27.2 (24B119), the iPhone 11's files
export XNU_SRC=${XNU_SRC:-$DK/xnu-12377-darwin}
KERNEL=$XNU_SRC/BUILD/obj/mach.development.bcm2837
IPSW_BUILD=24B119
