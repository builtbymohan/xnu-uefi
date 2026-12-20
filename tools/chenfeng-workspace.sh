#!/bin/sh
# chenfeng reproducible workspace: everything machine-local under workspace-files/
# (gitignored) instead of ~/darwin_kernel, ~/chenfeng-backup, ~/chenfeng-fw.
#
#   tools/chenfeng-workspace.sh init           create layout, clone kernel fork
#   tools/chenfeng-workspace.sh status         what is present / missing
#   tools/chenfeng-workspace.sh migrate-move   move legacy home folders in
#
# tools/ios/env.sh uses workspace-files/ automatically once it exists, and falls
# back to the legacy home folders when it does not, so existing Macs are untouched.
set -eu
REPO=$(cd "$(dirname "$0")/.." && pwd)
WS=${CHENFENG_WS:-$REPO/workspace-files}
KERNEL_URL=${KERNEL_URL:-https://github.com/builtbymohan/hakios-xnu-kernel.git}

dirs() {
	mkdir -p "$WS/darwin_kernel/ssh" "$WS/darwin_kernel/logs" \
		"$WS/darwin_kernel/var-apfs" "$WS/darwin_kernel/ipsw" \
		"$WS/chenfeng-backup/Darwin-backup" \
		"$WS/chenfeng-fw/parts" "$WS/chenfeng-fw/image" "$WS/chenfeng-fw/vendor"
}

placeholder() { # file, text -- only when absent
	[ -f "$1" ] || printf '%s\n' "$2" > "$1"
}

init() {
	dirs
	placeholder "$WS/chenfeng-backup/README.local" \
		"Stock backups go here: boot_a, recovery_a, vbmeta_a, vbmeta_system_a, vendor_boot_a, GPT copy. Per-phone; never push or share."
	placeholder "$WS/chenfeng-fw/README.local" \
		"Firmware from the phone: parts/ partition images, image/ + vendor/ extracted. Proprietary; never push."
	placeholder "$WS/darwin_kernel/ssh/README.local" \
		"SSH keys here: id_phone, ssh_host_ed25519_key, authorized_keys. Never push."
	if [ ! -d "$WS/darwin_kernel/kernel/.git" ]; then
		git clone --branch chenfeng "$KERNEL_URL" "$WS/darwin_kernel/kernel"
	else
		echo "kernel checkout already present"
	fi
	echo "workspace ready: $WS"
	echo "next: copy backups/firmware/IPSW/ssh keys from the old machine, then:"
	echo "  tools/chenfeng-workspace.sh status"
}

status() {
	for p in darwin_kernel/kernel darwin_kernel/ios27 darwin_kernel/ssh/id_phone \
		chenfeng-backup/Darwin-backup chenfeng-fw/parts; do
		if [ -e "$WS/$p" ]; then echo "present  $p"; else echo "MISSING  $p"; fi
	done
	echo "CHENFENG_WS=$WS"
	echo "DK=$WS/darwin_kernel CHENFENG_BACKUP=$WS/chenfeng-backup CHENFENG_FW=$WS/chenfeng-fw"
}

migrate_move() {
	mkdir -p "$WS"
	for name in darwin_kernel chenfeng-backup chenfeng-fw; do
		if [ -d "$HOME/$name" ] && [ ! -e "$WS/$name" ]; then
			echo "moving ~/$name -> $WS/$name"
			mv "$HOME/$name" "$WS/$name"
		elif [ -d "$HOME/$name" ]; then
			find "$WS/$name" -depth -type d -empty -delete 2>/dev/null || true
			if [ ! -e "$WS/$name" ]; then
				echo "moving ~/$name -> $WS/$name"; mv "$HOME/$name" "$WS/$name"
			else
				echo "$WS/$name has files, refusing to merge ~/$name" >&2; exit 1
			fi
		else
			echo "no ~/$name, skipped"
		fi
	done
	echo "moved."
}

case "${1:-status}" in
init) init ;;
status) status ;;
migrate-move) migrate_move ;;
*) echo "usage: $0 init|status|migrate-move" >&2; exit 2 ;;
esac
