#!/bin/sh
# bisect-gmem.sh IP VALUE [VALUE...] : set /private/var/tmp/darwin-gmem-off on the phone live
# (the Arcturus runtime re-reads it every ~128 command buffers, no reflash), then say what it took.
# VALUE is the metal_gmem_off bitmask; 4096 is what the flashed image boots with.
set -u
IP=${1:?ip}
KEY=~/Desktop/xnu-uefi/workspace-files/darwin_kernel/ssh/id_phone
shift
for v in "$@"; do
	ssh -i "$KEY" -o ConnectTimeout=8 -o StrictHostKeyChecking=no "root@$IP" \
		"/darwin/bin/sh -c 'echo $v > /private/var/tmp/darwin-gmem-off; cat /private/var/tmp/darwin-gmem-off'" &&
		echo "-> gmem_off=$v set on $IP; lock/unlock twice and swipe the home pages, watch widgets + lock screen"
	sleep 2
done
