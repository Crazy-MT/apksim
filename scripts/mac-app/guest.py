import os
import socket
import subprocess
import threading
import time
import zipfile


def channel(port):
    sock = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
    sock.connect((socket.VMADDR_CID_HOST, port))
    return sock


def pump(src, dst):
    while data := src.recv(131072):
        dst.sendall(data)
    dst.shutdown(socket.SHUT_WR)


def graphics():
    with socket.socket(socket.AF_UNIX) as local:
        while True:
            try:
                local.connect('/tmp/apksim-angle.sock')
                break
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(.02)
        with channel(7453) as remote:
            threading.Thread(target=pump, args=(remote, local), daemon=True).start()
            pump(local, remote)



with zipfile.ZipFile('/work/live.apk') as apk:
    abis = {p.split('/')[1] for p in apk.namelist() if p.startswith('lib/') and p.endswith('.so') and p.count('/') == 2}
    if 'arm64-v8a' not in abis:
        for abi in ('armeabi-v7a', 'armeabi'):
            if abi in abis:
                os.environ['APKSIM_ARM32'] = abi
                break
os.environ['JAVA_TOOL_OPTIONS'] = '-javaagent:/work/loader.jar'

if os.environ['APKSIM_ANGLE'] == '1':
    threading.Thread(target=graphics, daemon=True).start()
with channel(7452) as display:
    subprocess.run(['python3', '/work/relay.py'], stdin=display, stdout=display,
                   cwd='/opt/apksim', check=True)
