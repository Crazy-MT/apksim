"""Extract a small allowlist of failure evidence before the test container goes away."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

HINTS = {
    "anr": "Inspect the main-thread and blocked worker frames. Check initialization and lock contention.",
    "jni": "Check JNI signatures, packaged libraries and the guest ABI.",
    "native_crash": "Check signal, native library and ABI. Compare with a supported native runner.",
    "java_crash": "Check the exception class and first application frame.",
    "memory": "Check container memory limits and JVM heap pressure.",
    "timeout": "Check the last action, page readiness, renderer and time budget.",
    "engine_exit": "Check the exit code and last lifecycle event.",
    "assertion": "Check the selector, active window and last screenshot.",
    "runner": "Check Docker, runner image and report generation.",
}


def analyze(log, state):
    result = {"container_exit": state.get("ExitCode"), "oom_killed": state.get("OOMKilled")}
    exits = re.findall(r"\[apksim\] exit (-?\d+):", log)
    code = int(exits[-1]) if exits else None
    if code is not None:
        result["engine_exit"] = code
    signal = re.search(r"\b(SIG(?:SEGV|ILL|BUS|ABRT|FPE|TRAP))\b", log)
    fatal = re.search(r"FATAL EXCEPTION:|FATAL ERROR in native method:|\[apksim\] exit (?:10|11|134):", log)
    trace = log[fatal.start():] if fatal else log
    kind = None
    if state.get("OOMKilled") or "java.lang.OutOfMemoryError" in trace:
        kind = "memory"
    elif code == 11 or "main thread did not answer" in trace:
        kind = "anr"
    elif "FATAL ERROR in native method:" in trace or "UnsatisfiedLinkError" in trace and (fatal or code == 10):
        kind = "jni"
        if "No matching method" in trace:
            result["jni_error"] = "No matching method"
    elif signal or code in (134, 139):
        kind = "native_crash"
        if signal:
            result["signal"] = signal.group(1)
        lib = re.search(r"\b(lib[\w.+-]+\.so)\b", trace[signal.start():] if signal and not fatal else trace)
        if lib:
            result["library"] = lib.group(1)
    elif "FATAL EXCEPTION:" in trace or code == 10:
        kind = "java_crash"
    elif code is not None:
        kind = "engine_exit"
    if kind:
        result["category"] = kind
        errors = re.findall(r"\b((?:[\w$]+\.)+[\w$]+(?:Exception|Error))\b", trace)
        result["exceptions"] = list(dict.fromkeys(errors))[:5]
        # Exclude exception messages, user text, URLs, arguments and the raw log.
        frames = re.findall(r"(?m)^\s*(?:\w+/\s*)?at (?:[\w.@-]+/{1,2})?([\w$<>.]+)\((?:Native Method|Unknown Source|[\w$.-]+(?::\d+)?)\)", trace)
        result["frames"] = [x[:180] for x in frames[:16]]
    return result


def capture(cid):
    state, log = {}, ""
    try:
        state = json.loads(subprocess.check_output(
            ["docker", "inspect", "--format", "{{json .State}}", cid], timeout=15).decode())
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    # Stream just the tail from the stopped container, never extract the tar onto disk.
    try:
        with subprocess.Popen(["docker", "cp", cid + ":/tmp/engine.log", "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
                entry = next(iter(archive))
                if entry.isfile():
                    src = archive.extractfile(entry)
                    tail = b""
                    while True:
                        data = src.read(65536)
                        if not data:
                            break
                        tail = (tail + data)[-524288:]
                    log = tail.decode("utf-8", errors="replace")
    except (OSError, tarfile.TarError, StopIteration):
        pass
    return analyze(log, state)


def summarize(out, failure, evidence):
    step = failure.get("step", "launch")
    reason = failure.get("reason", "")
    kind = evidence.get("category")
    if not kind:
        if "Timeout" in reason:
            kind = "timeout"
        elif "exited" in reason or "ConnectionReset" in reason:
            kind = "engine_exit"
        elif step == "launch":
            kind = "runner"
        else:
            kind = "assertion"
    return dict(evidence, category=kind, step=step, index=failure.get("index", 0),
                hint=HINTS[kind], screenshots=sorted(p.name for p in out.glob("*.png")))


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(capture(sys.argv[1]), indent=2), encoding="utf-8")
