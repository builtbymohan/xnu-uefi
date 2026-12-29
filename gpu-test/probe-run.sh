#!/bin/sh
# Run the GPU coverage probe on the phone over Wi-Fi SSH (from the Mac).
#   ./probe-run.sh [prefix]        e.g. ./probe-run.sh pixelformat.
# Env: PHONE_IP (default 10.100.192.162), PHONE_KEY (default workspace id_phone)
# Metal is hidden from non-whitelisted process names, so the binary is
# copied to the phone as /private/var/tmp/gputest (metal_procs=gputest).
set -e; cd "$(dirname "$0")"
PHONE_IP=${PHONE_IP:-10.100.192.162}
PHONE_KEY=${PHONE_KEY:-../workspace-files/darwin_kernel/ssh/id_phone}
SSH="ssh -i $PHONE_KEY -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 root@$PHONE_IP"
[ -x ./gputest-probe ] || ./build-probe.sh
scp -O -i "$PHONE_KEY" -o StrictHostKeyChecking=accept-new \
  ./gputest-probe "root@$PHONE_IP:/private/var/tmp/gputest"
LOG="probe-$(date +%Y%m%d-%H%M%S).log"
# shellcheck disable=SC2086
$SSH "/private/var/tmp/gputest $1" 2>"$LOG.err" | tee "$LOG" || true
echo "--- counts ($LOG, stderr $LOG.err) ---"
grep -c '^PROBE ' "$LOG" || true
grep '^PROBE_SUMMARY' "$LOG" || echo "NO SUMMARY — process died mid-run; rerun per-section prefix to isolate"
echo "fails:"
grep '"ok":false' "$LOG" || true
