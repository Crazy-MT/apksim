package dev.apksim.desktopprobe;

import android.app.Activity;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.widget.TextView;
import dalvik.system.PathClassLoader;

public class Probe extends Activity {
  public static final class EarlyApp extends android.app.Application {
    @Override protected void attachBaseContext(android.content.Context base) {
      if (!base.getPackageName().equals(base.getApplicationInfo().processName))
        throw new AssertionError("early process metadata");
      super.attachBaseContext(base);
    }
  }
  public static final class Worker extends android.app.Service {
    public android.os.IBinder onBind(android.content.Intent i) {
      if (!(getPackageName()+":isolated").equals(android.app.Application.getProcessName())) throw new AssertionError("bind process");
      return new android.os.Binder() {
        protected boolean onTransact(int code, android.os.Parcel in, android.os.Parcel out, int flags) {
          out.writeString(android.app.Application.getProcessName());
          out.writeInt(in.readInt()+1);
          return true;
        }
      };
    }
  }
  private static native int mixed(Integer boxed, byte b, short s, char c, boolean enabled);
  private static native int sum(int a, int b);
  private static int created;
  private static boolean initialized;
  public static final class Lazy {
    static { initialized = true; }
    public static void touch() {}
  }

  public static class Receiver extends android.content.BroadcastReceiver {
    public Receiver() { created++; }
    @Override public void onReceive(android.content.Context c, android.content.Intent i) {
      if (created != 1) throw new AssertionError("receiver lifecycle");
      System.err.println("DESKTOP_RECEIVER_OK");
    }
  }

  @Override protected void onCreate(Bundle b) {
    super.onCreate(b);
    try {
      android.content.pm.PackageInfo pkg = getPackageManager().getPackageInfo(getPackageName(), PackageManager.GET_PERMISSIONS);
      if (!java.util.Arrays.asList(pkg.requestedPermissions).contains("android.permission.INTERNET")
          || !java.util.Arrays.stream(pkg.permissions).anyMatch(p -> p.name.endsWith(".CUSTOM"))) {
        throw new AssertionError("permission metadata");
      }
      ClassLoader loader = getClassLoader();
      if (!(loader instanceof PathClassLoader) || loader != Probe.class.getClassLoader()
          || loader.loadClass(Probe.class.getName()) != Probe.class) throw new AssertionError("app class loader");
      if (!System.getProperty("java.vm.version", "").startsWith("2.1")
          || !"Dalvik".equals(System.getProperty("java.vm.name"))) throw new AssertionError("VM capabilities");
      if (created != 0) throw new AssertionError("eager receiver");
      sendBroadcast(new android.content.Intent("dev.apksim.desktopprobe.ACTION").setPackage(getPackageName()));
      if (loader.loadClass("dev/apksim/desktopprobe/Probe") != Probe.class) throw new AssertionError("JNI names");
      ImplicitInit.check();
      Thread t = new Thread();
      java.lang.reflect.Field peer = Thread.class.getDeclaredField("nativePeer");
      peer.setAccessible(true);
      peer.set(t, 1L);
      if (!t.isAlive() || new Thread().isAlive() || peer.getLong(t) != 1) throw new AssertionError("thread state");
      peer.setLong(t, 0);
      if (t.isAlive()) throw new AssertionError("thread cleared");
      if (!getPackageName().equals(getApplicationInfo().processName)
          || !getPackageName().equals(getPackageManager().getActivityInfo(getComponentName(), 0).processName)
          || !(getPackageName() + ":isolated").equals(getPackageManager().getServiceInfo(
              new android.content.ComponentName(this, Worker.class.getName()), 0).processName))
        throw new AssertionError("manifest process metadata");
      int pid = android.os.Process.myPid();
      if (pid <= 0 || !getPackageName().equals(android.app.Application.getProcessName())) throw new AssertionError("process identity " + pid);
      try (java.io.FileReader r = new java.io.FileReader("/proc/" + pid + "/cmdline")) {
        char[] buf = new char[128];
        if (!new String(buf, 0, r.read(buf)).equals(getPackageName() + "\0")) throw new AssertionError("cmdline");
      }
      System.err.println("ART_PROCESS_OK");
      android.telephony.TelephonyManager phone = getApplication().getSystemService(android.telephony.TelephonyManager.class);
      if (phone == null || phone.createForSubscriptionId(android.telephony.SubscriptionManager.getDefaultDataSubscriptionId()) == null)
        throw new AssertionError("subscription service");
      android.text.format.Time zone = new android.text.format.Time("Asia/Shanghai");
      zone.set(0L);
      if (zone.hour != 8) throw new AssertionError("timezone database");
      if (new android.widget.VideoView(this).getHolder() == null) throw new AssertionError("video holder");
      System.loadLibrary("probe");
      if (initialized) throw new AssertionError("eager JNI initialization");
      Lazy.touch();
      if (!initialized) throw new AssertionError("missing class initialization");
      if (sum(19, 23) != 42 || sum(-7, 3) != -4) throw new AssertionError("native result");
      System.err.println("JNI_OK " + System.getProperty("os.arch"));
      TextView text = new TextView(this);
      text.setText("Desktop compatibility OK");
      setContentView(text);
      java.lang.reflect.Field parent = ClassLoader.class.getDeclaredField("parent");
      parent.setAccessible(true);
      ClassLoader original = loader.getParent();
      if (parent.get(loader) != original) throw new AssertionError("parent read");
      ClassLoader replacement = new ClassLoader(original) {};
      parent.set(loader, replacement);
      if (loader.getParent() != replacement) throw new AssertionError("parent write");
      parent.set(loader, original);
      if (mixed(Integer.valueOf(0), (byte)-2, (short)3, 'A', true) != 67) throw new AssertionError("JNI arguments");
      if (!bindService(new android.content.Intent(this, Worker.class), new android.content.ServiceConnection() {
        public void onServiceDisconnected(android.content.ComponentName name) {}
        public void onServiceConnected(android.content.ComponentName name, android.os.IBinder binder) {
          android.os.Parcel in = android.os.Parcel.obtain(), out = android.os.Parcel.obtain();
          try {
            in.writeInt(41);
            if (binder instanceof android.os.Binder || !binder.transact(1, in, out, 0)
                || !(getPackageName()+":isolated").equals(out.readString()) || out.readInt()!=42
                || !getPackageName().equals(android.app.Application.getProcessName())) throw new AssertionError("remote transaction");
            System.err.println("DESKTOP_BINDER_OK");
          } catch (android.os.RemoteException e) { throw new AssertionError(e); }
          finally { in.recycle(); out.recycle(); }
        }
      }, BIND_AUTO_CREATE)) throw new AssertionError("service unavailable");
      System.err.println("DESKTOP_PROBE_OK");
    } catch (Exception e) { throw new AssertionError(e); }
  }
}
