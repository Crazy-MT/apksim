"""Run ANGLE on the Mac. A second Docker stdio stream carries GLES only."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# This code runs inside the same container as APKSim. No network or published ports.
CONNECT = """
import os,socket,threading,time
s=socket.socket(socket.AF_UNIX)
while True:
    try:
        s.connect('/tmp/apksim-angle.sock')
        break
    except (FileNotFoundError,ConnectionRefusedError):
        time.sleep(.05)
def copy(src,dst):
    try:
        while data:=os.read(src,262144):
            while data:
                data=data[os.write(dst,data):]
    finally:
        os._exit(0)
threading.Thread(target=copy,args=(0,s.fileno()),daemon=True).start()
copy(s.fileno(),1)
"""

def main():
    host, angle, docker, *args = sys.argv[1:]
    with tempfile.TemporaryDirectory() as temp:
        cid = Path(temp) / "id"
        app = subprocess.Popen([docker, "run", "--cidfile", str(cid), *args])
        transport = renderer = None
        try:
            while app.poll() is None:
                if cid.exists() and len(cid.read_text().strip()) == 64:
                    container = cid.read_text().strip()
                    status = subprocess.run([docker, "inspect", "--format", "{{.State.Running}}", container],
                                            capture_output=True)
                    if status.stdout.strip() == b"true":
                        break
                time.sleep(.1)
            if app.poll() is not None:
                return app.returncode
            transport = subprocess.Popen([docker, "exec", "-i", container, "python3", "-c", CONNECT],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            renderer = subprocess.Popen([host, angle], stdin=transport.stdout, stdout=transport.stdin)
            transport.stdin.close()
            transport.stdout.close()
            while app.poll() is None:
                if renderer.poll() not in (None, 0):
                    print("APKSim ANGLE stopped. Restart with APKSIM_ANGLE=0.", file=sys.stderr)
                    return renderer.returncode
                time.sleep(.15)
            return app.wait()
        finally:
            for child in (renderer, transport, app):
                if child and child.poll() is None:
                    child.terminate()
                    child.wait()

if __name__ == "__main__":
    sys.exit(main())
