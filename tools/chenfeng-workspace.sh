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
	mkdir -p "$WS/darwin_kernel/bin" "$WS/darwin_kernel/bsd" \
		"$WS/darwin_kernel/devices" "$WS/darwin_kernel/env" \
		"$WS/darwin_kernel/ios27" "$WS/darwin_kernel/ipsw" \
		"$WS/darwin_kernel/logs" "$WS/darwin_kernel/sdks" \
		"$WS/darwin_kernel/ssh" "$WS/darwin_kernel/var-apfs" \
		"$WS/chenfeng-backup/Darwin-backup" \
		"$WS/chenfeng-fw/audio" "$WS/chenfeng-fw/gpu" \
		"$WS/chenfeng-fw/image" "$WS/chenfeng-fw/parts" "$WS/chenfeng-fw/vendor" \
		"$REPO/tmp/chenfeng/EFI/BOOT" \
		"$REPO/tmp/chenfeng/EFI/OC/Darwin" \
		"$REPO/tmp/chenfeng/EFI/OC/DeviceTree" \
		"$REPO/tmp/chenfeng/EFI/OC/Kernel" \
		"$REPO/tmp/chenfeng/EFI/OC/Logs" \
		"$REPO/tmp/chenfeng/EFI/OC/RamDisk" \
		"$REPO/tmp/chenfeng/EFI/OC/Tools" \
		"$REPO/tmp/chenfeng/EFI/OC/UEFI"
}

placeholder() { # file, text -- only when absent
	[ -f "$1" ] || printf '%s\n' "$2" > "$1"
}

init() {
	dirs
	placeholder "$WS/chenfeng-backup/README.local" \
		"Stock backups go here: boot_a, recovery_a, vbmeta_a, vbmeta_system_a, vendor_boot_a, GPT copy. Per-phone; never push or share."
	placeholder "$WS/chenfeng-fw/README.local" \
		"Firmware from the phone: parts/ partition images, image/ + vendor/ + audio/ + gpu/ extracted. Proprietary; never push."
	placeholder "$WS/darwin_kernel/ssh/README.local" \
		"SSH keys here: id_phone, ssh_host_ed25519_key, authorized_keys. Never push."
	if [ -d "$REPO/arch/arm64/boot/dts/chenfeng" ]; then
		cp "$REPO/arch/arm64/boot/dts/chenfeng/board.dts" "$REPO/tmp/chenfeng/EFI/OC/DeviceTree/board.dts"
		cp "$REPO/arch/arm64/boot/dts/chenfeng/soc.dtsi" "$REPO/tmp/chenfeng/EFI/OC/DeviceTree/soc.dtsi"
		cp "$REPO/arch/arm64/boot/dts/chenfeng/README.md" "$REPO/tmp/chenfeng/EFI/OC/DeviceTree/README.md"
	fi
	if [ ! -d "$WS/darwin_kernel/kernel/.git" ]; then
		git clone --branch chenfeng "$KERNEL_URL" "$WS/darwin_kernel/kernel"
	else
		echo "kernel checkout already present"
	fi
	echo "workspace ready: $WS"
	echo "EFI layout ready: $REPO/tmp/chenfeng/EFI"
	echo "next: copy backups/firmware/IPSW/ssh keys from the old machine, then run:"
	echo "  tools/chenfeng-workspace.sh status"
}

status() {
	for p in darwin_kernel/kernel darwin_kernel/ios27 darwin_kernel/ssh/id_phone \
		darwin_kernel/env darwin_kernel/sdks darwin_kernel/xnu-12377-darwin \
		darwin_kernel/xnu-12377-darwin-deps \
		chenfeng-backup/Darwin-backup chenfeng-fw/parts chenfeng-fw/audio chenfeng-fw/gpu; do
		if [ -e "$WS/$p" ]; then echo "present  workspace-files/$p"; else echo "MISSING  workspace-files/$p"; fi
	done
	for p in EFI/BOOT/BOOTAA64.EFI EFI/OC/config.plist EFI/OC/Tools/startup.sh \
		EFI/OC/DeviceTree/board.dts EFI/OC/DeviceTree/soc.dtsi \
		EFI/OC/Kernel/kernel EFI/OC/Darwin/root.apfs EFI/OC/Darwin/identity.bin \
		EFI/OC/RamDisk/root.img EFI/OC/UEFI/OpenDuet.bin EFI/OC/UEFI/device-tree.dtb \
		dual-flash.img; do
		if [ -e "$REPO/tmp/chenfeng/$p" ]; then echo "present  tmp/chenfeng/$p"; else echo "MISSING  tmp/chenfeng/$p"; fi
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
