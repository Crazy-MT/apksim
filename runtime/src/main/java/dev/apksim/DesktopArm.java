package dev.apksim;

import java.lang.reflect.InvocationTargetException;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;

/** Keep the guest CPU emulator's dependencies out of the application's class path. */
public final class DesktopArm {
  private DesktopArm() {}
  private static Object guest;
  private static java.lang.reflect.Method call;

  static synchronized void load(Path so) {
    try {
      if (guest == null) {
        Path root = Path.of("/work/arm");
        var urls = new ArrayList<URL>();
        urls.add(root.toUri().toURL());
        try (var files = Files.newDirectoryStream(root, "*.jar")) {
          for (Path file : files) urls.add(file.toUri().toURL());
        }
        var loader = new URLClassLoader(urls.toArray(URL[]::new), ClassLoader.getPlatformClassLoader());
        Class<?> type = loader.loadClass("ArmGuest");
        call = type.getMethod("invoke", String.class, String.class, Object.class, Object[].class);
        guest = type.getConstructor(String.class, ClassLoader.class)
            .newInstance(System.getProperty("apksim.apk"), DesktopArm.class.getClassLoader());
      }
      guest.getClass().getMethod("load", String.class).invoke(guest, so.toString());
    } catch (Exception e) {
      throw error(so.toString(), e);
    }
  }

  public static synchronized Object invoke(String owner, String method, Object receiver, Object[] args) {
    if (guest == null) throw new UnsatisfiedLinkError(owner + "." + method);
    try {
      return call.invoke(guest, owner, method, receiver, args);
    } catch (Exception e) {
      throw error(owner + "." + method, e);
    }
  }

  private static UnsatisfiedLinkError error(String name, Exception e) {
    Throwable cause = e instanceof InvocationTargetException ? e.getCause() : e;
    return (UnsatisfiedLinkError) new UnsatisfiedLinkError("ARM32 " + name + ": " + cause).initCause(cause);
  }
}
