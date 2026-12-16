#pragma once
#include "elfloader.h"
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>

// RTLD_DEFAULT is NULL on glibc and a non-null sentinel on Darwin. Neither is a
// portable success result for guest dlopen. Only the shim's own system libraries
// share the system handle. App libraries retain their ELF module handles.
static unsigned char guest_main, guest_system;
static __thread char guest_error[512];
static __thread const char *t_dlerror;
const char *elf_search_dir(void);

static void *s_dlopen(const char *name, int flags) {
  (void)flags;
  if (!name) return &guest_main;
  const char *base = strrchr(name, '/');
  base = base ? base + 1 : name;
  Module *m = elf_loaded(base);
  if (m) return m;
  if (elf_is_system_lib(base) && (base == name || !strncmp(name, "/system/lib64/", 14)
                                 || !strncmp(name, "/apex/", 6))) return &guest_system;

  char path[1200], err[256] = "";
  int n = name[0] == '/' ? snprintf(path, sizeof path, "%s", name)
                         : snprintf(path, sizeof path, "%s/%s", elf_search_dir(), name);
  if (n < 0 || (size_t)n >= sizeof path) {
    t_dlerror = "dlopen: path too long";
    return NULL;
  }
  m = elf_load(path, err, sizeof err);
  if (m) return m;
  snprintf(guest_error, sizeof guest_error, "dlopen failed: %.200s: %.255s", base, err);
  t_dlerror = guest_error;
  return NULL;
}

static void *s_dlsym(void *h, const char *name) {
  if (h && h != &guest_main && h != &guest_system && h != RTLD_DEFAULT && h != RTLD_NEXT && h != (void *)-1) {
    void *p = elf_find(h, name);
    if (p) return p;
  }
  void *p = h == &guest_system ? NULL : elf_find_global(name);
  if (!p) p = bionic_lookup(name);
  if (!p) t_dlerror = "symbol not found";
  return p;
}

static int s_dlclose(void *h) { (void)h; return 0; }
static const char *s_dlerror(void) {
  const char *e = t_dlerror;
  t_dlerror = NULL;
  return e;
}
