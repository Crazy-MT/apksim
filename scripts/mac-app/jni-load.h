// ART resolves classes during JNI_OnLoad without running their static initializers.
// A class can itself call a native that the same library has yet to register.
// Use the VM's supported JNI table API, and only translate lookups made by
// the guest registration thread. All other threads use the original entries.
#include <jvmti.h>
static jclass (*jdk_find)(JNIEnv *, const char *);
static jfieldID (*jdk_field)(JNIEnv *, jclass, const char *, const char *);
static jclass loader_bridge, descriptor_class;
static jmethodID resolve_type;
static _Thread_local unsigned registering;

static jclass load_lookup(JNIEnv *env, const char *name) {
  if (!registering || !name || name[0] == '[' || !strncmp(name, "java/", 5)
      || !strncmp(name, "android/", 8) || (*env)->ExceptionCheck(env)) return jdk_find(env, name);
  jstring key = (*env)->NewStringUTF(env, name);
  if (!key) return NULL;
  registering--;
  jclass type = (*env)->CallStaticObjectMethod(env, loader_bridge, resolve_type, key);
  registering++;
  (*env)->DeleteLocalRef(env, key);
  return type;
}

static jfieldID load_field(JNIEnv *env, jclass cls, const char *name, const char *signature) {
  if (registering && !strcmp(name, "descriptor") && !strcmp(signature, "I")
      && (*env)->IsSameObject(env, cls, descriptor_class)) name = "fd";
  return jdk_field(env, cls, name, signature);
}

// ElfLoader.load is synchronized. The classes live for this guest's lifetime.
static void prepare_registration(JNIEnv *env, JavaVM *machine, jclass owner) {
  static int tried;
  if (tried) return;
  tried = 1;
  jvmtiEnv *ti = NULL;
  if ((*machine)->GetEnv(machine, (void **)&ti, JVMTI_VERSION_1_2) != JNI_OK) return;
  jniNativeInterface *table = NULL;
  if ((*ti)->GetJNIFunctionTable(ti, &table) != JVMTI_ERROR_NONE) return;
  loader_bridge = (*env)->NewGlobalRef(env, owner);
  jclass fd = (*env)->FindClass(env, "java/io/FileDescriptor");
  if (fd) descriptor_class = (*env)->NewGlobalRef(env, fd);
  resolve_type = (*env)->GetStaticMethodID(env, owner, "resolveForRegistration", "(Ljava/lang/String;)Ljava/lang/Class;");
  if (loader_bridge && descriptor_class && resolve_type) {
    jdk_find = table->FindClass;
    jdk_field = table->GetFieldID;
    table->FindClass = load_lookup;
    table->GetFieldID = load_field;
    if ((*ti)->SetJNIFunctionTable(ti, table) != JVMTI_ERROR_NONE)
      fprintf(stderr, "[apksim] JNI registration adapter unavailable\n");
  }
  (*ti)->Deallocate(ti, (unsigned char *)table);
}
