import java.lang.instrument.*;
import java.security.ProtectionDomain;
import org.objectweb.asm.*;

/** Guest-only adapter for JNI code calling the JVM application loader directly with internal names. */
public final class LoaderAgent implements ClassFileTransformer, Opcodes {
  public static void premain(String args, Instrumentation inst) throws Exception {
    Class<?> builtin = Class.forName("jdk.internal.loader.BuiltinClassLoader");
    LoaderAgent agent = new LoaderAgent();
    inst.addTransformer(agent, true);
    inst.retransformClasses(builtin);
  }

  @Override public byte[] transform(ClassLoader loader, String name, Class<?> type, ProtectionDomain domain, byte[] bytes) {
    boolean queue = "org/robolectric/shadows/TestLooperManagerCompat".equals(name);
    boolean zone = "com/android/i18n/timezone/ZoneInfoDb".equals(name);
    if (!queue && !zone && !"jdk/internal/loader/BuiltinClassLoader".equals(name)) return null;
    ClassReader in = new ClassReader(bytes);
    ClassWriter out = new ClassWriter(in, ClassWriter.COMPUTE_MAXS);
    in.accept(new ClassVisitor(ASM9, out) {
      @Override public MethodVisitor visitMethod(int access, String method, String desc, String signature, String[] exceptions) {
        MethodVisitor mv = super.visitMethod(access, method, desc, signature, exceptions);
        if (queue && (method.equals("peekWhen") || method.equals("poll") || method.equals("peekTailWhen"))) {
          return new MethodVisitor(ASM9, mv) {
            @Override public void visitCode() {
              super.visitCode();
              visitMethodInsn(INVOKESTATIC, "dev/apksim/DesktopRuntime", "beforeQueue", "()V", false);
            }
          };
        }
        // The guest ships TZif files, not Android's packed APEX database.
        if (zone && method.equals("makeZoneInfoData") && desc.equals("(Ljava/lang/String;)Lcom/android/i18n/timezone/ZoneInfoData;")) {
          mv.visitCode();
          mv.visitVarInsn(ALOAD, 1);
          mv.visitMethodInsn(INVOKESTATIC, "dev/apksim/DesktopRuntime", "zone", desc, false);
          mv.visitInsn(ARETURN);
          mv.visitMaxs(1, 2);
          mv.visitEnd();
          return null;
        }
        if (!method.equals("loadClass") || !desc.equals("(Ljava/lang/String;Z)Ljava/lang/Class;")) return mv;
        return new MethodVisitor(ASM9, mv) {
          @Override public void visitCode() {
            super.visitCode();
            visitVarInsn(ALOAD, 1);
            visitIntInsn(BIPUSH, '/');
            visitIntInsn(BIPUSH, '.');
            visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "replace", "(CC)Ljava/lang/String;", false);
            visitVarInsn(ASTORE, 1);
          }
        };
      }
    }, 0);
    return out.toByteArray();
  }
}
