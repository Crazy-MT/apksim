#include "common.h"
#include <pthread.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <poll.h>

// Keep Mesa's EGL lifecycle in the VM. Mirror its current context and surface
// identities as small integers, without sending any address to the host.
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int channel = -1;
static unsigned char queue[256*1024];
static size_t queued;
static void *contexts[32], *surfaces[256];
static int unpack[32];
static unsigned identity(void **list, unsigned cap, void *key) {
    if (!key) return 0;
    for (unsigned i=1;i<cap;i++) {
        if (!list[i]) list[i]=key;
        if (list[i]==key) return i;
    }
    require(0); return 0;
}
static void connectHost(void) {
    int fd=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    struct sockaddr_un addr={.sun_family=AF_UNIX,.sun_path="/tmp/apksim-angle.sock"};
    require(fd>=0 && !bind(fd,(void*)&addr,sizeof addr) && !listen(fd,1));
    struct pollfd p={fd,POLLIN,0};
    require(poll(&p,1,15000)>0);
    channel=accept4(fd,NULL,NULL,SOCK_CLOEXEC);
    require(channel>=0);
    close(fd);
    unlink(addr.sun_path);
    struct timeval timeout={30,0};
    setsockopt(channel,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof timeout);
    setsockopt(channel,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof timeout);
}
static Command begin(unsigned op) {
    pthread_mutex_lock(&lock);
    static void *(*current)(void), *(*surface)(unsigned), *(*display)(void);
    static unsigned (*query)(void*,void*,int,int*);
    if (channel<0) {
        connectHost();
        void *egl=dlopen("libEGL.so.1",RTLD_NOW);
        current=dlsym(egl,"eglGetCurrentContext");
        surface=dlsym(egl,"eglGetCurrentSurface");
        display=dlsym(egl,"eglGetCurrentDisplay");
        query=dlsym(egl,"eglQuerySurface");
    }
    void *s=surface(0x3059);
    Command cmd={.op=op,.context=identity(contexts,32,current()),.surface=identity(surfaces,256,s),.width=1,.height=1};
    if (s) {
        query(display(),s,0x3057,(int*)&cmd.width);
        query(display(),s,0x3056,(int*)&cmd.height);
    }
    if (!unpack[cmd.context]) unpack[cmd.context]=4;
    return cmd;
}
static void flushQueue(void) {
    transfer(channel,queue,queued,1);
    queued=0;
}
static void request(Command *cmd, const void *src, size_t bytes, void *dst, size_t reply) {
    require(bytes<=LIMIT && reply<=LIMIT);
    cmd->bytes=src ? bytes : 0;
    if (queued+sizeof *cmd+cmd->bytes>sizeof queue) flushQueue();
    memcpy(queue+queued,cmd,sizeof *cmd);
    queued+=sizeof *cmd;
    if (cmd->bytes > sizeof queue-queued) {
        flushQueue();
        transfer(channel,(void*)src,cmd->bytes,1);
    } else if (cmd->bytes) {
        memcpy(queue+queued,src,cmd->bytes);
        queued+=cmd->bytes;
    }
    if (reply) {
        flushQueue();
        transfer(channel,dst,reply,0);
    }
    pthread_mutex_unlock(&lock);
}

// A whole swap is one round trip, including the framebuffer save/restore.
void apksimReadFrame(int width, int height, void *pixels) {
    Command cmd=begin(0);
    require(cmd.width==width && cmd.height==height);
    size_t bytes=pixelsSize(width,height,GL_RGBA,GL_UNSIGNED_BYTE,1);
    require(bytes>0 && bytes<=LIMIT);
    flushQueue();
    transfer(channel,&cmd,sizeof cmd,1);
    uint32_t packed;
    transfer(channel,&packed,sizeof packed,0);
    require(packed<=bytes);
    if (!packed) {
        transfer(channel,pixels,bytes,0);
    } else {
        static int (*decode)(const char*,char*,int,int);
        if (!decode) {
            void *lib=dlopen("liblz4.so.1",RTLD_NOW|RTLD_LOCAL);
            require(lib!=NULL);
            decode=dlsym(lib,"LZ4_decompress_safe");
        }
        char *data=malloc(packed);
        transfer(channel,data,packed,0);
        require(decode && decode(data,pixels,packed,bytes)==bytes);
        free(data);
    }
    pthread_mutex_unlock(&lock);
}
