package dev.apksim.desktopprobe;

public final class ImplicitInit {
  public static class Root { public final int value; public Root() { value = 42; } }
  public static class Mid extends Root {}
  public static final class Leaf extends Mid {}
  public static final class Empty {}
  public static void check() {
    if (new Leaf().value != 42 || new Empty().getClass() != Empty.class) throw new AssertionError("missing super init");
  }
}
