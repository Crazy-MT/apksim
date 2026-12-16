# Linux ARM64 runtime with a macOS window

English · [简体中文](README.zh-CN.md)

This experimental path runs a single ARM64 APK in Docker and presents JPEG frames in AppKit.
It uses Mesa softpipe on the CPU. The host window forwards mouse, scroll and keyboard events.
Flutter Debug and release applications can use the native EGL window bridge. Compatibility
depends on the app. This branch does not implement Metal acceleration for the Linux renderer.

## Build and run

Use Apple Silicon, Xcode command line tools and Docker Desktop with Linux ARM64 support.
Prepare the checkout's JDK and dependencies following the root setup guide. From the repository root run

```bash
bash scripts/build.sh
scripts/mac-linux/build.sh
scripts/mac-linux/run.sh /path/to/app.apk
```

The first build downloads a large compiler image if missing. The launcher uses a pinned runtime
image and mounts the APK, rebuilt runtime jar, ELF loader and relay read-only. Close the window
to stop the container. The default offline launch keeps app data in the Docker volume
`apksim-arm64-data`. Use separate container names for distinct apps or build variants.

| APKSIM_PROFILE | Pixels | JPEG quality |
| --- | --- | --- |
| hd (default) | 768 × 1664 | 100 |
| fast | 576 × 1248 | 93 |
| lite | 480 × 1040 | 93 |

All profiles use a logical display of 384 × 832. For example

```bash
export APKSIM_CONTAINER=demo-debug
APKSIM_PROFILE=lite scripts/mac-linux/run.sh /path/to/app.apk
```

For the optional number pad, run `work/mac-linux/Keypad "$(command -v docker)"` in
another terminal with the same APKSIM_CONTAINER setting.

## Network and WebView

Only run trusted APKs. Set APKSIM_ONLINE=1 to enable Docker bridge networking and the
macOS WebKit bridge. This allows real app requests. Terminal and Docker logs may contain
app data. Keep logs private. The WebKit host uses an ephemeral website data store.
Set APKSIM_WEB_DOMAINS to a comma-separated list of trusted DNS suffixes for HTTPS
documents, scripts and requests. The default list is empty. HTTPS images, fonts and
style sheets can load across domains in online mode. This list only affects WebKit.
The bridge supports a subset of WebView, including bundled asset documents and annotated
public void callbacks with string arguments. External payment apps and end-to-end
transactions have not been verified.

## Regression checks

With Android SDK platform 36, build tools 36.0.0, a JDK, zip and an interactive desktop,
set ANDROID_HOME and run `scripts/mac-linux/test.sh`. The script builds temporary APKs
and runs them with networking disabled. It checks RSA chunk sizes, round trips, AES,
and an initially hidden WebView that becomes visible through an anonymous Java callback.
The web test also checks that unannotated and private methods remain inaccessible.

For a manual Flutter smoke test, use tests/flutter/main.dart as the entry point of a
Flutter sample, build an ARM64 APK in Debug and release, then launch each with run.sh.
Check that Chinese text renders and that tapping the upper area toggles red and green.
