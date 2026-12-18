#include <jni.h>
JNIEXPORT jint JNICALL Java_dev_apksim_desktopprobe_Probe_sum(JNIEnv *env, jclass cls, jint a, jint b) {
  return a + b;
}

#ifdef __aarch64__
#include <regex.h>
#include <pthread.h>
#include <stdio.h>

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
  JNIEnv *env;
  if ((*vm)->GetEnv(vm, (void **)&env, JNI_VERSION_1_6) != JNI_OK) return JNI_ERR;
  if (!(*env)->FindClass(env, "dev/apksim/desktopprobe/Probe$Lazy")) return JNI_ERR;
  jclass fd = (*env)->FindClass(env, "java/io/FileDescriptor");
  if (!fd || !(*env)->GetFieldID(env, fd, "descriptor", "I")) return JNI_ERR;
  regex_t re;
  regmatch_t group[2];
  if (regcomp(&re, "([a-z]+)", REG_EXTENDED)) return JNI_ERR;
  int ok = re.re_nsub == 1 && !regexec(&re, "42abc", 2, group, 0)
      && group[1].rm_so == 2 && group[1].rm_eo == 5;
  regfree(&re);
  if (!regcomp(&re, "[", REG_EXTENDED)) {
    regfree(&re);
    return JNI_ERR;
  }
  if (fileno(stderr) != 2) return JNI_ERR;
  if (!ok || pthread_atfork(NULL, NULL, NULL)) return JNI_ERR;
  return JNI_VERSION_1_6;
}
#endif

#ifdef __arm__
#include <asm/unistd.h>
#include <sys/eventfd.h>
static int arm_call(int number, int first, long second, int third) {
  register int r0 __asm__("r0") = first;
  register long r1 __asm__("r1") = second;
  register int r2 __asm__("r2") = third;
  register int r7 __asm__("r7") = number;
  __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory", "cc");
  return r0;
}
#endif

JNIEXPORT jint JNICALL Java_dev_apksim_desktopprobe_Probe_mixed(
    JNIEnv *env, jclass cls, jobject boxed, jbyte b, jshort s, jchar c, jboolean enabled) {
#ifdef __arm__
  int fd = arm_call(__NR_eventfd2, 42, EFD_CLOEXEC, 0);
  if (fd < 0) return -2;
  uint64_t value = 0;
  int count = arm_call(__NR_read, fd, (long)&value, sizeof value);
  arm_call(__NR_close, fd, 0, 0);
  if (count != sizeof value || value != 42) return -3;
#endif
  return boxed ? b + s + c + enabled : -1;
}
