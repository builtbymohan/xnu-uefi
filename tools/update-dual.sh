#!/bin/sh
# Update the flashed dual boot_a from Android over adb: no fastboot, no vbmeta touch.
# Usage: tools/update-dual.sh tmp/chenfeng/dual-flash.img
# Phone must be in Android with root adb. Backs up current boot_a on phone first,
# writes in 64 MiB chunks (USB drops), verifies sha256 in place, then reboots.
set -eu
IMG=${1:?usage: update-dual.sh dual-flash.img}
[ -f "$IMG" ] || { echo "no $IMG" >&2; exit 1; }
SIZE=$(stat -f%z "$IMG" 2>/dev/null || stat -c%s "$IMG")
[ "$SIZE" -le 100663296 ] || { echo "image $SIZE > boot_a 100663296" >&2; exit 1; }
SHA=$(shasum -a 256 "$IMG" | awk '{print $1}')
adb wait-for-device
adb shell su -c 'dd if=/dev/block/by-name/boot_a of=/data/local/tmp/boot_a-prev.img bs=1048576 && sync'
adb push "$IMG" /data/local/tmp/dual-flash.img
adb shell su -c "sha256sum /data/local/tmp/dual-flash.img" | grep -q "$SHA" || { echo "push sha mismatch" >&2; exit 1; }
adb shell su -c 'dd if=/data/local/tmp/dual-flash.img of=/dev/block/by-name/boot_a bs=1048576 && sync'
adb shell su -c 'dd if=/dev/block/by-name/boot_a bs=1048576 count=96 2>/dev/null | sha256sum' | grep -q "$SHA" || {
  echo "in-place sha mismatch: restoring previous boot_a" >&2
  adb shell su -c 'dd if=/data/local/tmp/boot_a-prev.img of=/dev/block/by-name/boot_a bs=1048576 && sync'
  exit 1
}
echo "boot_a updated + verified $SHA; rebooting (no key for Darwin menu, volume-up for Android)"
adb reboot
