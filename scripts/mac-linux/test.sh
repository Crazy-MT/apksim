#!/bin/bash
# Build two tiny test apps from source. Requires a local Mac desktop session.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${ANDROID_HOME:?Set ANDROID_HOME to your Android SDK}"
tools="$ANDROID_HOME/build-tools/${BUILD_TOOLS:-36.0.0}"
android="$ANDROID_HOME/platforms/android-36/android.jar"
out=$(mktemp -d "$PWD/work/mac-linux/test.XXXXXX")
trap 'rm -rf "$out"' EXIT
keytool -genkeypair -keystore "$out/test.jks" -storepass android -keypass android \
  -alias test -keyalg RSA -validity 1 -dname CN=LocalTest
for test in rsa web; do
  src="$PWD/scripts/mac-linux/tests/$test"
  dir="$out/$test"
  mkdir "$dir"
  javac --release 8 -cp "$android" -d "$dir" "$src/Probe.java"
  "$tools/d8" --min-api 24 --lib "$android" --output "$dir" "$dir"/local/compat/*/*.class
  "$tools/aapt2" link -o "$dir/base.apk" -I "$android" --manifest "$src/AndroidManifest.xml"
  (cd "$dir" && zip -q base.apk classes.dex)
  if [[ -d "$src/assets" ]]; then (cd "$src" && zip -q "$dir/base.apk" assets/local.html); fi
  "$tools/apksigner" sign --ks "$out/test.jks" --ks-pass pass:android --out "$dir/test.apk" "$dir/base.apk"
  name="apksim-test-$test-$$"
  APKSIM_CONTAINER="$name" APKSIM_ONLINE=0 APKSIM_PROFILE=hd APKSIM_LOCAL_WEB_TEST=1 \
    scripts/mac-linux/run.sh "$dir/test.apk" >"$dir/test.log" 2>&1 &
  pid=$!
  for i in {1..100}; do
    if ! kill -0 "$pid" 2>/dev/null || grep -qE 'WEB_VISIBLE=true|BLOCK_TEST (PASS|FAIL)' "$dir/test.log"; then break; fi
    sleep .25
  done
  docker exec "$name" drive.py 7451 quit >/dev/null 2>&1 || true
  wait "$pid" || { tail -20 "$dir/test.log"; exit 1; }
  docker volume rm "$name-data" >/dev/null
  grep -E 'WEB_|BLOCK_TEST' "$dir/test.log"
  if [[ $test == rsa ]]; then
    grep -q 'BLOCK_TEST PASS' "$dir/test.log"
  else
    if [[ ${APKSIM_GPU:-1} == 0 ]]; then
      grep -q '^APKSim display: AppKit fallback' "$dir/test.log"
    else
      grep -q '^APKSim display: Metal completed on ' "$dir/test.log"
    fi
    grep '^APKSim display:' "$dir/test.log"
    grep -q 'WEB_VISIBLE=true' "$dir/test.log"
    grep -q 'WEB_VALUE="undefinedundefined"' "$dir/test.log"
  fi
done
