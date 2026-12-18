# Linux headless E2E

[简体中文与 GitLab 接入示例](README.zh-CN.md)

From this repository root, on a trusted Linux Docker host with Bash and BuildKit:

```bash
scripts/linux-e2e/build.sh
scripts/linux-e2e/test.sh --self-test work/check-01
scripts/linux-e2e/test.sh /path/to/app.apk /path/to/plan.json work/check-02
```

The image builds the Java runtime and native loader from source against a pinned APKSim
base. The first build downloads dependencies. Tests default to an isolated, offline
container. Use an empty report directory. The runner needs no macOS services or display.
The native runner uses the host ABI. The built-in Android and Chromium self-test passes
on Linux x86_64 and ARM64. Individual SDKs may still fail during JNI initialization.

The root GitLab pipeline defaults to a self-test. Supply both APP_APK and E2E_PLAN as
paths available to a trusted Linux Shell Runner to test an application. Set APKSIM_RUNNER_TAG
to its tag (default linux-arm64). The template in gitlab.yml exports JUnit XML, JSON timings
and hashes, and requested screenshots even on failure. Build errors may precede report creation.

See [the self-test](examples/selftest.json) for native and Chromium assertions and
[the Flutter sample](examples/flutter.json) for a pixel-based interaction using the lite profile.
End each journey with a state check. Screenshots are separate for native and web content.
WebView coverage is partial. APKSIM_ONLINE=1 permits real traffic. APKSIM_WEB_DOMAINS only
limits browser requests. Use trusted inputs and avoid secrets in tests and artifacts.

## Run an ARM64 app on a Linux x86_64 host

Build the standard amd64 image above first. For an APK with arm64-v8a libraries,
you can explicitly select a second image. QEMU runs the ARM64 JVM and native libraries
inside the container. Python and Chromium stay on x86_64. No host binfmt setup or
privileged container is required.

```bash
scripts/linux-e2e/arm-on-x86/build.sh
APKSIM_IMAGE=apksim-e2e:arm-on-x86 APKSIM_PROFILE=hd \
  scripts/linux-e2e/test.sh /path/to/app.apk /path/to/plan.json "work/arm-$(date +%s)"
```

Use APKSIM_BASE_IMAGE to select a custom native image and APKSIM_IMAGE to name
the separate output image. Use matching source revisions. The default GitLab job
continues to run natively. Emulation allows 300 seconds for startup and 165 seconds
per step, with a 150-second ANR timeout. The JSON report identifies the host,
guest arch and emulator. A pass here only verifies the ARM64 variant of the APK.

To test the native Linux mutex and stack guard implementation, use the native image.

```bash
docker run --rm -i --network none --entrypoint python3 apksim-e2e:local - < scripts/linux-e2e/tests/bionic.py
```

## Flutter semantics

Rebuild both the Java runtime and the runner. If using the ARM guest on x86,
rebuild the native image first. See the [example plan](examples/flutter-semantics.json)
and [sample page](tests/flutter/main.dart). Flutter commands opt into accessibility
without touch exploration. Native dialogs and WebViews keep their existing commands.

- `flutterVisible` waits for a visible semantic node and counts as an assertion.
- `flutterTap` clicks a unique match. A wrapper may have one actionable descendant.
- `flutterFill` takes `selector` and `value`. It waits for focus and replaces the
  field contents with up to 1024 characters. Assert the app's response afterwards.
- `flutterScroll` takes `selector` and `direction` (forward or backward), one step per call.
- `flutterScreen: true` waits for a fresh surface frame after a Flutter action,
  allows up to two seconds (eight under QEMU) for animations to settle and saves NN-app.png.
  The counter is process-wide. Video can advance it and a no-op can time out.
  Keep explicit assertions and inspect important screenshots. Use screen for static pages.
- `flutterTree: true` saves depth, bounds and properties in NN-flutter.json.
  Password text, description and hint are omitted. Other content and screenshots
  may still be sensitive. Use synthetic data.

Selectors combine exact matches for text (value or, when empty, description),
label (description), hint, identifier (Semantics.identifier), class (Android class),
and boolean enabled, editable, clickable, scrollable and checked. Ambiguous actions
fail. Only semantics exposed by modern FlutterView in the top accessible window are
available. Merged, excluded, unbuilt or custom-painted widgets may have no node.

Use the sample as lib/main.dart in a standalone Flutter project with a texture-mode
FlutterActivity. Build its ARM64 APK, then run the positive and negative checks:

```bash
python3 scripts/linux-e2e/tests/flutter/check.py /path/to/probe.apk "work/semantics-$(date +%s)"
```

For slow graphics under QEMU, set APKSIM_FLUTTER_SOFTWARE=1 to request software
rendering with Impeller off via the launch intent. This is opt-in. A hybrid host or
cached engine can ignore these FlutterActivity extras. The report records the
request, not a detected renderer.

## Preflight and diagnosis

Keep skills/apksim/scripts in the checkout. The host wrapper requires Python 3.6+
(standard library only). Use `scripts/linux-e2e/test.sh --preflight app.apk work/check-abi`
to inspect an APK and local Docker images without launching a container. Every test also
writes preflight.json with the APK hash, manifest and ELF header checks, ABI coverage,
warnings and selected image ID. This does not establish runtime compatibility.

APKSIM_MODE defaults to auto. A strict superset of bundled libraries wins, otherwise
native wins. Set native or qemu-arm64 to constrain execution. APKSIM_IMAGES accepts
space-separated local tags, overridden by a single APKSIM_IMAGE. The default tags under
apksim-e2e are native, flutter-p0, x86-ci, local, arm-on-x86 and arm-ci. For amd64 GitLab
application jobs set APKSIM_BUILD_QEMU=1 to build both job-specific images and select
between them. No automatic replay.

On failure, check diagnosis.json and JUnit. Only selected fields from the last 512 KiB
of the engine log are exported. Categories are diagnostic hints. After a crash only
earlier screenshots may be available. FAILURE_SCREEN=1 requests a best-effort extra
screenshot. Protect reports as sensitive data. Run the offline checks with
`python3 scripts/linux-e2e/tests/test_preflight.py`.
