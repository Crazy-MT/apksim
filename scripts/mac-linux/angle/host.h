#include "common.h"
#include <EGL/egl.h>
#include <compression.h>
#include <pthread.h>
static void *gles, *egl;
static EGLDisplay display;
static EGLConfig config;
static EGLContext contexts[32], shared;
static EGLSurface surfaces[256];
static unsigned widths[256], heights[256], boundBy[256]; // context + 1, zero if free
static _Thread_local unsigned currentSurf=256;
static int unpack[32], debug;
#define EGL(fn) ((__typeof__(&fn))dlsym(egl,#fn))
#define GL(fn) ((__typeof__(&fn))dlsym(gles,#fn))
static void initialize(const char *path) {
    char file[4096];
    snprintf(file,sizeof file,"%s/libGLESv2.dylib",path);
    gles=dlopen(file,RTLD_NOW|RTLD_LOCAL);
    snprintf(file,sizeof file,"%s/libEGL.dylib",path);
    egl=dlopen(file,RTLD_NOW|RTLD_LOCAL);
    require(gles && egl);
    // EGL_PLATFORM_ANGLE_ANGLE, EGL_PLATFORM_ANGLE_TYPE_METAL_ANGLE
    const EGLAttrib backend[]={0x3203,0x3489,EGL_NONE};
    display=EGL(eglGetPlatformDisplay)(0x3202,NULL,backend);
    require(display && EGL(eglInitialize)(display,NULL,NULL));
    const EGLint attrs[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,
        EGL_STENCIL_SIZE,8,EGL_DEPTH_SIZE,24,EGL_NONE};
    EGLint n=0;
    require(EGL(eglChooseConfig)(display,attrs,&config,1,&n) && n==1);
    debug=getenv("APKSIM_ANGLE_DEBUG")!=NULL;
}
static void activate(Command *cmd) {
    unsigned c=cmd->context, s=cmd->surface, w=cmd->width,h=cmd->height;
    require(c<32 && s<256 && w && h && w<=4096 && h<=4096 && w*h<=4194304);
    if (contexts[c] && surfaces[s] && currentSurf==s && widths[s]==w && heights[s]==h) return;
    if (!contexts[c]) {
        // EGL_CONTEXT_CLIENT_ARRAYS_ENABLED_ANGLE = false. Vertex and index
        // addresses are only offsets into GL buffers, never client pointers.
        const EGLint attrs[]={EGL_CONTEXT_CLIENT_VERSION,3,0x3452,EGL_FALSE,EGL_NONE};
        contexts[c]=EGL(eglCreateContext)(display,config,shared,attrs);
        require(contexts[c]!=NULL);
        if (!shared) shared=contexts[c];
        unpack[c]=4;
    }
    if (!surfaces[s] || widths[s]!=w || heights[s]!=h) {
        if (surfaces[s]) EGL(eglDestroySurface)(display,surfaces[s]);
        const EGLint size[]={EGL_WIDTH,w,EGL_HEIGHT,h,EGL_NONE};
        surfaces[s]=EGL(eglCreatePbufferSurface)(display,config,size);
        require(surfaces[s]!=NULL);
        widths[s]=w; heights[s]=h;
    }
    require(EGL(eglMakeCurrent)(display,surfaces[s],surfaces[s],contexts[c]));
    if (currentSurf<256) boundBy[currentSurf]=0;
    currentSurf=s;
    boundBy[s]=c+1;
}
static void reply(const void *data,size_t size) { transfer(1,(void*)data,size,1); }
static void bound(unsigned what) {
    GLint id=0;
    GL(glGetIntegerv)(what,&id);
    require(id!=0);
}
// Impeller eagerly compiles external-image pipelines even for plain 2D UIs.
// The bridge only imports 2D textures. Keep line numbers stable for diagnostics.
static const char *shaderText(char *code) {
    char *ext=strstr(code,"#extension GL_OES_EGL_image_external");
    if (!ext || !strstr(code,"samplerExternalOES")) return code;
    char *end=strchr(ext,'\n');
    if (!end) return code;
    memset(ext,' ',end-ext);
    for (char *p=code;(p=strstr(p,"samplerExternalOES"));p+=9) {
        memset(p,' ',strlen("samplerExternalOES"));
        memcpy(p,"sampler2D",9);
    }
    return code;
}
// Only opaque integer tokens cross Docker. Keep ANGLE's GLsync pointers
// local to this process and distinguish reused slots from deleted fences.
enum { SYNC_SLOTS = 4096 };
static struct { uint64_t token; GLsync handle; } fences[SYNC_SLOTS];
static uint64_t saveFence(GLsync handle) {
    static uint64_t next;
    if (!handle) return 0;
    for (unsigned i=0;i<SYNC_SLOTS;i++) {
        uint64_t token=++next;
        unsigned slot=token%SYNC_SLOTS;
        if (!fences[slot].handle) {
            fences[slot].token=token;
            fences[slot].handle=handle;
            return token;
        }
    }
    GL(glDeleteSync)(handle);
    return 0;
}
static GLsync lookupFence(uint64_t token, int remove) {
    unsigned slot=token%SYNC_SLOTS;
    if (fences[slot].token!=token) return NULL;
    GLsync handle=fences[slot].handle;
    if (remove) fences[slot].handle=NULL;
    return handle;
}
static unsigned draws, reported;
static void readFrame(Command *cmd,unsigned char *pixels) {
    GLint fbo=0;
    GL(glGetIntegerv)(GL_READ_FRAMEBUFFER_BINDING,&fbo);
    if (fbo) GL(glBindFramebuffer)(GL_READ_FRAMEBUFFER,0);
    size_t bytes=(size_t)cmd->width*cmd->height*4;
    // The protocol permits only tight RGBA packing and no pixel pack buffer.
    memset(pixels,0,bytes);
    GL(glReadPixels)(0,0,cmd->width,cmd->height,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    if (fbo) GL(glBindFramebuffer)(GL_READ_FRAMEBUFFER,fbo);
    static unsigned char *compressed;
    if (!compressed) compressed=malloc(LIMIT);
    uint32_t packed=compression_encode_buffer(compressed,bytes,pixels,bytes,NULL,COMPRESSION_LZ4_RAW);
    reply(&packed,sizeof packed);
    if (packed) reply(compressed,packed);
    else reply(pixels,bytes);
    if (draws && !reported) {
        fprintf(stderr,"APKSim ANGLE: %u draws before first readback %ux%u (%u/%zu bytes)\n",
            draws,cmd->width,cmd->height,packed,bytes);
        reported=1;
    }
}
static void dispatch(Command *cmd, unsigned char *payload);
// Switching ANGLE away from a partially drawn frame to upload textures
// can leave black rectangles in that frame. Keep a thread per EGL context.
// Only the owner touches the pipe, payload or GL state. Hand off the stream
// at a context boundary, preserving the exact ordering of calls and replies.
static pthread_mutex_t streamLock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t ready[32];
static int started[32];
static unsigned owner;
static Command pending;
static unsigned char *payload;

static void *consume(void *arg) {
    unsigned id=(uintptr_t)arg;
    pthread_mutex_lock(&streamLock);
    for (;;) {
        while (owner!=id) pthread_cond_wait(&ready[id],&streamLock);
        if (pending.context==id) {
            activate(&pending);
            transfer(0,payload,pending.bytes,0);
            payload[pending.bytes]=0;
            if (!pending.op) readFrame(&pending,payload);
            else dispatch(&pending,payload);
            transfer(0,&pending,sizeof pending,0);
            require(pending.bytes<=LIMIT && pending.context<32 && pending.surface<256);
        }

        // A surface may move to a different context. Release it on its
        // previous thread first. Keep unrelated upload surfaces current.
        unsigned bound=boundBy[pending.surface];
        owner=pending.context;
        if (bound && bound!=owner+1) {
            if (bound==id+1) {
                require(EGL(eglMakeCurrent)(display,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT));
                boundBy[currentSurf]=0;
                currentSurf=256;
            } else {
                owner=bound-1;
            }
        }
        if (owner==id) continue;
        if (!started[owner]) {
            pthread_t thread;
            started[owner]=1;
            require(!pthread_cond_init(&ready[owner],NULL));
            require(!pthread_create(&thread,NULL,consume,(void*)(uintptr_t)owner));
            pthread_detach(thread);
        }
        pthread_cond_signal(&ready[owner]);
    }
}
int main(int argc,char **argv) {
    require(argc==2 || (argc==3 && !strcmp(argv[2],"--probe")));
    initialize(argv[1]);
    Command probe={.width=1,.height=1};
    activate(&probe);
    const char *renderer=(const char*)GL(glGetString)(GL_RENDERER);
    require(renderer && strstr(renderer,"Metal"));
    if (argc==3) return 0;
    fprintf(stderr,"APKSim ANGLE: %s\n",renderer);
    payload=malloc(LIMIT+1);
    require(payload!=NULL);
    started[0]=1;
    require(!pthread_cond_init(&ready[0],NULL));
    // Begin on the probe thread. The first header selects the real owner.
    transfer(0,&pending,sizeof pending,0);
    require(pending.bytes<=LIMIT && pending.context<32 && pending.surface<256);
    consume(NULL);
}
