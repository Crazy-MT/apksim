// Guest Android windows backed by surfaceless EGL pbuffers. The window and
// each EGL surface own separate references, as Flutter releases them on
// different threads. Java copies a frame before its native storage is reused.
#include <jni.h>

typedef struct SimWindow {
  JavaVM *vm;
  jobject texture;
  jclass helper;
  jmethodID present;
  int width, height, bgra;
  atomic_int refs;
  atomic_bool locked;
  uint32_t *cpu;
} SimWindow;

static JNIEnv *window_env(SimWindow *w) {
  JNIEnv *env = NULL;
  if ((*w->vm)->GetEnv(w->vm, (void **)&env, JNI_VERSION_1_6) == JNI_EDETACHED)
    (*w->vm)->AttachCurrentThreadAsDaemon(w->vm, (void **)&env, NULL);
  return env;
}
static void window_acquire(SimWindow *w) { if (w) atomic_fetch_add(&w->refs, 1); }
static void window_release(SimWindow *w) {
  if (!w || atomic_fetch_sub(&w->refs, 1) != 1) return;
  JNIEnv *e = window_env(w);
  if (e) {
    (*e)->DeleteGlobalRef(e, w->texture);
    (*e)->DeleteGlobalRef(e, w->helper);
  }
  free(w->cpu);
  free(w);
}
static SimWindow *window_from_surface(JNIEnv *e, jobject surface) {
  if (!surface || (*e)->PushLocalFrame(e, 8) < 0) return NULL;
  SimWindow *w = NULL;
  jclass c = (*e)->FindClass(e, "dev/apksim/NativeBitmaps");
  if (!c) goto done;
  jmethodID target = (*e)->GetStaticMethodID(e, c, "windowTarget",
      "(Landroid/view/Surface;[I)Landroid/graphics/SurfaceTexture;");
  if (!target) goto done;
  jmethodID present = (*e)->GetStaticMethodID(e, c, "present",
      "(Landroid/graphics/SurfaceTexture;IILjava/nio/ByteBuffer;)V");
  if (!present) goto done;
  jintArray dims = (*e)->NewIntArray(e, 3);
  if (!dims) goto done;
  jobject t = (*e)->CallStaticObjectMethod(e, c, target, surface, dims);
  if ((*e)->ExceptionCheck(e) || !t) goto done;
  jint d[3];
  (*e)->GetIntArrayRegion(e, dims, 0, 3, d);
  if (d[0] <= 0 || d[1] <= 0 || (int64_t)d[0]*d[1] > 16777216) goto done;
  w = calloc(1, sizeof *w);
  if (!w) goto done;
  (*e)->GetJavaVM(e, &w->vm);
  atomic_init(&w->refs, 1);
  atomic_init(&w->locked, 0);
  w->width=d[0]; w->height=d[1]; w->bgra=d[2]; w->present=present;
  w->helper = (*e)->NewGlobalRef(e,c);
  if (w->helper) w->texture = (*e)->NewGlobalRef(e,t);
  if (!w->texture) { window_release(w); w=NULL; }
done:
  if (getenv("APKSIM_TRACE_WINDOW"))
    fprintf(stderr,"[window] target %dx%d\n",w?w->width:0,w?w->height:0);
  (*e)->PopLocalFrame(e, NULL);
  return w;
}
static int window_width(SimWindow *w) { return w ? w->width : -EINVAL; }
static int window_height(SimWindow *w) { return w ? w->height : -EINVAL; }
static int window_format(SimWindow *w) { return w ? 1 : -EINVAL; } // RGBA_8888

static int window_publish(SimWindow *w, uint32_t *pixels, int bottom_up) {
  JNIEnv *e = window_env(w);
  if (!e || (*e)->ExceptionCheck(e)) return -EIO;
  size_t bytes = (size_t)w->width * w->height * 4;
  uint32_t *copy = bottom_up || w->bgra ? malloc(bytes) : pixels;
  if (!copy) return -ENOMEM;
  if (copy != pixels) {
    for (int y=0; y<w->height; ++y) {
      uint32_t *src = pixels + (bottom_up ? w->height-1-y : y)*w->width;
      uint32_t *dst = copy + y*w->width;
      if (!w->bgra) memcpy(dst, src, w->width*4);
      else for (int x=0; x<w->width; ++x) {
        uint32_t p=src[x];
        dst[x]=(p & 0xff00ff00u) | ((p & 255)<<16) | ((p>>16)&255);
      }
    }
  }
  jobject b = (*e)->NewDirectByteBuffer(e,copy,bytes);
  if (b) {
    (*e)->CallStaticVoidMethod(e,w->helper,w->present,w->texture,w->width,w->height,b);
    (*e)->DeleteLocalRef(e,b);
  }
  if (copy != pixels) free(copy);
  return b && !(*e)->ExceptionCheck(e) ? 0 : -EIO;
}
typedef struct { int width,height,stride,format; void *bits; uint32_t reserved[6]; } SimBuffer;
static int window_lock(SimWindow *w, SimBuffer *out, int *dirty) {
  if (!w || !out) return -EINVAL;
  if (atomic_exchange(&w->locked, 1)) return -EBUSY;
  if (!w->cpu) w->cpu=calloc((size_t)w->width*w->height,4);
  if (!w->cpu) { atomic_store(&w->locked,0); return -ENOMEM; }
  *out=(SimBuffer){w->width,w->height,w->width,1,w->cpu,{0}};
  if (dirty) { dirty[0]=dirty[1]=0; dirty[2]=w->width; dirty[3]=w->height; }
  return 0;
}
static int window_post(SimWindow *w) {
  if (!w || !atomic_load(&w->locked)) return -EINVAL;
  int rc=window_publish(w,w->cpu,0);
  atomic_store(&w->locked,0);
  return rc;
}

typedef struct SimSurface {
  struct SimSurface *next;
  void *surface;
  SimWindow *window;
} SimSurface;
static SimSurface *sim_surfaces;
static pthread_mutex_t sim_surface_lock = PTHREAD_MUTEX_INITIALIZER;
static void *window_create(void *display, void *config, SimWindow *w, const int *attrs) {
  if (!w) return NULL;
  void *(*create)(void *,void *,const int *)=dlsym(host_egl,"eglCreatePbufferSurface");
  int size[]={0x3057,w->width,0x3056,w->height,0x3038};
  SimSurface *s=calloc(1,sizeof *s);
  if (!s) return NULL;
  s->surface=create(display,config,size);
  if (!s->surface) { free(s); return NULL; }
  window_acquire(w);
  s->window=w;
  pthread_mutex_lock(&sim_surface_lock);
  s->next=sim_surfaces; sim_surfaces=s;
  pthread_mutex_unlock(&sim_surface_lock);
  if (getenv("APKSIM_TRACE_WINDOW")) fprintf(stderr,"[window] created pbuffer\n");
  return s->surface;
}
static unsigned window_destroy(void *display, void *surface) {
  unsigned (*destroy)(void *,void *)=dlsym(host_egl,"eglDestroySurface");
  pthread_mutex_lock(&sim_surface_lock);
  SimSurface **p=&sim_surfaces;
  while (*p && (*p)->surface!=surface) p=&(*p)->next;
  SimSurface *s=*p;
  unsigned ok=destroy(display,surface);
  if (s && ok) *p=s->next;
  pthread_mutex_unlock(&sim_surface_lock);
  if (s && ok) { window_release(s->window); free(s); }
  return ok;
}
static unsigned window_swap(void *display, void *surface) {
  unsigned (*swap)(void *,void *)=dlsym(host_egl,"eglSwapBuffers");
  pthread_mutex_lock(&sim_surface_lock);
  SimSurface *s=sim_surfaces;
  while (s && s->surface!=surface) s=s->next;
  SimWindow *w=s?s->window:NULL;
  window_acquire(w);
  pthread_mutex_unlock(&sim_surface_lock);
  if (!w) return swap(display,surface);
  uint32_t *pixels=calloc((size_t)w->width*w->height,4);
  if (pixels) {
    const char *(*str)(unsigned)=dlsym(host_gles,"glGetString");
    static atomic_bool reported;
    if (!atomic_load(&reported)) {
      const char *renderer=str(0x1f01); // GL_RENDERER from the actual guest context
      if (renderer && !atomic_exchange(&reported,1))
        fprintf(stderr,"[apksim] GLES renderer: %s\n",renderer);
    }
    void (*remote_frame)(int,int,void *)=dlsym(host_gles,"apksimReadFrame");
    if (remote_frame) {
      remote_frame(w->width,w->height,pixels);
    } else {
      void (*read_pixels)(int,int,int,int,unsigned,unsigned,void *)=dlsym(host_gles,"glReadPixels");
      void (*get)(unsigned,int *)=dlsym(host_gles,"glGetIntegerv");
      void (*bind)(unsigned,unsigned)=dlsym(host_gles,"glBindFramebuffer");
      void (*buffer)(unsigned,unsigned)=dlsym(host_gles,"glBindBuffer");
      void (*store)(unsigned,int)=dlsym(host_gles,"glPixelStorei");
      const char *version=str(0x1f02);
      int es3=version && strstr(version,"OpenGL ES 3");
      int fbo=0, pack=0;
      unsigned target=es3?0x8ca8:0x8d40; // READ_FRAMEBUFFER or FRAMEBUFFER
      get(es3?0x8caa:0x8ca6,&fbo);
      if (fbo) bind(target,0);
      if (es3) {
        get(0x88ed,&pack);
        if (pack) buffer(0x88eb,0);
      }
      const unsigned keys[]={0x0d05,0x0d02,0x0d03,0x0d04}; // pack alignment, row length, skips
      int saved[4]={0};
      for (int i=0;i<(es3?4:1);i++) { get(keys[i],&saved[i]); store(keys[i],i?0:1); }
      read_pixels(0,0,w->width,w->height,0x1908,0x1401,pixels);
      for (int i=0;i<(es3?4:1);i++) store(keys[i],saved[i]);
      if (pack) buffer(0x88eb,pack);
      if (fbo) bind(target,fbo);
    }
  }
  unsigned ok=swap(display,surface);
  if (pixels && ok) {
    int rc=window_publish(w,pixels,1);
    if (getenv("APKSIM_TRACE_WINDOW")) fprintf(stderr,"[window] publish %d\n",rc);
  }
  free(pixels);
  window_release(w);
  return ok;
}
static unsigned window_damage(void *d,void *s,const int *rects,int n) { return window_swap(d,s); }
static void *window_proc(const char *name);
static void *window_lookup(const char *name) {
#define WIN_SYM(key,fn) if (!strcmp(name,key)) return (void *)fn
  WIN_SYM("ANativeWindow_fromSurface",window_from_surface);
  WIN_SYM("ANativeWindow_getWidth",window_width);
  WIN_SYM("ANativeWindow_getHeight",window_height);
  WIN_SYM("ANativeWindow_getFormat",window_format);
  WIN_SYM("ANativeWindow_lock",window_lock);
  WIN_SYM("ANativeWindow_unlockAndPost",window_post);
  WIN_SYM("ANativeWindow_acquire",window_acquire);
  WIN_SYM("ANativeWindow_release",window_release);
  WIN_SYM("eglGetProcAddress",window_proc);
  WIN_SYM("eglCreateWindowSurface",window_create);
  WIN_SYM("eglDestroySurface",window_destroy);
  WIN_SYM("eglSwapBuffers",window_swap);
  WIN_SYM("eglSwapBuffersWithDamageKHR",window_damage);
  WIN_SYM("eglSwapBuffersWithDamageEXT",window_damage);
  WIN_SYM("eglChooseConfig",offscreen_config);
#undef WIN_SYM
  return NULL;
}
static void *window_proc(const char *name) {
  void *fn=window_lookup(name);
  const char *mode=getenv("APKSIM_ANGLE");
  if (mode && !strcmp(mode,"1") && !strncmp(name,"gl",2)) return dlsym(host_gles,name);
  return fn ? fn : egl_proc(name);
}
