#!/usr/bin/env python3
"""Launch an isolated APKSim job and verify its report, including on Python 3.6."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree
sys.dont_write_bytecode = True
from preflight import Issue, inspect_apk, inventory, require_abi, select, sha
from diagnostics import summarize

ROOT = Path(__file__).resolve().parents[1]
DEMO = Path.home() / ".local/share/apksim/flutter-probe.apk"


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def fail(out, category, hint, diagnosis=None):
    failure = dict(index=0, step="launch", reason=category)
    save(out / "diagnosis.json", diagnosis or dict(failure, category=category, hint=hint))
    if not (out / "result.json").is_file():
        save(out / "result.json", dict(failure=failure, steps=[]))
    suite = ElementTree.Element("testsuite", name="APKSim", tests="1", failures="1", skipped="0", time="0")
    case = ElementTree.SubElement(suite, "testcase", classname="APKSim", name="runner")
    ElementTree.SubElement(case, "failure", message=category).text = hint
    ElementTree.ElementTree(suite).write(str(out / "junit.xml"), encoding="utf-8")
    print(category, hint, file=sys.stderr)
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--doctor", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--flutter-demo", action="store_true")
    mode.add_argument("--apk", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--image", default=os.getenv("APKSIM_IMAGE"))
    parser.add_argument("--profile", choices=("lite", "fast", "hd"), default="lite")
    parser.add_argument("--software", action="store_true")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--web-domains", default="")
    parser.add_argument("--reports", type=Path, default=Path.home() / ".local/state/apksim/reports")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--mode", choices=("auto", "native", "qemu-arm64"), default=os.getenv("APKSIM_MODE", "auto"))
    parser.add_argument("--failure-screen", choices=("0", "1"), default="1")
    args = parser.parse_args()
    if args.preflight and not (args.apk or args.flutter_demo) or args.plan and not args.apk:
        parser.error("--preflight requires an APK or demo. --plan requires --apk.")
    if args.apk and not (args.plan or args.preflight):
        parser.error("Supply --plan or --preflight")
    if args.online and not args.apk or args.web_domains and not args.online:
        parser.error("Only an explicit APK can use --online. Web domains require --online.")
    if args.doctor:
        host, choices = inventory(args.image)
        print(json.dumps(dict(host=host, images=choices, demo=DEMO.is_file()), indent=2))
        select(None, choices, args.mode)
        return 0

    os.umask(0o077)
    if args.output:
        out = args.output.expanduser().resolve()
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            parser.error("Use an empty report directory")
    else:
        reports = args.reports.expanduser().resolve()
        reports.mkdir(parents=True, exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=str(reports)))
    print("REPORT_DIR=" + str(out), flush=True)
    check = dict(requested_mode=args.mode, compatible=False)
    try:
        apk, plan = args.apk, args.plan
        if args.flutter_demo:
            apk, plan = DEMO, ROOT / "assets/flutter-demo.json"
        inputs, expected, steps = ["--self-test"], {}, []
        if apk:
            apk = apk.expanduser().resolve()
            if not apk.is_file():
                raise Issue("missing_apk", "Supply an existing APK")
            info = check["apk"] = inspect_apk(apk)
            print("flutter={} libraries={}".format(info["flutter"], json.dumps(info["libraries"])))
            for warning in info["warnings"]:
                print("WARN", json.dumps(warning))
            require_abi(info)
            if plan:
                plan = plan.expanduser().resolve()
                try:
                    steps = json.loads(plan.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    raise Issue("invalid_plan", "Check plan path and JSON")
                if not isinstance(steps, list) or not 1 <= len(steps) <= 500 or not all(
                        isinstance(s, dict) and len(s) == 1 for s in steps):
                    raise Issue("invalid_plan", "Expected 1-500 single-operation JSON objects")
                expected = {"sha256": info["sha256"], "plan_sha256": sha(plan)}
                inputs = [str(apk), str(plan)]
        check["host"], check["images"] = inventory(args.image)
        image = check["selected"] = select(check.get("apk"), check["images"], args.mode)
        check["compatible"] = True
        print("mode={mode} abi={abi} image={image} reason={reason}".format(**image), flush=True)
        if args.preflight:
            return 0
        return execute(args, out, image, inputs, expected, steps)
    except Issue as exc:
        check["error"] = exc.code
        return fail(out, exc.code, str(exc))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, ElementTree.ParseError) as exc:
        return fail(out, "runner", "Check input files, Docker and report format: " + type(exc).__name__)
    finally:
        save(out / "preflight.json", check)


def execute(args, out, image, inputs, expected, steps):
    env = dict(os.environ, APKSIM_IMAGE=image["id"], APKSIM_PROFILE=args.profile,
               APKSIM_FLUTTER_SOFTWARE=str(int(args.software or args.flutter_demo)),
               APKSIM_ONLINE=str(int(args.online)), APKSIM_WEB_DOMAINS=args.web_domains,
               FAILURE_SCREEN=args.failure_screen)
    rc = subprocess.call(["bash", str(ROOT / "scripts/test.sh")] + inputs + [str(out)], env=env)
    (out / "image.txt").write_text(image["id"] + "\n", encoding="utf-8")
    evidence = out / "engine-evidence.json"
    details = json.loads(evidence.read_text(encoding="utf-8")) if evidence.exists() else {}
    if not all((out / name).is_file() for name in ("result.json", "junit.xml")):
        diagnosis = summarize(out, {}, details)
        fail(out, diagnosis["category"], diagnosis["hint"], diagnosis)
        return rc or 2
    data = json.loads((out / "result.json").read_text(encoding="utf-8"))
    suite = ElementTree.parse(str(out / "junit.xml")).getroot()
    print("tests={tests} failures={failures} skipped={skipped} seconds={time}".format(**suite.attrib))
    for file in sorted(out.glob("*.png")):
        print(file)
    if rc or data.get("failure") or any(int(suite.get(k, 0)) for k in ("failures", "errors", "skipped")):
        diagnosis = summarize(out, data.get("failure", {}), details)
        print("FAIL {category} step={index} {step} {hint}".format(**diagnosis))
        if not int(suite.get("failures")) and not int(suite.get("errors", 0)):
            fail(out, diagnosis["category"], diagnosis["hint"], diagnosis)
        else:
            save(out / "diagnosis.json", diagnosis)
        return rc or 1
    if any(data.get(k) != v for k, v in expected.items()) or data.get("network") != args.online:
        raise Issue("report_mismatch", "Check APK, plan and network policy")
    if data.get("arch") != {"arm64-v8a": "aarch64", "x86_64": "x86_64"}[image["abi"]]:
        raise Issue("report_mismatch", "Unexpected guest architecture")
    if not data["steps"] or int(suite.get("tests")) != len(data["steps"]) + 1 or (
            steps and len(data["steps"]) != len(steps)):
        raise Issue("report_mismatch", "Incomplete report")
    for i, step in enumerate(steps, 1):
        suffix = {"flutterTree": "flutter.json", "flutterScreen": "app.png",
                  "screen": "app.png", "webScreen": "web.png"}.get(next(iter(step)))
        if suffix and not (out / ("%02d-%s" % (i, suffix))).stat().st_size:
            raise Issue("report_mismatch", "Empty artifact at step %d" % i)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, Issue) as exc:
        print("APKSim: " + str(exc), file=sys.stderr)
        sys.exit(2)
