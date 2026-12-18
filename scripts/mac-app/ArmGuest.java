import com.github.unidbg.AndroidEmulator;
import com.github.unidbg.arm.backend.Unicorn2Factory;
import com.github.unidbg.linux.android.AndroidARMEmulator;
import com.github.unidbg.linux.ARM32SyscallHandler;
import com.github.unidbg.memory.SvcMemory;
import com.github.unidbg.arm.backend.Backend;
import unicorn.ArmConst;
import com.github.unidbg.linux.android.AndroidResolver;
import com.github.unidbg.linux.android.dvm.*;
import com.github.unidbg.linux.android.dvm.jni.*;
import java.io.File;
import java.util.HashSet;

/** Loaded only for armeabi APKs, with its own dependency class path. */
public final class ArmGuest {
  private final AndroidEmulator emulator;
  private final VM vm;
  private final HashSet<String> loaded = new HashSet<>();

  private static final class GuestCpu extends AndroidARMEmulator {
    GuestCpu() { super(null, null, java.util.List.of(new Unicorn2Factory(true))); }

    @Override protected ARM32SyscallHandler createSyscallHandler(SvcMemory memory) {
      return new ARM32SyscallHandler(memory) {
        @Override public void hook(Backend cpu, int exception, int swi, Object user) {
          // ARM EABI eventfd2. This guest has no exec boundary and owns
          // its descriptor table for one process lifetime. unidbg rejects
          // CLOEXEC, but implements the counter, semaphore and nonblocking flags.
          if (exception == 2 && swi == 0 && cpu.reg_read(ArmConst.UC_ARM_REG_R7).intValue() == 356) {
            int flags = cpu.reg_read(ArmConst.UC_ARM_REG_R1).intValue();
            if ((flags & 0x80000) != 0) {
              cpu.reg_write(ArmConst.UC_ARM_REG_R1, flags & ~0x80000);
              try { super.hook(cpu, exception, swi, user); }
              finally { cpu.reg_write(ArmConst.UC_ARM_REG_R1, flags); }
              return;
            }
          }
          super.hook(cpu, exception, swi, user);
        }
      };
    }
  }

  public ArmGuest(String apk, ClassLoader app) {
    emulator = new GuestCpu();
    emulator.getMemory().setLibraryResolver(new AndroidResolver(23));
    vm = emulator.createDalvikVM(new File(apk));
    vm.setDvmClassFactory(new ProxyClassFactory(app));
    vm.setJni(new AbstractJni() {});
    emulator.setTimeout(10_000_000L);
  }

  public synchronized void load(String path) {
    if (loaded.contains(path)) return;
    DalvikModule lib = vm.loadLibrary(new File(path), false);
    lib.callJNI_OnLoad(emulator);
    loaded.add(path);
    System.err.println("[apksim] ARM32 loaded " + path);
  }

  public synchronized Object invoke(String owner, String method, Object target, Object[] args) {
    DvmClass cls = vm.resolveClass(owner);
    DvmObject<?> obj = target == null ? null : ProxyDvmObject.createObject(vm, target);
    // DEX boxes both primitive and reference arguments in Object[]. Only
    // the JNI descriptor tells an Integer reference apart from an int.
    int pos = method.indexOf('(') + 1;
    for (int i = 0; i < args.length; i++) {
      char type = method.charAt(pos++);
      boolean reference = type == '[' || type == 'L';
      while (type == '[') type = method.charAt(pos++);
      if (type == 'L') pos = method.indexOf(';', pos) + 1;
      Object a = args[i];
      if (reference) args[i] = a == null ? null : ProxyDvmObject.createObject(vm, a);
      else if (a instanceof Character ch) args[i] = (int) ch;
      else if (a instanceof Boolean b) args[i] = b ? 1 : 0;
      else if (a instanceof Byte || a instanceof Short) args[i] = ((Number)a).intValue();
    }
    char ret = method.charAt(method.indexOf(')') + 1);
    switch (ret) {
      case 'V':
        if (obj == null) cls.callStaticJniMethod(emulator, method, args);
        else obj.callJniMethod(emulator, method, args);
        return null;
      case 'L': case '[':
        DvmObject<?> result = obj == null ? cls.callStaticJniMethodObject(emulator, method, args) : obj.callJniMethodObject(emulator, method, args);
        return result == null ? null : result.getValue();
      case 'J': case 'D':
        long wide = obj == null ? cls.callStaticJniMethodLong(emulator, method, args) : obj.callJniMethodLong(emulator, method, args);
        if (ret == 'D') return Double.longBitsToDouble(wide);
        return wide;
      default:
        int n = obj == null ? cls.callStaticJniMethodInt(emulator, method, args) : obj.callJniMethodInt(emulator, method, args);
        return switch (ret) {
          case 'Z' -> n != 0;
          case 'B' -> (byte) n;
          case 'C' -> (char) n;
          case 'S' -> (short) n;
          case 'F' -> Float.intBitsToFloat(n);
          default -> Integer.valueOf(n);
        };
    }
  }
}
