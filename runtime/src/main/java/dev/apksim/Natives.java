package dev.apksim;

import java.nio.file.Path;

/** Target of rewritten System/Runtime library-loading calls from app code. */
public final class Natives {
  public static ClassLoader jniClassLoader(ClassLoader parent) {
    if (parent == null) return null;
    return new ClassLoader(parent) {
      @Override public Class<?> loadClass(String name) throws ClassNotFoundException {
        return parent.loadClass(name.replace('/', '.'));
      }
    };
  }

  private Natives() {}

  /**
   * The app loaded a SQLite library of its own (androidx.sqlite's bundled driver, SQLCipher...). The flight recorder's
   * checkpoints then do not open the app's databases with the framework's SQLite: POSIX locks are per process, and a
   * second library closing a file would drop the app's library's locks on it.
   */
  public static volatile boolean ownSqlite;

  public static void loadLibrary(String name) {
    if (name.toLowerCase(java.util.Locale.ROOT).contains("sqlite")) ownSqlite = true;
    ElfLoader.load("lib" + name + ".so");
    Timing.mark("loaded lib" + name + ".so");
  }

  public static void load(String path) {
    if (path.toLowerCase(java.util.Locale.ROOT).contains("sqlite")) ownSqlite = true;
    Path file = Path.of(path);
    ElfLoader.load(file.getFileName().toString(), file);
  }

  /** System.mapLibraryName as on Android: libNAME.so, whatever the host's convention (SoLoader builds paths with it). */
  public static String mapLibraryName(String name) {
    if (name == null) throw new NullPointerException("libname == null");
    return "lib" + name + ".so";
  }

  public static void runtimeLoadLibrary(Runtime rt, String name) {
    loadLibrary(name);
  }

  public static void runtimeLoad(Runtime rt, String path) {
    load(path);
  }
}
