#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
sdk=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/.android/sdk}}
ndk=${ANDROID_NDK_HOME:-$sdk/ndk/28.2.13676358}
inc="$ndk/toolchains/llvm/prebuilt/darwin-x86_64/sysroot/usr/include"
[[ -f "$inc/GLES3/gl3.h" ]] || { echo 'Set ANDROID_NDK_HOME to an installed Android NDK' >&2; exit 1; }
src="$PWD/scripts/mac-linux/angle"
out="$PWD/work/mac-linux"
mkdir -p "$out"
tmp=$(mktemp -d "$out/angle.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
cp -R "$inc"/{EGL,GLES3,KHR} "$tmp/"
python3 "$src/generate.py" "$tmp/GLES3/gl3.h" "$tmp"
clang -O2 -lcompression -I"$tmp" -I"$src" "$tmp/host.c" -o "$tmp/AngleHost"
docker run --rm --network none --platform linux/arm64 --cap-drop ALL --security-opt no-new-privileges \
    -v "$src:/src:ro" -v "$tmp:/out" -w /out --entrypoint gcc \
    ghcr.io/cirruslabs/flutter@sha256:8792ef0a357d99645620ea104accfa81b3780970418e116284be163e159b4c1f \
    -D_GNU_SOURCE -I. -I/src -shared -fPIC -O2 -Wl,-Bsymbolic -o libremote.so client.c -ldl -lpthread
mv "$tmp"/{AngleHost,libremote.so} "$out/"
