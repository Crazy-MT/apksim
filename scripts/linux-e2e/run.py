"""Run one trusted APK in an ephemeral Linux container. No host display or adb."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image
from web import Browser, pack

# Only the optional cross-ABI image installs the ARM64 JVM and this wrapper.
ARM_ON_X86 = platform.machine() == "x86_64" and os.getenv("APKSIM_JAVA") == "/usr/local/bin/java-arm"
GUEST = "aarch64" if ARM_ON_X86 else platform.machine()

APK = Path("/input/app.apk")
OUT = Path("/reports")
FLUTTER = {"flutterVisible", "flutterTap", "flutterFill", "flutterScroll", "flutterTree", "flutterScreen"}
OPS = FLUTTER | {"activity", "visible", "tapNode", "tap", "type", "back", "swipe", "pixel", "screen",
       "webVisible", "webClick", "webText", "webScreen", "wait"}
CHECKS = {"flutterVisible", "activity", "visible", "pixel", "webVisible", "webText"}


class Failure(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Failure(message)


def inspect_apk():
    arch = GUEST
    abi = {"aarch64": "arm64-v8a", "x86_64": "x86_64"}.get(arch)
    require(abi, "Unsupported runner architecture")
    with ZipFile(APK) as z:
        names = z.namelist()
        require("AndroidManifest.xml" in names, "Missing manifest")
        libs = {n.split("/")[1] for n in names if n.startswith("lib/") and n.endswith(".so")}
    require(not libs or abi in libs, "APK native libraries do not match runner " + abi)
    with APK.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def matches(node, selector):
    if node.get("visibility") in {"invisible", "gone"} or node.get("alpha") == 0:
        return
    if node.get("placed") is False or node.get("attached") is False:
        return
    if all(node.get(k) == v for k, v in selector.items()):
        l, t, r, b = node["bounds"]
        if r > l and b > t:
            yield ((l + r) // 2, (t + b) // 2)
    for child in node.get("children", []):
        yield from matches(child, selector)


class Session:
    def __init__(self):
        self.before_flutter_action = None
        self.proc = self.writer = self.web = None
        self.device = {"lite": "1.25", "fast": "1.5", "hd": "2"}[os.getenv("APKSIM_PROFILE", "lite")]

    async def start(self, web):
        env = os.environ.copy()
        if web:
            self.web = Browser(os.getenv("APKSIM_ONLINE") == "1", os.getenv("APKSIM_WEB_DOMAINS", ""))
            env["APKSIM_WEB_PORT"] = await self.web.start()
        options = ["--anr-timeout", "150"] if ARM_ON_X86 else []
        with open("/tmp/engine.log", "wb") as log:
            self.proc = await asyncio.create_subprocess_exec(
                "apksim", "--headless", *options, "--locale", "zh-CN", "--device", "384x832@" + self.device,
                "--control", "7451", str(APK), env=env, stdin=asyncio.subprocess.DEVNULL,
                stdout=log, stderr=log)
        while True:
            require(self.proc.returncode is None, f"APKSim exited during startup ({self.proc.returncode})")
            try:
                self.reader, self.writer = await asyncio.open_connection("127.0.0.1", 7451, limit=4194304)
                break
            except ConnectionRefusedError:
                await asyncio.sleep(.1)
        require(await self.command("ping") == "pong", "Control unavailable")

    async def command(self, text):
        self.writer.write((text + "\n").encode())
        await self.writer.drain()
        line = await self.reader.readline()
        require(line, "APKSim stopped responding or exited")
        reply = line.decode().strip()
        require(not reply.startswith("error"), "Control command failed: " + text.split()[0])
        return reply

    async def stop(self):
        if self.writer:
            self.writer.close()
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), 3)
            except asyncio.TimeoutError:
                self.proc.kill()
                await self.proc.wait()
        if self.web:
            await self.web.close()

    async def shot(self, name):
        require(await self.command("shot " + str(name)) == "ok", "Screenshot unavailable")
        with Image.open(name) as image:
            return image.convert("RGB")

    async def flutter_step(self, op, value, index):
        if op == "flutterScreen":
            require(value is True, "Expected flutterScreen: true")
            # Semantics may update before the raster thread publishes the corresponding pixels.
            # Require a new surface frame after an action, then allow short animations to settle.
            baseline = self.before_flutter_action
            while True:
                frame = int(await self.command("flutter frames"))
                if frame > (baseline if baseline is not None else 0):
                    break
                await asyncio.sleep(.15)
            # A render already in flight can belong to an older semantic state.
            # Drain queued frames even if the first one predates the assertion.
            quiet = 2.5 if ARM_ON_X86 else .4
            end = time.monotonic() + (8 if ARM_ON_X86 else 2)
            stable = time.monotonic()
            while time.monotonic() < end:
                await asyncio.sleep(.2)
                current = int(await self.command("flutter frames"))
                if current != frame:
                    stable = time.monotonic()
                    frame = current
                elif time.monotonic() - stable >= quiet:
                    break
            await self.shot(OUT / f"{index:02}-app.png")
            return
        if op == "flutterTree":
            require(value is True, "Expected flutterTree: true")
            while True:
                nodes = json.loads(await self.command("flutter tree"))
                if nodes:
                    (OUT / f"{index:02}-flutter.json").write_text(
                        json.dumps(nodes, ensure_ascii=False, indent=2), encoding="utf-8")
                    return
                await asyncio.sleep(.15)

        require(isinstance(value, dict), "Expected Flutter selector")
        action = op.removeprefix("flutter").lower()
        request = {"selector": value}
        if op == "flutterFill":
            require(set(value) == {"selector", "value"} and isinstance(value["value"], str)
                    and len(value["value"]) <= 1024, "Expected flutterFill selector and value")
            request = dict(value)
        elif op == "flutterScroll":
            require(set(value) == {"selector", "direction"} and value["direction"] in ("forward", "backward"),
                    "Expected flutterScroll selector and direction")
            request = {"selector": value["selector"]}
            action = value["direction"]
        selector = request["selector"]
        strings = {"text", "label", "hint", "identifier", "class"}
        flags = {"enabled", "editable", "clickable", "scrollable", "checked"}
        require(isinstance(selector, dict) and selector and all(
            (k in strings and isinstance(v, str) and v) or (k in flags and type(v) is bool)
            for k, v in selector.items()), "Invalid Flutter selector")
        while True:
            if op != "flutterVisible":
                self.before_flutter_action = int(await self.command("flutter frames"))
            result = await self.command("flutter " + action + " " + pack(json.dumps(request)))
            if result == "ok":
                return
            if result.startswith("focus ") and op == "flutterFill" and "focus" not in request:
                request["focus"] = result.split()[1]
            elif result != "pending":
                reason = result if result in {"ambiguous", "disabled", "unsupported", "changed", "rejected"} else "invalid response"
                raise Failure("Flutter " + action + ": " + reason)
            await asyncio.sleep(.15)

    async def step(self, op, value, index):
        if op in FLUTTER:
            return await self.flutter_step(op, value, index)
        if op == "type":
            require(isinstance(value, str) and 0 < len(value) < 1024, "Invalid input text")
            await self.command("type64 " + pack(value))
            return
        if op == "wait":
            require(type(value) is int and 0 <= value <= 10000, "Expected wait in milliseconds")
            await asyncio.sleep(value / 1000)
            return
        if op == "screen":
            require(value is True, "Expected screen: true")
            await self.shot(OUT / f"{index:02}-app.png")
            return
        if op in {"swipe", "tap", "back"}:
            if op == "back":
                require(value is True, "Expected back: true")
                args = []
            else:
                require(isinstance(value, list) and len(value) == (2 if op == "tap" else 5)
                        and all(type(i) is int and 0 <= i <= 10000 for i in value), "Invalid gesture")
                args = value
            await self.command(" ".join([op, *map(str, args)]))
            return
        while True:
            require(self.proc.returncode is None, "App exited")
            if self.web and self.web.errors:
                raise Failure("WebView bridge failed: " + self.web.errors[0])
            if op == "activity":
                if await self.command("activity") == value:
                    return
            elif op in {"visible", "tapNode"}:
                require(isinstance(value, dict) and value and set(value) <= {"resId", "class", "text", "desc"}
                        and all(isinstance(v, str) and v for v in value.values()), "Invalid node selector")
                await self.command("ui tree /tmp/tree.json")
                tree = json.loads(Path("/tmp/tree.json").read_text())
                hits = [point for window in tree["windows"] if window.get("focused")
                        for point in matches(window, value)]
                if hits:
                    if op == "tapNode":
                        require(len(hits) == 1, "Ambiguous tap target")
                        await self.command("tap %d %d" % hits[0])
                    return
            elif op == "pixel":
                x, y, r, g, b, tol = value
                require(all(type(n) is int and 0 <= n <= 255 for n in (r, g, b, tol))
                        and x >= 0 and y >= 0, "Invalid pixel assertion")
                image = await self.shot("/tmp/check.png")
                if max(abs(a-c) for a, c in zip(image.getpixel((x, y)), (r, g, b))) <= tol:
                    return
            elif op.startswith("web"):
                peers = self.web.visible()
                if peers:
                    page = peers[-1].page
                    if op == "webScreen":
                        require(value is True, "Expected webScreen: true")
                        await page.screenshot(path=OUT / f"{index:02}-web.png")
                        return
                    target = page.get_by_text(value, exact=True) if op == "webText" else page.locator(value)
                    if await target.is_visible():
                        if op == "webClick":
                            await target.click()
                        return
            await asyncio.sleep(.15)


async def run():
    start = time.monotonic()
    suite = ET.Element("testsuite", name="APKSim")
    meta = {"arch": GUEST, "network": os.getenv("APKSIM_ONLINE") == "1", "steps": []}
    if os.getenv("APKSIM_FLUTTER_SOFTWARE") == "1":
        meta["flutter_software_requested"] = True
    if ARM_ON_X86:
        meta.update(host=platform.machine(), emulator="qemu-user")
    session = None
    steps = []
    index, op = 0, "launch"
    case = ET.SubElement(suite, "testcase", name=op, classname="APKSim")
    failed = False
    since = start
    try:
        meta["sha256"] = inspect_apk()
        steps = json.loads(Path("/input/plan.json").read_text())
        require(isinstance(steps, list) and 1 <= len(steps) <= 500, "Expected 1-500 steps")
        require(all(isinstance(s, dict) and len(s) == 1 and set(s) <= OPS for s in steps),
                "Unknown or malformed step")
        names = [next(iter(s)) for s in steps]
        last_action = max((i for i, n in enumerate(names) if n in
                           {"tap", "tapNode", "type", "swipe", "back", "webClick", "flutterTap", "flutterFill", "flutterScroll"}), default=-1)
        require(any(n in CHECKS for n in names[last_action + 1:]), "Missing final assertion")
        session = Session()
        meta["density"] = session.device
        meta["plan_sha256"] = hashlib.sha256(Path("/input/plan.json").read_bytes()).hexdigest()
        await asyncio.wait_for(session.start(any(n.startswith("web") for n in names)), 300 if ARM_ON_X86 else 60)
        case.set("time", "%.3f" % (time.monotonic() - since))
        for index, item in enumerate(steps, 1):
            op, value = next(iter(item.items()))
            since = time.monotonic()
            case = ET.SubElement(suite, "testcase", name=f"{index:03} {op}", classname="APKSim")
            async with asyncio.timeout(165 if ARM_ON_X86 else 15):
                await session.step(op, value, index)
                require(await session.command("ping") == "pong", "Lost control connection")
                if session.web and session.web.errors:
                    raise Failure("WebView bridge failed: " + session.web.errors[0])
            case.set("time", "%.3f" % (time.monotonic() - since))
            meta["steps"].append({"step": op, "seconds": float(case.get("time"))})
            print("PASS", index, op, flush=True)
    except Exception as exc:
        failed = True
        reason = str(exc) if isinstance(exc, Failure) else type(exc).__name__
        print("FAIL", index, op, reason, flush=True)
        case.set("time", "%.3f" % (time.monotonic() - since))
        ET.SubElement(case, "failure", message=reason)
        meta["failure"] = {"index": index, "step": op, "reason": reason}
        if index and os.getenv("FAILURE_SCREEN") == "1":
            try:
                await asyncio.wait_for(session.shot(OUT / "failure.png"), 3)
            except Exception:
                pass
        if index:
            for i in range(index + 1, len(steps) + 1):
                ET.SubElement(ET.SubElement(suite, "testcase", name=f"{i:03} {next(iter(steps[i-1]))}",
                                            classname="APKSim"), "skipped")
    finally:
        # GitLab deduplicates identical test names across suites in the same job.
        identity = "APKSim." + meta.get("sha256", "preflight")[:12]
        suite.set("name", identity)
        for test in suite:
            test.set("classname", identity)
            test.set("name", identity + " " + test.get("name"))
        suite.attrib.update(tests=str(len(suite)), failures=str(int(failed)),
                            skipped=str(len(suite.findall("testcase/skipped"))),
                            time="%.3f" % (time.monotonic() - start))
        ET.ElementTree(suite).write(OUT / "junit.xml", encoding="utf-8", xml_declaration=True)
        (OUT / "result.json").write_text(json.dumps(meta, indent=2))
        if session:
            await session.stop()
    return int(failed)


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
