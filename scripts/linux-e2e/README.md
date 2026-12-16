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
Run ARM64 APKs on Linux ARM64. Native x86_64 execution has not been validated.

The root GitLab pipeline defaults to a self-test. Supply both APP_APK and E2E_PLAN as
paths available to a trusted Linux Shell Runner to test an application. Set APKSIM_RUNNER_TAG
to its tag (default linux-arm64). The template in gitlab.yml exports JUnit XML, JSON timings
and hashes, and requested screenshots even on failure. Build errors may precede report creation.

See [the self-test](examples/selftest.json) for native and Chromium assertions and
[the Flutter sample](examples/flutter.json) for a pixel-based interaction using the lite profile.
End each journey with a state check. Screenshots are separate for native and web content.
WebView coverage is partial. APKSIM_ONLINE=1 permits real traffic. APKSIM_WEB_DOMAINS only
limits browser requests. Use trusted inputs and avoid secrets in tests and artifacts.
