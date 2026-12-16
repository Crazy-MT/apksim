"""Run the headless APKSim engine. JPEG frames, web views and local input use stdio."""
import os,socket,subprocess,sys,threading,time,struct
# Skia reads Android's font list from /system/etc and resolves the file
# names relative to ANDROID_ROOT. Only create links inside this container.
fonts = "/opt/apksim/work/runtime/fonts"
if os.path.isfile(fonts + "/fonts.xml"):
    os.makedirs("/system/etc", exist_ok=True)
    for src, dest in [(fonts, "/system/fonts"), (fonts + "/fonts.xml", "/system/etc/fonts.xml")]:
        if not os.path.lexists(dest):
            os.symlink(src, dest)
    os.environ["ANDROID_ROOT"] = "/system"
# dart:io expects the Android trust directory. Use the image's CA store
# without replacing a provisioned Android store or disabling TLS validation.
trust = "/system/etc/security/cacerts"
if os.path.isfile("/etc/ssl/certs/ca-certificates.crt") and not os.path.lexists(trust):
    os.makedirs(os.path.dirname(trust), exist_ok=True)
    os.symlink("/etc/ssl/certs", trust)
# Web messages use the high bit of the frame length and a per-view channel.
# No host port, shared browser profile or persistent page logs.
out_lock=threading.Lock()
peers={}
def packet(data,web=False):
    with out_lock:
        sys.stdout.buffer.write(struct.pack(">I",len(data)|(0x80000000 if web else 0))+data)
        sys.stdout.buffer.flush()

def web_client(c,tag):
    with c:
        try:
            with c.makefile('rb') as f:
                while True:
                    line=f.readline(4194306)
                    if not line.endswith(b'\n'): break
                    packet(tag+b' '+line[:-1],True)
        finally:
            peers.pop(tag,None)
            packet(tag+b' close',True)

def web_accept(listener):
    i=0
    while True:
        c,_=listener.accept()
        if len(peers)>=8:
            c.close()
            continue
        i+=1
        tag=str(i).encode()
        peers[tag]=c
        threading.Thread(target=web_client,args=(c,tag),daemon=True).start()

if os.environ.get('APKSIM_MAC_WEB')=='1':
    listener=socket.socket()
    listener.bind(('127.0.0.1',0))
    listener.listen(8)
    os.environ['APKSIM_WEB_PORT']=str(listener.getsockname()[1])
    threading.Thread(target=web_accept,args=(listener,),daemon=True).start()
density, quality = {"hd": ("2", 100), "fast": ("1.5", 93), "lite": ("1.25", 93)}[
    os.environ.get("APKSIM_PROFILE", "hd")]
app=subprocess.Popen(["apksim","--headless","--locale","zh-CN","--device","384x832@" + density,"--control","7451","/work/live.apk"],stdin=subprocess.DEVNULL,stdout=sys.stderr)
def connect():
    for _ in range(450):
        if app.poll() is not None: sys.exit(app.returncode)
        try:
            c=socket.create_connection(("127.0.0.1",7451),timeout=1)
            c.settimeout(None)
            return c
        except OSError: time.sleep(.08)
    raise TimeoutError("APKSim did not start")
stream=connect()
control=connect()
def input_loop():
    with control.makefile('rb') as f, os.fdopen(os.dup(0), 'rb', buffering=0) as raw:
        for line in raw:
            if line.startswith(b'web '):
                _,tag,payload=line.split(b' ',2)
                conn=peers.get(tag)
                if conn:
                    try: conn.sendall(payload)
                    except OSError: pass
                continue
            if line.split(b' ',1)[0].strip() not in (b"tap",b"swipe",b"key",b"type",b"back",b"wheel"): continue
            control.sendall(line)
            if not f.readline(): break
    try: control.sendall(b'quit\n')
    except OSError: pass
    try: app.wait(timeout=4)
    except subprocess.TimeoutExpired: app.terminate()
threading.Thread(target=input_loop,daemon=True).start()
stream.sendall(f"stream {quality} bars\n".encode("ascii"))
with stream.makefile('rb') as f:
    first=f.readline()
    while True:
        h=f.read(4)
        if len(h)!=4: break
        size=struct.unpack('>I',h)[0]
        if not 20<size<=16777216: raise ValueError("frame size")
        data=f.read(size)
        if len(data)!=size: break
        packet(data)
rc = app.wait(timeout=6)
sys.exit(128 - rc if rc < 0 else rc)
