"""Read-only APK inspection and local Docker image selection (Python 3.6+)."""
import hashlib
import json
import os
import re
import zlib
import subprocess
from zipfile import ZipFile, BadZipFile

ABI = {"arm64": "arm64-v8a", "amd64": "x86_64"}
TAGS = ("native", "flutter-p0", "x86-ci", "local", "arm-on-x86", "arm-ci")


class Issue(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def inspect_apk(path):
    libs, bad = {}, set()
    try:
        with ZipFile(str(path)) as z:
            names = set(z.namelist())
            if len(names) != len(z.infolist()):
                raise Issue("invalid_apk", "Duplicate ZIP entry")
            if "AndroidManifest.xml" not in names:
                raise Issue("invalid_apk", "Missing AndroidManifest.xml. Supply a single installable APK.")
            with z.open("AndroidManifest.xml") as f:
                header = f.read(8)
                size = z.getinfo("AndroidManifest.xml").file_size
                if (size <= 8 or header[:4] != b"\x03\x00\x08\x00"
                        or int.from_bytes(header[4:], "little") != size):
                    raise Issue("invalid_apk", "Expected a compiled Android manifest")
            for name in names:
                match = re.fullmatch(r"lib/([^/]+)/([^/]+\.so)", name)
                if not match:
                    continue
                arch, filename = match.groups()
                libs.setdefault(arch, set()).add(filename)
                if arch in ABI.values():
                    with z.open(name) as f:
                        head = f.read(64)
                    machine = {"arm64-v8a": 183, "x86_64": 62}[arch]
                    if (len(head) != 64 or head[:6] != b"\x7fELF\x02\x01"
                            or int.from_bytes(head[18:20], "little") != machine):
                        bad.add(arch)
    except (zlib.error, BadZipFile, RuntimeError, EOFError, NotImplementedError):
        raise Issue("invalid_apk", "Unreadable or unsupported APK archive")
    flutter = any("libflutter.so" in files for files in libs.values()) or any(
        n.startswith("assets/flutter_assets/") for n in names)
    warnings = []
    if "classes.dex" not in names:
        warnings.append("No classes.dex. Check whether this APK needs other splits.")
    if bad:
        warnings.append("Invalid ELF header or machine type for " + ", ".join(sorted(bad)))
    if flutter:
        for arch, files in libs.items():
            if "libflutter.so" not in files:
                bad.add(arch)
                warnings.append("Flutter engine missing for " + arch)
    usable = [a for a in ABI.values() if not libs or a in libs and a not in bad]
    union = set().union(*(libs[a] for a in usable if a in libs))
    missing = {a: sorted(union - libs.get(a, set())) for a in usable}
    if any(missing.values()):
        warnings.append("Library sets differ across ABIs. Some libraries may be optional.")
    return dict(sha256=sha(path), bytes=path.stat().st_size, flutter=flutter,
                libraries={a: len(v) for a, v in sorted(libs.items())},
                usable_abis=usable, missing_vs_union=missing, warnings=warnings)


def inventory(explicit=None):
    tags = [explicit] if explicit else os.getenv("APKSIM_IMAGES", "").split() or [
        "apksim-e2e:" + t for t in TAGS]
    if any(tag.startswith("-") for tag in tags):
        raise Issue("invalid_image", "Invalid image reference")
    try:
        host = subprocess.check_output(["docker", "version", "--format", "{{.Server.Arch}}"],
                                       timeout=20, stderr=subprocess.DEVNULL).decode().strip()
        # Docker returns the images it found even when some optional tags are missing.
        proc = subprocess.run(["docker", "image", "inspect"] + tags, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=20)
        images = json.loads(proc.stdout.decode() or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Issue("docker_unavailable", "Check Docker access and daemon status")
    choices = []
    for tag in tags:
        for image in images:
            if not explicit and tag not in (image.get("RepoTags") or []):
                continue
            if image["Os"] != "linux" or image["Architecture"] != host or host not in ABI:
                continue
            config = image["Config"]
            qemu = host == "amd64" and "APKSIM_JAVA=/usr/local/bin/java-arm" in (config.get("Env") or [])
            choices.append(dict(image=tag, id=image["Id"], mode="qemu-arm64" if qemu else "native",
                                abi="arm64-v8a" if qemu else ABI[host]))
            break
    return host, choices


def require_abi(apk):
    if not apk["usable_abis"]:
        raise Issue("unsupported_abi", "No usable 64-bit ABI. Check ELF headers and Flutter engine packaging.")


def select(apk, choices, mode):
    candidates = [c for c in choices if mode == "auto" or c["mode"] == mode]
    if apk:
        require_abi(apk)
        candidates = [c for c in candidates if c["abi"] in apk["usable_abis"]]
    if not candidates:
        raise Issue("no_matching_image", "No compatible local image. Check --mode, --image and installed ABIs.")
    # Prefer a strict superset of libraries over an incomplete native build.
    # Incomparable sets and pure Java APKs keep native priority.
    def rank(c):
        gaps = apk["missing_vs_union"] if apk else {}
        incomplete = any(set(gaps.get(x["abi"], [])) < set(gaps.get(c["abi"], [])) for x in candidates)
        return incomplete, c["mode"] != "native"
    best = min(candidates, key=rank)
    why = "explicit mode" if mode != "auto" else "only compatible image"
    if mode == "auto" and len(candidates) > 1:
        if any(rank(c)[0] for c in candidates):
            why = "strictly more bundled libraries"
        elif len({c["mode"] for c in candidates}) > 1:
            why = "native preferred without a more complete alternative"
        else:
            why = "first compatible image in priority order"
    return dict(best, reason=why)
