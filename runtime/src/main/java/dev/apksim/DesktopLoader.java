package dev.apksim;

/**
 * AppClasses defines translated code in the system loader. Expose the Android loader
 * shape to that code while preserving parent-first resolution and JVM class identity.
 * Leave bootstrap, plugin and test loaders intact.
 */
public final class DesktopLoader {
  private DesktopLoader() {}

  public static ClassLoader view(ClassLoader loader) {
    return loader == ClassLoader.getSystemClassLoader() ? Holder.APP : loader;
  }

  // Only the app-facing loader has a mutable Android parent. Never
  // change the JVM system loader's delegation chain.
  static final class Link {
    private volatile ClassLoader parent = ClassLoader.getSystemClassLoader();
  }
  static final Link link = new Link();

  public static ClassLoader parent(ClassLoader loader) {
    return loader == Holder.APP ? link.parent : loader.getParent();
  }

  private static final class Holder {
    static final ClassLoader APP = new dalvik.system.PathClassLoader("", ClassLoader.getSystemClassLoader()) {
      @Override public Class<?> loadClass(String name) throws ClassNotFoundException {
        // JNI uses internal names, while the JVM parent expects binary names.
        String binary = name.replace('/', '.');
        ClassLoader delegate = link.parent;
        if (delegate != null && delegate != this && delegate != getParent()) {
          try { return delegate.loadClass(binary); }
          catch (ClassNotFoundException ignored) {}
        }
        return getParent().loadClass(binary);
      }
    };
  }
}
