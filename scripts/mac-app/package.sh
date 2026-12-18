#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export MACOSX_DEPLOYMENT_TARGET=13.0
src=scripts/mac-app
out=${1:-"$PWD/work/vm/APKSim.app"}
[[ "$out" == /* && "$out" == *.app && ! -e "$out" ]] || { echo 'Use a new absolute .app path'; exit 1; }
sdk=${ANDROID_HOME:-"$HOME/.android/sdk"}
angle=${ANGLE_DIR:-"$sdk/emulator/lib64/gles_angle"}
stage=work/vm/Contents
mkdir -p "$stage"/{MacOS,Resources,Frameworks}
bash "$src/boot.sh"
bash "$src/runner.sh"
swiftc -target arm64-apple-macos13.0 "$src/Desktop.swift" -o "$stage/MacOS/APKSim"
swiftc -D APKSIM_DESKTOP -target arm64-apple-macos13.0 scripts/mac-linux/Window.swift -o "$stage/MacOS/Window"
cp work/mac-linux/AngleHost "$stage/MacOS/"
cp "$angle"/lib{EGL,GLESv2}.dylib "$stage/Frameworks/"
cp "$src/Info.plist" "$stage/"
cp LICENSE NOTICE THIRD-PARTY-NOTICES.md "$stage/Resources/"
if [[ -f "$sdk/emulator/NOTICE.txt" ]]; then cp "$sdk/emulator/NOTICE.txt" "$stage/Resources/Emulator-NOTICE.txt"; fi
test -s "$stage/Resources/root.img"
mkdir -p "$out"
cp -cR "$stage" "$out/"
for f in "$out"/Contents/{Frameworks/*.dylib,MacOS/AngleHost,MacOS/Window}; do codesign -fs - "$f"; done
codesign -fs - "$out"
codesign --verify --deep --strict "$out"
