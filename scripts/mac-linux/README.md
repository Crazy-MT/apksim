# Linux ARM64 runtime with a macOS window

English · [简体中文](README.zh-CN.md)

This experimental path runs a single ARM64 APK in Docker and presents JPEG frames in AppKit.
The host window forwards mouse, scroll and keyboard events.
Flutter Debug and release applications can use the native EGL window bridge. Compatibility depends on the app.

## GPU acceleration

The Mac window uses Metal by default to scale and present JPEG frames. The title identifies the selected path.
Look for `APKSim display: Metal completed on …` to confirm GPU execution. The window falls back to AppKit
if Metal is unavailable or rendering fails. To disable Metal, run
`APKSIM_GPU=0 scripts/mac-linux/run.sh /path/to/app.apk`.

### Experimental Flutter GLES on Metal

After the base build below, set ANDROID_HOME to an SDK with the Android Emulator installed.
Building the bridge needs NDK 28.2.13676358 or ANDROID_NDK_HOME pointing to your NDK.
Running it needs Python 3 and the SDK's `emulator/lib64/gles_angle`. Use trusted APKs only.
Their GLES commands and shader sources run in a host ANGLE process.

```bash
scripts/mac-linux/angle/build.sh
APKSIM_ANGLE=1 APKSIM_PROFILE=lite scripts/mac-linux/run.sh /path/to/app.apk
```

Mesa manages EGL lifecycle in Docker. Native Impeller GLES commands travel over a second
Docker stdio stream to ANGLE on Metal, even offline. Check for both `[apksim] GLES renderer: ANGLE`
with a Metal renderer and `draws before first readback` after opening a Flutter page.
The startup probe and the window title alone only indicate availability and presentation.

The bridge reads pixels back and compresses them losslessly for Android view composition
in Docker. CPU composition and JPEG transport remain. Shader and reflection round trips
increase startup time. Only a GLES 3 subset is supported. External camera/video textures
and Vulkan are unsupported. Unsupported commands may stop the process. Unset APKSIM_ANGLE
to return to the default software renderer. Separately, on a Docker daemon with a Linux render
node, APKSIM_DRI=/dev/dri/renderD128 allows Mesa driver selection. This excludes ANGLE.

With Pillow installed, run `python3 scripts/mac-linux/tests/angle.py /path/to/probe.apk` on
an ARM64 APK built from tests/flutter/main.dart to verify both renderers and tap colors.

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
Online mode allows HTTPS pages and resources on the standard port by default.
No domain configuration is required. For example

```bash
APKSIM_ONLINE=1 scripts/mac-linux/run.sh /path/to/app.apk
```

Optionally set `APKSIM_WEB_DOMAINS=example.org,example.net` to restrict WebKit to
these domains and their subdomains, including scripts, requests, images, fonts and
stylesheets. Include required CDN domains. An empty value uses the default.
A malformed entry blocks HTTPS for that window. Restart the window after changes.
This setting only affects WebKit. It does not enable networking in offline mode.
Run `python3 scripts/mac-linux/tests/web_policy.py` to test navigation with synthetic pages.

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
