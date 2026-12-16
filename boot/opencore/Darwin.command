#!/bin/sh
# Double-click on macOS (or run on Linux): read the phone that is plugged in, make its EFI folder and boot it from RAM.
# Nothing is flashed (the loader keeps its log in the logdump partition); a restart brings Android back.
here=$(cd "$(dirname "$0")" && pwd) || exit 1
cd "$here" || exit 1
./opencore auto "$@"
status=$?
printf '\nPress Enter to close. '
read -r _ || true
exit "$status"
