"""Verify both renderers and a tap with an ARM64 APK built from tests/flutter/main.dart."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from PIL import Image


def drive(*commands):
    subprocess.run(["docker", "exec", name, "drive.py", "7451", *commands],
                   timeout=8, check=True, stdout=subprocess.DEVNULL)


def colors():
    drive("shot /tmp/angle-test.png")
    data = subprocess.check_output(["docker", "exec", name, "cat", "/tmp/angle-test.png"], timeout=5)
    with Image.open(io.BytesIO(data)) as image:
        top, bottom = [image.getpixel((image.width // 5, image.height * row // 4))[:3] for row in (1, 3)]
        assert bottom[2] > 220 and bottom[0] < 40, bottom
        print("top", top, "bottom", bottom)
        if top[0] > 220 and top[1] < 90:
            return "red"
        if top[1] > 170 and top[0] < 40:
            return "green"
        raise AssertionError(top)


name = "angle-check-" + uuid.uuid4().hex
env = dict(os.environ, APKSIM_ANGLE="1", APKSIM_GPU="1", APKSIM_ONLINE="0",
           APKSIM_CONTAINER=name, APKSIM_VOLUME=name+"-data")
with tempfile.TemporaryDirectory() as directory:
    log = Path(directory) / "run.log"
    with log.open("w") as output:
        proc = subprocess.Popen([str(Path(__file__).resolve().parents[1] / "run.sh"), sys.argv[1]],
                                env=env, stdout=output, stderr=output)
    try:
        for _ in range(180):
            text = log.read_text(errors="replace")
            if "draws before first readback" in text or proc.poll() is not None:
                break
            time.sleep(.25)
        assert "draws before first readback" in text, text[-1200:]
        assert any("GLES renderer:" in line and "Metal" in line for line in text.splitlines())
        drive("wait 500")
        start = colors()
        drive("tap 185 225", "wait 700")
        assert start != colors()
        assert "APKSim display: Metal completed" in log.read_text(errors="replace")
        print("PASS Flutter GLES → ANGLE Metal → APKSim → Metal display")
    finally:
        if proc.poll() is None:
            subprocess.run(["docker", "exec", name, "drive.py", "7451", "quit"], timeout=8)
        proc.wait(timeout=12)
        subprocess.run(["docker", "volume", "rm", name+"-data"], stdout=subprocess.DEVNULL)
    assert proc.returncode == 0
