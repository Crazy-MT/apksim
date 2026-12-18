# APKSim Desktop for Apple Silicon

Local development build for macOS 13+ with hardware virtualization. Tested on macOS 26.5.1, M4 Pro. Copy APKSim.app to Applications. Drop one or more trusted APKs onto the launcher, use ⌘O with multiple selection, or open the files with APKSim. Each window gets a private VM with 4 GiB of configured RAM and up to four vCPUs. Leave enough memory and disk space for macOS and the other applications. Initial macOS verification may take time.

The first four windows are tiled horizontally. The launcher remains available for independent focus, stop, restart and log actions. Options are captured at launch. Change them between launches for different settings. Opening the same path focuses its existing player. A second copy of an identical APK cannot concurrently write the same persistent directory. Disable persistence for an isolated second copy. The history retains up to 24 file paths. Removing a history record preserves the APK and its data. Quitting the launcher stops all players. ⌘L opens the latest log in ~/Library/Logs/APKSim/. Logs can contain application messages.

GPU and data persistence default on. Disable GPU to try software rendering. Networking is opt-in and enables NAT and the existing Mac WebView policy. Stored data lives under ~/Library/Application Support/APKSim/Data/<SHA256 of APK> and is separate from Docker data. Changing APK bytes starts a new data directory. Turning off persistence keeps existing data untouched. No Android SDK, Docker, host Python, JDK or download required at run time. Use trusted input only, including because GLES and web content can reach host processes.

## Architecture

Desktop launches the existing AppKit Window with Runner as its subprocess. Runner uses Virtualization.framework to boot a private copy of the Linux ARM64 disk. A read-only virtiofs inbox exposes only a copy of the APK. An optional writable share holds that APK's data. The guest starts relay.py in the packaged root filesystem. Vsock 7452 carries input, frames and web events. Vsock 7453 connects the guest GLES proxy to the bundled ANGLE Metal host. Neither is a TCP listener. Closing the window closes stdin, stopping Runner and removing its temporary disk. Abrupt termination may lose outstanding writes.

## Compatibility limits

The guest selects ARM64 first. For standalone APKs containing only armeabi-v7a or armeabi ARM libraries, the guest uses an experimental 32-bit unidbg and Unicorn backend. The translator generates typed JNI stubs for those APKs. The backend runs in the private guest, with an isolated dependency class path. It does not emulate an entire Android installation. JNI callbacks, services, multithreading, file mappings and library dependencies may be incomplete. A successful library load does not imply successful startup. No other APK or substitute binary is downloaded at runtime.

The guest-only Java agent normalizes internal JNI names at the built-in class loader. Android thread peer metadata is kept separate from JVM native pointers. Process name and PID are initialized during manifest installation. Android shared memory uses Linux memfd and seals for read-only protection. Each VM owns its own service environment. Cross-window Binder communication is not provided.

On ARM64 the desktop guest adapts Bionic regex storage, standard streams and thread cleanup. During JNI registration the guest resolves application classes without running their static initializers. For placeholder libraries, fallback lookup requires one matching ARM64 shared object under the current app’s data directory. The guest supplies TZif time zones and keeps the instrumentation context available when an application installs a wrapper. Background service starts are processed in batches to keep the UI responsive.

A launch screen or a consent dialog alone cannot establish usability. Test the screen after consent separately with a fresh data directory. The launcher never accepts dialogs automatically. Expect differences for software relying on ART memory layouts, hidden APIs, other installed apps or remote Android services.

Desktop bound services with a distinct manifest process name expose an IBinder proxy. Calls use Parcel transactions and the declared service name during binding and transaction handling. This is synchronous simulation in one JVM. Static fields, PIDs and heaps remain shared, and work posted to other threads does not inherit the simulated name. Content providers in separate processes still require a separate runtime.

The translated app loader exposes parent metadata for Android reflection without changing the JVM system loader. ARM32 JNI marshaling uses the declared method signature to distinguish boxed reference parameters from primitive values. Both compatibility probes exercise parent changes, mixed JNI arguments, and a bound service transaction with a reply.

## Developer build

Run in the repo root with the JAR built as for scripts/mac-linux. The local build uses Docker, an Apple Silicon Mac, Swift tools, Python 3, Android NDK and ANGLE dylibs. The runtime uses none of the host build tools. Only the standalone VM sets APKSIM_DESKTOP_COMPAT=1. This selects a separate translation cache, Android VM properties and loader views, constructor resolution for optimized DEX, platform permission filtering and lazy broadcast receivers. The VM includes pinned Apache HTTP compatibility libraries. Linux CI uses the default runtime.

```sh
export MACOSX_DEPLOYMENT_TARGET=13.0
scripts/build.sh
scripts/mac-linux/build.sh
scripts/mac-linux/angle/build.sh
bash scripts/mac-app/fetch.sh
bash scripts/mac-app/root.sh
bash scripts/mac-app/package.sh "$PWD/work/vm/APKSim.app"
bash scripts/mac-app/test-drop.sh /path/to/flutter-semantics-probe.apk
python3 scripts/mac-app/smoke.py work/vm/APKSim.app /path/to/flutter-semantics-probe.apk work/vm/check-01
bash scripts/mac-app/fixture/build.sh
python3 scripts/mac-app/smoke.py work/vm/APKSim.app work/compat-v2/probe/probe.apk work/vm/check-02 --compat
python3 scripts/mac-app/smoke.py work/vm/APKSim.app work/compat-v2/probe/arm32.apk work/vm/check-03 --compat
```

The fixture uses Android build-tools 35.0.0, platform 35 and NDK 28.2.13676358 (override ANDROID_NDK_HOME). arm32.sha256 lists pinned Maven artifacts, including unidbg, Unicorn, JNA and their dependencies. Review the licenses and corresponding source obligations before redistribution.

Use a fresh output path for the app and smoke test. Keep the pinned Alpine initrd and kernel package in work/vm for repeat builds. If the mirror rotates them, restore the matching cached files or update the hashes and retest boot. The initrd provides early userspace only. The kernel and modules come from the same linux-virt package.

The local package uses ad hoc signatures. For external release, supply a redistributable ANGLE build via ANGLE_DIR, review third-party redistribution and source obligations including Linux, include corresponding notices and sources, sign nested code with Developer ID (retain Runner virtualization entitlement), notarize and verify on a clean Mac. This local build uses SDK ANGLE binaries and includes the SDK notice. No public distribution has been made.
