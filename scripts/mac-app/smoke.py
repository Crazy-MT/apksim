"""Smoke-test a packaged app with the Flutter submit or desktop compatibility probe and no host tools on PATH."""
import os
from pathlib import Path
import select
import subprocess
import sys
import time

app, apk, output = map(Path, sys.argv[1:4])
compat = sys.argv[4:] == ['--compat']
output.mkdir(parents=True, exist_ok=False)
env = {'HOME': os.environ['HOME'], 'PATH': '/nonexistent', 'TMPDIR': os.environ['TMPDIR']}
runner = app.resolve() / 'Contents/MacOS/Runner'
deadline = time.monotonic() + 60


def receive(n):
    data = bytearray()
    while len(data) < n:
        if not select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError('Missing frame')
        block = os.read(proc.stdout.fileno(), n - len(data))
        if not block:
            raise EOFError('Runner stopped')
        data.extend(block)
    return data


with (output / 'runner.log').open('wb') as log:
    proc = subprocess.Popen([runner, apk.resolve(), 'APKSIM_MAC_WEB=1'], env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
    try:
        for index in range(1, 30):
            n = int.from_bytes(receive(4), 'big')
            if not 20 < n <= 16777216:
                raise ValueError(n)
            jpg = receive(n)[20:]
            if not jpg.startswith(b'\xff\xd8') or not jpg.endswith(b'\xff\xd9'):
                raise ValueError('Invalid JPEG')
            if compat:
                if 'DESKTOP_BINDER_OK' in (output / 'runner.log').read_text(errors='replace'):
                    break
                continue
            if index == 3:
                (output / 'before.jpg').write_bytes(jpg)
                proc.stdin.write(b'tap 380 490\n')
                proc.stdin.flush()
        (output / 'after.jpg').write_bytes(jpg)
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
            raise
if proc.returncode:
    raise SystemExit(proc.returncode)
text = (output / 'runner.log').read_text(errors='replace')
if compat:
    for marker in ('ART_PROCESS_OK', 'JNI_OK ', 'DESKTOP_PROBE_OK', 'DESKTOP_RECEIVER_OK', 'DESKTOP_BINDER_OK'):
        if marker not in text:
            raise RuntimeError(marker)
    print('PASS desktop runtime checks, lazy broadcast delivery, JPEG and clean exit')
    sys.exit(0)
for expected in ('GLES renderer: ANGLE', 'Metal Renderer', 'draws before first readback', 'tap 380 490'):
    if expected not in text:
        raise RuntimeError(expected)
print('PASS 29 JPEG frames, tap, guest Metal rendering, clean exit. Inspect before/after text.')
