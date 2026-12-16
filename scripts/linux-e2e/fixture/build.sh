#!/bin/bash
# Reuse a resource-only test APK so ARM64 builders do not need x86 Android packaging tools.
set -euo pipefail
cd /fixture
tools="$ANDROID_HOME/build-tools/34.0.0"
lib="$ANDROID_HOME/platforms/android-34/android.jar"
javac --release 8 -cp "$lib" High.java
"$tools/d8" --min-api 24 --lib "$lib" --output . High*.class
zip -q base.apk classes.dex assets/local.html
keytool -genkeypair -alias temporary -storepass android -keypass android -keystore test.jks \
  -keyalg RSA -validity 365 -dname CN=TestOnly
"$tools/apksigner" sign --ks test.jks --ks-pass pass:android --out /tmp/probe.apk base.apk
rm test.jks
