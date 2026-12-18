// The guest uses 64-bit Bionic headers, but the underlying implementation is
// glibc. Never pass the smaller guest regex_t or its 64-bit match array to glibc.
#include <regex.h>
#include <limits.h>
typedef struct { int magic; size_t nsub; const char *end; regex_t *host; } AndroidRegex;
typedef struct { ssize_t start, end; } AndroidMatch;
enum { RX_READY = 0x41505258 };

static int android_regcomp(AndroidRegex *r, const char *pattern, int flags) {
  r->magic = 0;
  r->host = NULL;
  if (flags & ~(1|2|4|8|16|32|256)) return 16;
  size_t len = flags & 32 ? 0 : strlen(pattern);
  if (flags & 32) {
    if (!r->end || r->end < pattern) return 16;
    len = r->end - pattern;
    if (memchr(pattern, 0, len)) return REG_BADPAT;
  }
  char *copy = NULL;
  int mode = (flags & 1 ? REG_EXTENDED : 0) | (flags & 2 ? REG_ICASE : 0)
           | (flags & 4 ? REG_NOSUB : 0) | (flags & 8 ? REG_NEWLINE : 0);
  if (flags & (16|32)) {
    if (len > (SIZE_MAX - 1) / 2 || !(copy = malloc(len * 2 + 1))) return REG_ESPACE;
    char *out = copy;
    if (flags & 16) mode |= REG_EXTENDED;
    for (size_t i = 0; i < len; i++) {
      if ((flags & 16) && strchr(".^$[]()|*+?{}\\", pattern[i])) *out++ = '\\';
      *out++ = pattern[i];
    }
    *out = 0;
    pattern = copy;
  }
  regex_t *host = calloc(1, sizeof *host);
  int result = host ? regcomp(host, pattern, mode) : REG_ESPACE;
  free(copy);
  if (result) { free(host); return result; }
  r->host = host;
  r->nsub = host->re_nsub;
  r->magic = RX_READY;
  return 0;
}

static int android_regexec(const AndroidRegex *r, const char *str, size_t count, AndroidMatch *matches, int flags) {
  if (r->magic != RX_READY || (count && !matches)) return 16;
  int range = flags & 4;
  if (range && (!matches || matches[0].start < 0 || matches[0].end < matches[0].start || matches[0].end > INT_MAX)) return 16;
  size_t n = count ? count : 1;
  regmatch_t local[8], *tmp = n <= 8 ? local : calloc(n, sizeof *tmp);
  if (!tmp) return REG_ESPACE;
  if (range) tmp[0] = (regmatch_t){matches[0].start, matches[0].end};
  int rc = regexec(r->host, str, count, tmp, (flags & 1 ? REG_NOTBOL : 0)
      | (flags & 2 ? REG_NOTEOL : 0) | (range ? REG_STARTEND : 0));
  if (!rc && !r->host->no_sub) {
    for (size_t i = 0; i < count; i++) matches[i] = (AndroidMatch){tmp[i].rm_so, tmp[i].rm_eo};
  }
  if (tmp != local) free(tmp);
  return rc;
}

static size_t android_regerror(int code, const AndroidRegex *r, char *buf, size_t len) {
  return regerror(code >= 0 && code <= 13 ? code : REG_BADPAT, NULL, buf, len);
}

static void android_regfree(AndroidRegex *r) {
  if (r && r->magic == RX_READY) {
    r->magic = 0;
    regfree(r->host);
    free(r->host);
    r->host = NULL;
  }
}

static int android_setvbuf(FILE *f, char *buf, int mode, size_t size) {
  return setvbuf(map_file(f), buf, mode, size);
}
static void android_setbuf(FILE *f, char *buf) { setbuf(map_file(f), buf); }
static int android_fileno(FILE *f) { return fileno(map_file(f)); }

#include <sys/stat.h>
static mode_t android_umask(mode_t mask) {
  if (mask & ~0777u) fortify_fatal("umask", mask, 0777);
  return umask(mask);
}

// Bionic supplies storage on its own stack. Normal pop executes exactly
// once when requested. On pthread_exit run remaining cleanups in LIFO order.
typedef struct AndroidCleanup {
  struct AndroidCleanup *prev;
  void (*fn)(void *);
  void *arg;
} AndroidCleanup;
static _Thread_local AndroidCleanup *cleanups;
static void cleanup_push(AndroidCleanup *node, void (*fn)(void *), void *arg) {
  *node = (AndroidCleanup){cleanups, fn, arg};
  cleanups = node;
}
static void cleanup_pop(AndroidCleanup *node, int run) {
  if (cleanups != node) return;
  cleanups = node->prev;
  if (run && node->fn) node->fn(node->arg);
}
static void android_thread_exit(void *result) {
  while (cleanups) cleanup_pop(cleanups, 1);
  pthread_exit(result);
}
