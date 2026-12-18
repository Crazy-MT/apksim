#!/bin/bash
# Exercise the actual generated guest library, stdio transport and ANGLE host.
set -euo pipefail
cd "$(dirname "$0")/../../.."
sdk=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/.android/sdk}}
python3 scripts/mac-linux/angle/bridge.py "$PWD/work/mac-linux/AngleHost" \
  "$sdk/emulator/lib64/gles_angle" "$(command -v docker)" --rm -i \
  --network none --cap-drop ALL --security-opt no-new-privileges --platform linux/arm64 \
  -v "$PWD/work/mac-linux/libremote.so:/work/libremote.so:ro" --entrypoint python3 \
  ghcr.io/aglose/apksim@sha256:eee1c7927b26d4746f8ac247b56d5616050d37e9a1bc5d07f5c2796017d8204f -c '
import ctypes as c
gl = c.CDLL("/work/libremote.so")
gl.glFenceSync.restype = c.c_void_p
gl.glIsSync.restype = c.c_ubyte
for i in range(4):
    fence = c.c_void_p(gl.glFenceSync(0x9117, 0))  # GL_SYNC_GPU_COMMANDS_COMPLETE
    assert fence.value and gl.glIsSync(fence)
    gl.glWaitSync(fence, 0, c.c_uint64(-1))
    status = gl.glClientWaitSync(fence, 1, c.c_uint64(2_000_000_000))
    assert status in (0x911A, 0x911C), hex(status)
    length, value = c.c_int(), c.c_int()
    gl.glGetSynciv(fence, 0x9114, 1, c.byref(length), c.byref(value))
    assert length.value == 1 and value.value == 0x9119
    gl.glDeleteSync(fence)
    assert not gl.glIsSync(fence)
    assert gl.glGetError() == 0
print("PASS ANGLE fence creation, waits, status and deletion")

# Model Impeller switching between an upload pbuffer and a partially drawn
# window. Also migrate a surface to a previously idle context and back.
egl = c.CDLL("libEGL.so.1")
P = c.c_void_p
def attrs(*args):
    return (c.c_int*(len(args)+1))(*args, 0x3038)
for fn in ("eglGetDisplay", "eglCreateContext", "eglCreatePbufferSurface"):
    getattr(egl,fn).restype = P
d = P(egl.eglGetDisplay(None))
assert egl.eglInitialize(d,None,None)
cfg, n = P(), c.c_int()
assert egl.eglChooseConfig(d,attrs(0x3033,1,0x3040,4),c.byref(cfg),1,c.byref(n)) and n.value
def context():
    return P(egl.eglCreateContext(d,cfg,None,attrs(0x3098,3)))
def surface():
    return P(egl.eglCreatePbufferSurface(d,cfg,attrs(0x3057,8,0x3056,8)))
def bind(ctx,s):
    assert ctx and s and egl.eglMakeCurrent(d,s,s,ctx)
def clear(red,blue):
    gl.glClearColor(c.c_float(red),c.c_float(0),c.c_float(blue),c.c_float(1))
    gl.glClear(0x4000)
def pixel():
    result = (c.c_ubyte*4)()
    gl.glReadPixels(0,0,1,1,0x1908,0x1401,result)
    return tuple(result)
view, upload = context(), context()
a,b = surface(), surface()
for _ in range(8):
    bind(view,a)
    clear(1,0)
    bind(upload,b)
    clear(0,1)
    bind(view,a)
    assert pixel() == (255,0,0,255)
    bind(upload,b)
    assert pixel() == (0,0,255,255)
bind(upload,a)
clear(0,1)
bind(view,a)
assert pixel() == (0,0,255,255)
print("PASS ANGLE alternating contexts and surface migration")
'
