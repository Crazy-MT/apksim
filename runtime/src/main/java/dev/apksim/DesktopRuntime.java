package dev.apksim;

import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.WeakHashMap;

/** Android-only metadata for translated calls. Never read or mutate JVM thread pointers. */
public final class DesktopRuntime {
  private DesktopRuntime() {}

  private static final class Peer {
    private volatile long nativePeer;
  }
  private static final WeakHashMap<Thread, Peer> peers = new WeakHashMap<>();

  public static Field field(Class<?> cls, String name) throws NoSuchFieldException {
    if (cls == Thread.class && "nativePeer".equals(name)) return Peer.class.getDeclaredField(name);
    if (cls == ClassLoader.class && "parent".equals(name)) return DesktopLoader.Link.class.getDeclaredField(name);
    return cls.getDeclaredField(name);
  }

  public static Object receiver(Field f, Object target) {
    if (f.getDeclaringClass() == DesktopLoader.Link.class && target == DesktopLoader.view(ClassLoader.getSystemClassLoader()))
      return DesktopLoader.link;
    if (f.getDeclaringClass() != Peer.class || !(target instanceof Thread t)) return target;
    synchronized (peers) {
      Peer p = peers.computeIfAbsent(t, key -> new Peer());
      if (t.isAlive()) p.nativePeer = t.threadId();
      else if (t.getState() == Thread.State.TERMINATED) p.nativePeer = 0;
      return p;
    }
  }

  public static boolean alive(Thread t) {
    if (t.getState() != Thread.State.NEW) return t.isAlive();
    synchronized (peers) {
      Peer p = peers.get(t);
      return p != null && p.nativePeer != 0;
    }
  }

  private static volatile String name;
  private static volatile Path cmdline;
  static void attach(String process) {
    name = process;
    String abi = dev.apksim.dex.ClassTranslator.ARM32;
    if (abi != null) {
      org.robolectric.shadows.ShadowBuild.setSupportedAbis(new String[] {abi});
      org.robolectric.shadows.ShadowBuild.setSupported32BitAbis(new String[] {abi});
      org.robolectric.shadows.ShadowBuild.setSupported64BitAbis(new String[0]);
    }
    org.robolectric.shadows.ShadowProcess.setProcessName(process);
    org.robolectric.shadows.ShadowProcess.setPid((int) ProcessHandle.current().pid());
    try {
      Path path = Files.createTempFile("apksim-process-", ".cmdline");
      Files.writeString(path, process + "\0");
      cmdline = path;
    } catch (java.io.IOException e) {
      System.err.println("[apksim] process metadata: " + e);
    }
  }

  static void services(android.app.Instrumentation instrumentation, android.app.Application app) {
    // Android 16's TestLooperManager needs the instrumentation context even
    // in a running instance. Never replace an existing test context.
    controller = app.getBaseContext();
    if (!instrumentation.isInstrumenting()) {
      org.robolectric.util.ReflectionHelpers.setField(instrumentation, "mInstrContext", app.getBaseContext());
    }
    android.telephony.TelephonyManager phone = app.getSystemService(android.telephony.TelephonyManager.class);
    if (phone != null) {
      var shadow = org.robolectric.Shadows.shadowOf(phone);
      shadow.setTelephonyManagerForSubscriptionId(android.telephony.SubscriptionManager.getDefaultDataSubscriptionId(), phone);
      shadow.setTelephonyManagerForSubscriptionId(android.telephony.SubscriptionManager.getDefaultSubscriptionId(), phone);
    }
  }

  // Apps may swap the Instrumentation object during startup. Keep the
  // controller context attached when Robolectric next drives a message queue.
  private static volatile android.content.Context controller;
  public static void beforeQueue() {
    if (controller == null) return;
    android.app.ActivityThread at = (android.app.ActivityThread) org.robolectric.RuntimeEnvironment.getActivityThread();
    android.app.Instrumentation active = at == null ? null : at.getInstrumentation();
    if (active != null && !active.isInstrumenting()) {
      org.robolectric.util.ReflectionHelpers.setField(active, "mInstrContext", controller);
    }
  }

  public static com.android.i18n.timezone.ZoneInfoData zone(String id) {
    if (id == null || !id.matches("[A-Za-z0-9_+./-]+") || id.startsWith("/") || id.contains("..")) return null;
    try {
      Path file = Path.of("/usr/share/zoneinfo").resolve(id);
      if (!Files.isRegularFile(file)) return null;
      var source = new com.android.i18n.timezone.internal.ByteBufferIterator(java.nio.ByteBuffer.wrap(Files.readAllBytes(file)));
      return com.android.i18n.timezone.ZoneInfoData.readTimeZone(id, source);
    } catch (java.io.IOException e) {
      return null;
    }
  }

  private static final ThreadLocal<String> serviceProcess = new ThreadLocal<>();

  static <T> T inProcess(String process, java.util.function.Supplier<T> callback) {
    String old = serviceProcess.get();
    serviceProcess.set(process);
    try { return callback.get(); }
    finally {
      if (old == null) serviceProcess.remove();
      else serviceProcess.set(old);
    }
  }

  // Force AIDL to use the Parcel path for services declared in another process.
  // The simulation still shares a JVM and dispatches transactions synchronously.
  static android.os.IBinder remote(android.os.IBinder binder, String process) {
    if (binder == null || process == null) return binder;
    return (android.os.IBinder) java.lang.reflect.Proxy.newProxyInstance(
        android.os.IBinder.class.getClassLoader(), new Class<?>[]{android.os.IBinder.class}, (proxy, m, args) -> {
          switch (m.getName()) {
            case "queryLocalInterface": return null;
            case "equals": return proxy == args[0];
            case "hashCode": return System.identityHashCode(proxy);
          }
          String old = serviceProcess.get();
          serviceProcess.set(process);
          try { return m.invoke(binder, args); }
          catch (java.lang.reflect.InvocationTargetException e) { throw e.getCause(); }
          finally {
            if (old == null) serviceProcess.remove();
            else serviceProcess.set(old);
          }
        });
  }

  public static String processName() {
    if (serviceProcess.get() != null) return serviceProcess.get();
    return name != null ? name : android.app.Application.getProcessName();
  }

  public static String processPath(String path) {
    if (cmdline != null && path != null && path.startsWith("/proc/")
        && (path.equals("/proc/self/cmdline") || path.equals("/proc/" + ProcessHandle.current().pid() + "/cmdline"))) {
      return cmdline.toString();
    }
    return path;
  }
}
