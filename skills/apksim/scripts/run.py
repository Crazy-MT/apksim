#!/usr/bin/env python3
"""Launch an isolated APKSim job and verify its report, including on Python 3.6."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
DEMO = Path.home() / ".local/share/apksim/flutter-probe.apk"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--doctor", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--flutter-demo", action="store_true")
    mode.add_argument("--apk", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--image", default=os.getenv("APKSIM_IMAGE", "apksim-e2e:flutter-p0"))
    parser.add_argument("--profile", choices=("lite", "fast", "hd"), default="lite")
    parser.add_argument("--software", action="store_true")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--web-domains", default="")
    parser.add_argument("--reports", type=Path, default=Path.home() / ".local/state/apksim/reports")
    args = parser.parse_args()
    if bool(args.apk) != bool(args.plan):
        parser.error("--apk and --plan must be supplied together")
    if args.online and not args.apk or args.web_domains and not args.online:
        parser.error("Only an explicit APK can use --online. Web domains require --online.")
    if not args.image or args.image.startswith("-"):
        parser.error("Invalid image name")
    image = json.loads(subprocess.check_output(["docker", "image", "inspect", args.image]))[0]
    guest = "arm64" if "APKSIM_JAVA=/usr/local/bin/java-arm" in image["Config"].get("Env", []) else image["Architecture"]
    abi = {"arm64": "arm64-v8a", "amd64": "x86_64"}[guest]
    print("image={} id={} guest={} demo={}".format(args.image, image["Id"], abi, DEMO.is_file()), flush=True)
    if args.doctor:
        return 0
    apk, plan = args.apk, args.plan
    if args.flutter_demo:
        apk, plan = DEMO, ROOT / "assets/flutter-demo.json"
    inputs = ["--self-test"]
    expected = {}
    if apk:
        apk, plan = apk.expanduser().resolve(), plan.expanduser().resolve()
        with ZipFile(str(apk)) as archive:
            names = archive.namelist()
            libs = {n.split("/")[1] for n in names if n.startswith("lib/") and n.endswith(".so")}
            if "AndroidManifest.xml" not in names or (libs and abi not in libs):
                parser.error("Expected an Android APK compatible with " + abi)
        steps = json.loads(plan.read_text(encoding="utf-8"))
        if not isinstance(steps, list) or not 1 <= len(steps) <= 500:
            parser.error("Expected a JSON array of 1-500 steps")
        expected = {"sha256": sha(apk), "plan_sha256": sha(plan)}
        inputs = [str(apk), str(plan)]
    os.umask(0o077)
    reports = args.reports.expanduser().resolve()
    reports.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=str(reports)))
    print("REPORT_DIR=" + str(out), flush=True)
    env = dict(os.environ, APKSIM_IMAGE=image["Id"], APKSIM_PROFILE=args.profile,
               APKSIM_FLUTTER_SOFTWARE=str(int(args.software or args.flutter_demo)),
               APKSIM_ONLINE=str(int(args.online)), APKSIM_WEB_DOMAINS=args.web_domains,
               FAILURE_SCREEN="1")
    rc = subprocess.call(["bash", str(ROOT / "scripts/test.sh")] + inputs + [str(out)], env=env)
    data = json.loads((out / "result.json").read_text(encoding="utf-8"))
    suite = ElementTree.parse(str(out / "junit.xml")).getroot()
    print("tests={tests} failures={failures} skipped={skipped} seconds={time}".format(**suite.attrib))
    for file in sorted(out.glob("*.png")):
        print(file)
    if rc or data.get("failure") or any(int(suite.get(k, 0)) for k in ("failures", "errors", "skipped")):
        return rc or 1
    if any(data.get(k) != v for k, v in expected.items()) or data.get("network") != args.online:
        raise ValueError("Report does not match APK, plan or network policy")
    if apk:
        if len(data["steps"]) != len(steps) or int(suite.get("tests")) != len(steps) + 1:
            raise ValueError("Incomplete report")
        for i, step in enumerate(steps, 1):
            suffix = {"flutterTree": "flutter.json", "flutterScreen": "app.png",
                      "screen": "app.png", "webScreen": "web.png"}.get(next(iter(step)))
            if suffix and not (out / ("%02d-%s" % (i, suffix))).stat().st_size:
                raise ValueError("Empty artifact at step %d" % i)
    (out / "image.txt").write_text(image["Id"] + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, BadZipFile, ElementTree.ParseError, subprocess.CalledProcessError) as exc:
        print("APKSim: " + str(exc), file=sys.stderr)
        sys.exit(2)
