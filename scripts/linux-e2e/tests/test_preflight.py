"""Host-side regression checks. No Docker daemon, Android SDK or network required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[3] / "skills/apksim/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True
from preflight import Issue, inspect_apk, select
from diagnostics import analyze, summarize

ARM, X86 = "arm64-v8a", "x86_64"
IMAGES = [dict(abi=ARM, mode="qemu-arm64"), dict(abi=X86, mode="native")]


class Preflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "app.apk"

    def apk(self, libs):
        with ZipFile(str(self.path), "w") as z:
            z.writestr("AndroidManifest.xml", b"\x03\0\x08\0\x0c\0\0\0test")
            z.writestr("classes.dex", b"")
            for abi, names in libs.items():
                for name in names:
                    head = bytearray(64)
                    head[:6] = b"\x7fELF\x02\x01"
                    head[18] = 183 if abi == ARM else 62
                    z.writestr("lib/%s/lib%s.so" % (abi, name), head)
        return inspect_apk(self.path)

    def test_native(self):
        for libs in ({}, {ARM: ["a"], X86: ["a"]}, {ARM: ["a", "b"], X86: ["c"]}):
            self.assertEqual(select(self.apk(libs), IMAGES, "auto")["abi"], X86)

    def test_strict_superset_and_override(self):
        apk = self.apk({ARM: ["flutter", "jni"], X86: ["flutter"]})
        self.assertEqual(apk["missing_vs_union"][X86], ["libjni.so"])
        self.assertEqual(select(apk, IMAGES, "auto")["abi"], ARM)
        self.assertEqual(select(apk, IMAGES, "native")["abi"], X86)

    def test_missing_flutter_engine(self):
        apk = self.apk({ARM: ["flutter"], X86: ["jni"]})
        self.assertEqual(apk["usable_abis"], [ARM])
        with self.assertRaises(Issue) as raised:
            select(apk, IMAGES, "native")
        self.assertEqual(raised.exception.code, "no_matching_image")

    def test_bad_elf(self):
        self.apk({ARM: ["ok"]})
        with ZipFile(str(self.path), "a") as z:
            z.writestr("lib/x86_64/libother.so", b"invalid")
        self.assertEqual(inspect_apk(self.path)["usable_abis"], [ARM])

    def test_block_before_docker(self):
        self.apk({"armeabi-v7a": ["jni"]})
        for case in ("unsupported_abi", "invalid_apk"):
            if case == "invalid_apk":
                self.path.write_bytes(b"not a zip")
            out = self.path.parent / case
            rc = subprocess.call([sys.executable, str(SCRIPTS / "run.py"), "--preflight",
                                  "--apk", str(self.path), "--output", str(out)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(rc, 2)
            self.assertEqual(json.loads((out / "diagnosis.json").read_text())["category"], case)
            self.assertEqual(ElementTree.parse(str(out / "junit.xml")).getroot().get("failures"), "1")
            self.assertFalse(json.loads((out / "preflight.json").read_text())["compatible"])


class Diagnosis(unittest.TestCase):
    def test_allowlist(self):
        result = analyze("FATAL EXCEPTION: main\njava.lang.IllegalStateException: PRIVATE_TOKEN\n"
                         "  at dev.example.Screen.start(Screen.java:27)\n[apksim] exit 10:", {})
        self.assertEqual(result["category"], "java_crash")
        self.assertEqual(result["frames"], ["dev.example.Screen.start"])
        self.assertNotIn("PRIVATE_TOKEN", json.dumps(result))

    def test_categories(self):
        for text, category in (("[apksim] exit 11:", "anr"),
                               ("FATAL ERROR in native method: No matching method", "jni"),
                               ("FATAL EXCEPTION: main\njava.lang.UnsatisfiedLinkError", "jni"),
                               ("SIGSEGV libapp.so", "native_crash"),
                               ("[apksim] exit 250:", "engine_exit")):
            self.assertEqual(analyze(text, {})["category"], category)
        self.assertEqual(analyze("", {"OOMKilled": True})["category"], "memory")
        self.assertNotIn("category", analyze("caught java.lang.UnsatisfiedLinkError", {}))

    def test_timeout_vs_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            failure = dict(step="visible", index=4, reason="TimeoutError")
            self.assertEqual(summarize(Path(tmp), failure, {})["category"], "timeout")
            self.assertEqual(summarize(Path(tmp), failure, {"category": "anr"})["category"], "anr")


if __name__ == "__main__":
    unittest.main()
