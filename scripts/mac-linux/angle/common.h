// Local, little-endian arm64 protocol. Only generated opcodes cross the pipe.
// Pointers are never transferred: variable data immediately follows the header.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <dlfcn.h>
#include <errno.h>
#include <GLES3/gl3.h>

enum { LIMIT = 32 * 1024 * 1024 };
typedef struct {
    uint32_t op, bytes, context, surface, width, height;
    union { int64_t i; float f; } a[10];
} Command;
static void require(int ok) {
    if (!ok) { fprintf(stderr, "APKSim ANGLE: invalid or unsupported command\n"); _exit(70); }
}
static void transfer(int fd, void *ptr, size_t size, int sending) {
    char *p = ptr;
    while (size) {
        ssize_t n = sending ? write(fd,p,size) : read(fd,p,size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _exit(n == 0 && fd == STDIN_FILENO && !sending ? 0 : 71);
        p += n;
        size -= n;
    }
}
static size_t pixelsSize(int w, int h, unsigned format, unsigned type, int alignment) {
    require(w >= 0 && h >= 0 && w <= 8192 && h <= 8192);
    int channels = format == GL_RGBA || format == 0x80e1 ? 4 : format == GL_RGB ? 3 :
        format == GL_RG || format == GL_LUMINANCE_ALPHA ? 2 :
        format == GL_RED || format == GL_ALPHA || format == GL_LUMINANCE ? 1 : 0;
    int bytes = type == GL_UNSIGNED_BYTE ? channels : type == GL_HALF_FLOAT ? channels*2 :
        type == GL_FLOAT ? channels*4 : type == GL_UNSIGNED_SHORT_5_6_5 ? 2 : 0;
    require(bytes > 0);
    size_t row = w*bytes;
    return h ? ((row+alignment-1) & ~(size_t)(alignment-1))*(h-1) + row : 0;
}
