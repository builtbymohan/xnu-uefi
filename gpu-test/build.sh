#!/bin/sh
# Build on Mac: ./build.sh  -> ./gputest (arm64 iOS binary, ad-hoc signed if ldid present)
set -e; cd "$(dirname "$0")"
SDK=$(xcrun --sdk iphoneos --show-sdk-path)
xcrun --sdk iphoneos clang -arch arm64e -isysroot "$SDK" -miphoneos-version-min=17.0 \
  -framework Metal -framework Foundation -fobjc-arc main.m -o gputest
command -v ldid >/dev/null && ldid -S gputest || echo "note: ldid not found, sign before installing"
echo "built ./gputest"
