#pragma once
#include "elfloader.h"
#include <jni.h>
#include <stdio.h>
#include <stdlib.h>

// ElfLoader.load serializes loads. On recursive entry keep the original in-progress
// behavior, but never let an earlier failure turn into success on a later call.
static int run_jni_onload(JNIEnv *env, JavaVM *vm, Module *m) {
  char message[256];
  if (m->jni_onload_state > 0) return 1;
  if (m->jni_onload_state < 0) {
    snprintf(message, sizeof message, "JNI_OnLoad previously failed for %s", m->name);
  } else {
    m->jni_onload_state = 1;
    jint (*onload)(JavaVM *, void *) = elf_find(m, "JNI_OnLoad");
    if (!onload) {
      if (getenv("APKSIM_TRACE_JNI_LOAD")) fprintf(stderr, "[apksim] %s: no JNI_OnLoad export\n", m->name);
      return 1;
    }
    jint version = onload(vm, NULL);
    if (getenv("APKSIM_TRACE_JNI_LOAD"))
      fprintf(stderr, "[apksim] %s: JNI_OnLoad returned %#x\n", m->name, (unsigned)version);
    if ((*env)->ExceptionCheck(env)) {
      m->jni_onload_state = -1;
      return 0;
    }
    // Android ART accepts JNI 1.2, 1.4 and 1.6.
    if (version == JNI_VERSION_1_2 || version == JNI_VERSION_1_4 || version == JNI_VERSION_1_6) return 1;
    m->jni_onload_state = -1;
    snprintf(message, sizeof message, "JNI_OnLoad returned %d for %s", (int)version, m->name);
  }
  jclass error = (*env)->FindClass(env, "java/lang/UnsatisfiedLinkError");
  if (error) (*env)->ThrowNew(env, error, message);
  return 0;
}
