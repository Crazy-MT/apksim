#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
sdk=${ANDROID_HOME:-$HOME/.android/sdk}
bt="$sdk/build-tools/35.0.0"
lib="$sdk/platforms/android-35/android.jar"
out=../../../work/compat-v2/probe
mkdir -p "$out"
fixture=../../../testapks/translator-fixture
javac --release 8 -cp "$lib" -d "$out" Probe.java "$fixture/ImplicitInit.java"
java -cp "../../../work/lib/*" "$fixture/OmitTrivialInit.java" "$out"/dev/apksim/desktopprobe/ImplicitInit\${Mid,Leaf,Empty}.class
"$bt/d8" --lib "$lib" --min-api 26 --output "$out" "$out"/dev/apksim/desktopprobe/*.class
"$bt/aapt2" link -I "$lib" --manifest AndroidManifest.xml -o "$out/probe.apk"
(cd "$out"; zip -q probe.apk classes.dex)

ndk=${ANDROID_NDK_HOME:-$sdk/ndk/28.2.13676358}
cc="$ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin"
mkdir -p "$out"/lib/{armeabi-v7a,arm64-v8a}
"$cc/armv7a-linux-androideabi26-clang" -marm -fomit-frame-pointer -shared -fPIC -nostdlib probe.c -o "$out/lib/armeabi-v7a/libprobe.so"
"$cc/aarch64-linux-android26-clang" -shared -fPIC -nostdlib -lc probe.c -o "$out/lib/arm64-v8a/libprobe.so"
(cd "$out"; cp probe.apk arm32.apk; zip -q arm32.apk lib/armeabi-v7a/libprobe.so; zip -q probe.apk lib/arm64-v8a/libprobe.so)
